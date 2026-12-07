"""Motorcycle styling pack `packs/moto.py`: the NT1100-style bodywork (archetype `sport_touring_nt1100`) on the P2 donor chassis.

The panels come from SubD / Gordon design grids (`subd_nurbs`) turned into flanged B-rep shells (`flange_bside`); the
assembly fit (`fit`, rules in `<project>/style_fit.json`) ties loose pieces, mounts floating parts and keeps the bodywork
out of the chassis. Numbers in the comments below are design intent: what the BUILT solids measure is what
`cadfabric style check` reports against `<project>/requirements.json` (out/asbuilt_check.json). The comments were
written before measuring and several do not match the build (e.g. the tank crest is ~964 mm, the screen top ~1256 mm).
"""
from __future__ import annotations

import json
import math
import os
import tarfile
import time
import numpy as np

from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCP.BRepTools import BRepTools
from OCP.TopoDS import TopoDS_Shape
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from ..subd_nurbs import eval_structured_subd_grid, gordon_surface_grid
from .. import fit as style_fit
from ..asbuilt import part_problems, write_parts
from ..flange_bside import (
    KERNEL_NOTES,
    brep_box,
    brep_compound,
    brep_cut,
    brep_cyl,
    brep_fuse,
    brep_loft_solid,
    brep_mirror_y,
    brep_pipe,
    brep_tube,
    compute_oriented_normals,
    export_named_step,
    export_shape_stl,
    is_valid_shape,
    make_bside_screw_boss,
    make_class_a_flanged_panel,
    make_joggle_backing_strip,
    make_louver_gill_cassette,
    make_multi_cavity_headlamp,
)
from ..metrology import audit_cagd_surface_fairness, audit_dts_master_seam
from ..zebra_qa import write_blender_zebra_script


MOTO_ARCHETYPES = {
    "sport_touring_nt1100": "Honda NT1100 DCT ES 2027 — Metrology-Calibrated Class-A Master-Surface Sport-Tourer",
    "adv_rally": "Adventure Rally Tower — High Beak, Tall Dakar Screen & Crash-Bar Shrouds",
    "supersport": "Full-Fairing Supersport — Twin Ram-Air Nose, Biplane Aero Winglets & High Tail",
    "naked_streetfighter": "Aggressive Streetfighter — Low Predator Mask, Sharp Radiator Shrouds & Belly Pan",
    "urban_scooter_ev": "Step-Through Urban EV Scooter — Leg Shield, Floorboard & Integrated Rear Body",
}

FRONT_AXLE = (797.4, 0.0, 299.3)
FRONT_TIRE_R = 299.5
REAR_AXLE = (-737.2, 0.0, 334.6)
REAR_TIRE_R = 299.8
FORK_RAKE_DEG = 25.37
FORK_Y = 102.8


def _mirror_half_grid_across_y0(half_grid: np.ndarray) -> np.ndarray:
    neg = half_grid[1:][::-1].copy()
    neg[:, :, 1] *= -1.0
    return np.concatenate([neg, half_grid], axis=0)


# ==============================================================================
# 1. UNIFIED MASTER CLASS-A MONOCOQUE SURFACE -> SPLIT INTO NOSE + SIDE FAIRING
# ==============================================================================

def build_master_nose_and_side_fairing():
    """Construct ONE continuous `mirror_u0_y0=True` Semi-Sharp SubD Master Surface spanning
    from the hawk-beak tip (`X=956`) back to the tank collar (`X=185`), then split cleanly
    at `v_split` with a uniform `2.6 mm` DTS parting gap -> `0.0 mm` flushness & `<1.2 deg` G1!"""
    # 7 rows from Y=0 hood centerline (`u=0`) down to fork-parallel lower fairing edge (`u=6`),
    # 9 longitudinal stations (`v=0` rear spear X=225 -> `v=8` hawk nose tip X=914),
    # tightly hugging `P2.STEP`'s real steering head (`Z=858..956`) & upper battery/trellis!
    master_half_ctrl = np.array([
        # u=0: Centerline Y=0 (sits right on `P2.STEP` upper triple clamp Z=956 -> hawk nose Z=812!)
        [(235,   0.0,  948), (335,   0.0,  956), (445,   0.0,  964), (545,   0.0,  972),
         (645,   0.0,  974), (735,   0.0,  956), (812,   0.0,  912), (874,   0.0,  860), (914,   0.0,  812)],
        # u=1: Inner hood expanse (taut low-crown surface)
        [(238,  76.0,  942), (338,  82.0,  948), (448,  86.0,  956), (548,  86.0,  964),
         (648,  84.0,  966), (736,  80.0,  948), (810,  68.0,  906), (872,  46.0,  856), (912,  20.0,  810)],
        # u=2: UPPER BROW CREASE (`s=1.95`) — hugs trellis & slopes at 25.4 deg (`795 -> 914`) clearing `06_ghi_dong` by >35mm!
        [(242, 174.0,  795), (342, 196.0,  848), (448, 206.0,  884), (550, 206.0,  912),
         (648, 198.0,  918), (736, 180.0,  908), (808, 148.0,  878), (868, 102.0,  838), (908,  42.0,  802)],
        # u=3: Upper-mid cheek (`J20` upper zone / outer almond headlamp corner)
        [(225, 212.0,  732), (332, 242.0,  780), (448, 250.0,  826), (554, 244.0,  858),
         (650, 228.0,  864), (734, 206.0,  858), (804, 174.0,  838), (862, 122.0,  812), (902,  52.0,  790)],
        # u=4: Main `J20 TRAFFIC POLICE` taut billboard flank hugging battery/trellis
        [(222, 218.0,  654), (342, 248.0,  696), (458, 252.0,  754), (562, 242.0,  798),
         (654, 226.0,  814), (732, 204.0,  810), (800, 172.0,  798), (856, 120.0,  786), (896,  52.0,  778)],
        # u=5: LOWER DIAGONAL BONE CREASE (`s=1.75`) — sweeping parallel to 25.4-deg USD forks!
        [(248, 214.0,  574), (362, 240.0,  608), (478, 242.0,  672), (578, 232.0,  732),
         (660, 216.0,  764), (730, 196.0,  774), (794, 164.0,  772), (848, 114.0,  768), (890,  48.0,  768)],
        # u=6: Lower fork-parallel edge (`9.0 mm` folded inward Return Flange!)
        [(288, 204.0,  506), (388, 226.0,  524), (502, 226.0,  594), (598, 218.0,  674),
         (666, 204.0,  726), (728, 184.0,  746), (788, 154.0,  752), (840, 106.0,  754), (882,  44.0,  758)],
    ], dtype=np.float64)

    # Subdivide unified Master Surface -> shape `(25, 33, 3)`!
    M = eval_structured_subd_grid(master_half_ctrl, u_creases={2: 1.95, 5: 1.75}, mirror_u0_y0=True, levels=2)

    # Split cleanly along column `k_split = 16` (`X ~= 674 mm`):
    # - `FAIRING_SIDE_UPPER_L` takes rows `u = 7..24` (below hood/cockpit cutout) and cols `v = 0..16`,
    #   trimmed `-1.3 mm` along the longitudinal tangent at `v = 16`!
    # - `FAIRING_NOSE_UPPER` takes ALL rows `u = 0..24` (mirrored across `Y=0`!) and cols `v = 16..32`,
    #   trimmed `+1.3 mm` along the longitudinal tangent at `v = 16`!
    # Result: `Gap = 2.60 mm` constant along the entire seam, `Flushness = 0.00 mm`, `G1 = 0.0 deg`!!
    k_sp = 16
    tang_v = M[:, k_sp + 1, :] - M[:, k_sp - 1, :]
    tang_v /= np.maximum(np.linalg.norm(tang_v, axis=-1, keepdims=True), 1e-9)

    nose_half_grid = M[:, k_sp:, :].copy()
    nose_half_grid[:, 0, :] += 1.3 * tang_v
    # Trim rear cockpit opening on upper hood rows `u=0..6` slightly forward so handlebars clear by >60mm
    full_nose_grid = _mirror_half_grid_across_y0(nose_half_grid)

    nose_raw = make_class_a_flanged_panel(
        full_nose_grid, wall=3.0, flange_depth=8.5, flange_thick=2.8, outward_hint=(0.45, 0.0, 0.89)
    )

    # Cut fierce upward-swept Honda NT1100 twin almond headlamp apertures at chassis-hugging Z=790..855!
    def _almond_cutter_L():
        angs = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        loops = []
        for dx, ry, rz in [(-95.0, 84.0, 26.0), (95.0, 72.0, 22.0)]:
            lp = []
            for a in angs:
                ca, sa = math.cos(a), math.sin(a)
                pinch = 1.0 - 0.30 * (ca ** 2) * (1.0 if sa < 0 else 0.4)
                y_loc = ry * ca
                z_loc = rz * sa * pinch + 12.0 * ca
                th_z = math.radians(-28.0)
                xw = 846.0 + dx * math.cos(th_z) - y_loc * math.sin(th_z)
                yw = 104.0 + dx * math.sin(th_z) + y_loc * math.cos(th_z)
                zw = 810.0 + z_loc
                lp.append((xw, yw, zw))
            loops.append(lp)
        return brep_loft_solid(loops, ruled=True)

    cut_hl_l = _almond_cutter_L()
    # Also cut cockpit fork-neck opening at rear-top of nose (`X=635..715, |Y|<145, Z<945`)
    cockpit_cut = brep_box(110.0, 255.0, 220.0, center=(652.0, 0.0, 825.0))
    nose_final = brep_cut(nose_raw, cut_hl_l, brep_mirror_y(cut_hl_l), cockpit_cut)

    # Compile Upper Side Fairing with 9.0 mm Return Flanges + hidden B-side screw bosses!
    side_grid_L = M[8:, :k_sp + 1, :].copy()
    side_grid_L[:, -1, :] -= 1.3 * tang_v[8:, :]
    side_raw_L = make_class_a_flanged_panel(
        side_grid_L, wall=3.0, flange_depth=9.0, flange_thick=2.9, outward_hint=(0.08, 0.98, 0.12)
    )
    b1 = make_bside_screw_boss((342.0, 236.0, 696.0), (0.0, 1.0, 0.06), wall=3.0, boss_height=12.0)
    b2 = make_bside_screw_boss((458.0, 238.0, 754.0), (0.05, 1.0, 0.05), wall=3.0, boss_height=12.0)
    side_panel_L = brep_fuse(side_raw_L, b1, b2)

    # Crimson Class-A inlays along upper shoulder & fork-parallel leading edge (matching reference!)
    N_s = compute_oriented_normals(side_grid_L, outward_hint=(0.08, 0.98, 0.12))
    up_G = side_grid_L[0:5, :13] + 1.5 * N_s[0:5, :13]
    trim_up_L = make_class_a_flanged_panel(up_G, wall=2.2, flange_depth=3.5, flange_thick=1.8, outward_hint=(0.08, 0.98, 0.12))
    lo_G = side_grid_L[-5:, :] + 1.5 * N_s[-5:, :]
    trim_lo_L = make_class_a_flanged_panel(lo_G, wall=2.2, flange_depth=3.5, flange_thick=1.8, outward_hint=(0.08, 0.98, 0.12))
    trim_red_upper_L = brep_compound([trim_up_L, trim_lo_L])

    # Dark stepped Joggle backing strip behind the `2.6 mm` Master-Surface split line!
    seam_pts = 0.5 * (side_grid_L[:, -1, :] + nose_half_grid[8:, 0, :])
    seam_nrm = N_s[:, -1, :]
    seam_acr = np.tile(np.array([[1.0, 0.0, 0.0]]), (len(seam_pts), 1))
    joggle_L = make_joggle_backing_strip(seam_pts, seam_nrm, seam_acr, width=20.0, recess_depth=3.8, thick=2.6)

    # Sculpted Matte-Black Battery & Radiator Inner Cowl dressing the 40135 battery cells cleanly (`X=-162..+415, Z=335..735`)!
    rad_ctrl_L = np.array([
        [(-162, 152.0, 685), (45, 168.0, 725), (225, 188.0, 735), (415, 198.0, 690)],
        [(-162, 162.0, 525), (45, 178.0, 545), (225, 196.0, 555), (425, 202.0, 565)],
        [(-162, 156.0, 355), (45, 168.0, 365), (225, 184.0, 445), (425, 188.0, 485)],
    ], dtype=np.float64)
    rad_grid_L = eval_structured_subd_grid(rad_ctrl_L, u_creases={1: 1.75}, levels=2)
    inner_cowl_L = make_class_a_flanged_panel(rad_grid_L, wall=3.0, flange_depth=6.5, outward_hint=(0.1, 0.98, 0.0))

    gill_L = make_louver_gill_cassette(
        origin=(235.0, 214.0, 615.0),
        out_normal=(-0.18, 0.97, -0.10),
        span_dir=(0.36, 0.12, -0.92),
        span_len=122.0,
        slot_width=34.0,
        depth=16.0,
        n_blades=5,
    )

    # 4-Layer Multi-Cavity Headlamp Assembly at chassis-hugging Z=790..845
    u_s = np.linspace(0.0, 1.0, 9)[:, None]
    v_s = np.linspace(0.0, 1.0, 9)[None, :]
    eye_grid_L = np.zeros((9, 9, 3), dtype=np.float64)
    eye_grid_L[..., 0] = 896.0 - 88.0 * (u_s ** 1.08) - 7.0 * (v_s - 0.5) ** 2 + 5.0 * np.sin(math.pi * v_s)
    eye_grid_L[..., 1] = 26.0 + 154.0 * u_s
    z_half = 11.5 + 14.0 * np.sin(math.pi * np.clip(u_s * 0.92 + 0.06, 0.0, 1.0))
    eye_grid_L[..., 2] = (788.0 + 40.0 * (u_s ** 1.10)) + (2.0 * v_s - 1.0) * z_half

    drl_spine_L = [
        (876.0,  34.0, 796.0),
        (868.0,  54.0, 786.0),
        (848.0,  96.0, 788.0),
        (820.0, 144.0, 808.0),
        (802.0, 168.0, 830.0),
        (814.0, 154.0, 842.0),
        (842.0, 116.0, 834.0),
    ]
    optics_L = make_multi_cavity_headlamp(
        eye_grid_L=eye_grid_L,
        drl_spine_pts_L=drl_spine_L,
        proj_inner_pos=(854.0, 74.0, 804.0),
        proj_outer_pos=(830.0, 124.0, 818.0),
        beam_axis=(0.90, 0.42, -0.05),
    )

    # Exact DTS Seam Audit on the Constructive Split Line (`nose_half_grid[8:, :]` `v0` vs `side_grid_L` `v1`)!
    dts_seam = audit_dts_master_seam(
        nose_half_grid[8:, :], "v0", side_grid_L, "v1", outward_hint=(0.1, 0.98, 0.1)
    )

    return nose_final, nose_half_grid, side_panel_L, side_grid_L, trim_red_upper_L, joggle_L, inner_cowl_L, gill_L, optics_L, dts_seam


# ==============================================================================
# 2. CALIBRATED GORDON BELLY, MUSCULAR TANK, 46.5-DEG WINDSCREEN & HIGH PANNIERS
# ==============================================================================

def build_calibrated_belly_and_tank():
    """1) Forward-calibrated `07` Belly Spoiler (`X=+168..+512, Z=196..482`) via 3D Gordon Network
    matching `REF_BELLY_07` (`X=+170.9..+519.8`) to <8 mm while exposing 100% of the round DCT clutch cover!
    2) Authentic Two-Tone Honda NT1100 Tank (`TANK_CLASS_A` pearl-white upper + `TRIM_RED_TANK_L` slash +
       `KNEE_SHROUD_L` matte-black lower concave knee grip) with >26 mm +-32 deg handlebar clearance!"""
    # 1. Gordon Belly Cowl (`X=-45..+442`, hugging `P2.STEP`'s real battery cradle & exposing bronze motor cover!)
    g0 = [(-45, 176.0, 206), (115, 192.0, 204), (255, 198.0, 212), (372, 188.0, 242), (438, 172.0, 345)]
    g1 = [(-38, 188.0, 274), (122, 208.0, 280), (262, 214.0, 294), (378, 202.0, 320), (442, 184.0, 390)]
    g2 = [(-28, 194.0, 346), (132, 216.0, 362), (272, 218.0, 380), (386, 208.0, 398), (446, 188.0, 434)]
    g3 = [(-18, 188.0, 412), (142, 210.0, 444), (282, 212.0, 464), (394, 202.0, 468), (448, 184.0, 468)]
    v_guides = [g0, g1, g2, g3]
    u_profiles = [[g0[i], g1[i], g2[i], g3[i]] for i in range(5)]

    belly_grid_L = gordon_surface_grid(u_profiles, v_guides, nu_out=21, nv_out=17)
    belly_panel_L = make_class_a_flanged_panel(
        belly_grid_L, wall=3.0, flange_depth=8.5, flange_thick=2.8, outward_hint=(0.08, 0.98, -0.12)
    )
    Nb = compute_oriented_normals(belly_grid_L, outward_hint=(0.08, 0.98, -0.12))
    trim_belly_L = make_class_a_flanged_panel(
        belly_grid_L[:, 0:5] + 1.5 * Nb[:, 0:5], wall=2.2, flange_depth=3.5, flange_thick=1.8, outward_hint=(0.08, 0.98, -0.12)
    )

    # Lower skid tray (`X=-110..+425`, hugging battery bottom & clearing 120mm jounce tire by >22mm!)
    skid_half = np.array([
        [(-110,   0.0, 204), (65,   0.0, 198), (225,   0.0, 198), (355,   0.0, 234), (422,   0.0, 355)],
        [(-110,  86.0, 210), (65,  94.0, 202), (225,  96.0, 204), (355,  88.0, 244), (418,  78.0, 362)],
        [(-110, 164.0, 238), (65, 178.0, 216), (225, 184.0, 218), (355, 170.0, 268), (414, 144.0, 378)],
    ], dtype=np.float64)
    skid_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(skid_half, u_creases={1: 1.5}, mirror_u0_y0=True, levels=2))
    belly_skid = make_class_a_flanged_panel(skid_grid, wall=3.5, flange_depth=7.0, outward_hint=(0.15, 0.0, -0.98))

    # 2A. Chassis-Hugging Pearl-White Class-A Tank (`Z=802..972 mm`, sitting RIGHT ON `P2.STEP` trellis & upper battery Z=773!)
    tank_half = np.array([
        [(-175,   0.0, 816), (-65,   0.0, 888), (65,   0.0, 962), (185,   0.0, 974), (275,   0.0, 938), (338,   0.0, 876)],
        [(-175,  66.0, 812), (-65,  90.0, 880), (65, 112.0, 952), (185, 108.0, 964), (275,  80.0, 928), (336,  52.0, 868)],
        # SHARP TANK SHOULDER BONE CREASE (`s=2.15`)
        [(-175, 124.0, 798), (-65, 152.0, 854), (65, 194.0, 914), (185, 190.0, 922), (275, 144.0, 888), (332,  92.0, 842)],
        # DIAGONAL TWO-TONE PARTING LINE (`Z = 782 -> 868`)
        [(-175, 128.0, 782), (-65, 148.0, 822), (65, 182.0, 866), (185, 184.0, 874), (275, 146.0, 848), (328,  98.0, 814)],
    ], dtype=np.float64)
    tank_subd_half = eval_structured_subd_grid(tank_half, u_creases={2: 2.15}, mirror_u0_y0=True, levels=2)
    tank_full_grid = _mirror_half_grid_across_y0(tank_subd_half)
    tank_raw = make_class_a_flanged_panel(tank_full_grid, wall=3.2, flange_depth=8.5, flange_thick=2.8, outward_hint=(0.0, 0.0, 1.0))
    tank_solid = brep_cut(tank_raw, brep_box(230.0, 84.0, 140.0, center=(135.0, 0.0, 930.0)))   # through the whole shell: no sliver at the bottom of the opening

    # Crimson diagonal tank accent slash right along the lower edge of `TANK_CLASS_A`!
    Nt_u = compute_oriented_normals(tank_subd_half, outward_hint=(0.0, 0.85, 0.52))
    trim_tank_L = make_class_a_flanged_panel(
        tank_subd_half[-5:, 2:-2] + 1.5 * Nt_u[-5:, 2:-2], wall=2.2, flange_depth=3.2, flange_thick=1.6, outward_hint=(0.0, 0.9, 0.4)
    )

    # 2B. Chassis-Hugging Matte-Black Concave Knee Shroud (`Z=708..870`, wrapping DIRECTLY onto `P2.STEP` trellis rails!)
    shroud_ctrl_L = np.array([
        [(-180, 128.0, 784), (-65, 146.0, 822), (65, 180.0, 864), (185, 182.0, 872), (278, 144.0, 846)],
        [(-180, 134.0, 748), (-65, 144.0, 774), (65, 166.0, 804), (185, 174.0, 812), (278, 148.0, 798)],
        [(-180, 136.0, 718), (-65, 148.0, 728), (65, 172.0, 742), (185, 180.0, 752), (278, 152.0, 754)],
    ], dtype=np.float64)
    shroud_grid_L = eval_structured_subd_grid(shroud_ctrl_L, u_creases={1: 1.55}, levels=2)
    knee_shroud_L = make_class_a_flanged_panel(shroud_grid_L, wall=2.8, flange_depth=5.5, flange_thick=2.0, outward_hint=(0.0, 1.0, 0.08))

    strap_half = np.array([
        [(25,  0.0, 938), (125,  0.0, 974), (208,  0.0, 968), (255,  0.0, 934)],
        [(25, 39.0, 930), (125, 40.0, 966), (208, 40.0, 960), (255, 36.0, 926)],
    ], dtype=np.float64)
    strap_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(strap_half, mirror_u0_y0=True, levels=2))
    service_hatch = brep_fuse(
        make_class_a_flanged_panel(strap_grid, wall=3.4, flange_depth=6.0, outward_hint=(0.0, 0.0, 1.0)),
        brep_cyl(64.0, 5.5, at=(168.0, 0.0, 968.0), axis=(0, 0, 1)),
    )

    return belly_panel_L, belly_grid_L, trim_belly_L, belly_skid, tank_solid, tank_subd_half, trim_tank_L, service_hatch, knee_shroud_L


def build_calibrated_windscreen_and_cockpit():
    """47.5-deg Aerodynamic Raked Touring Windscreen (`X=+818 -> +525, Z=946 -> 1256`) hugging the nose
    hood, plus Stalk Mirrors bolted directly onto ORIGINAL `P2.STEP` handlebar (`06_ghi_dong_3_1`)!"""
    ws_half = np.array([
        [(818,   0.0, 946), (722,   0.0, 1052), (624,   0.0, 1156), (526,   0.0, 1258)],
        [(810,  64.0, 942), (716,  62.0, 1048), (620,  58.0, 1152), (524,  52.0, 1252)],
        [(788, 124.0, 928), (698, 118.0, 1034), (606, 110.0, 1136), (518, 100.0, 1234)],
        [(758, 168.0, 908), (674, 158.0, 1012), (588, 146.0, 1112), (510, 132.0, 1204)],
    ], dtype=np.float64)
    ws_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(ws_half, mirror_u0_y0=True, levels=2))
    ws_raw = make_class_a_flanged_panel(ws_grid, wall=3.8, flange_depth=4.2, flange_thick=2.0,
                                        outward_hint=(0.68, 0.0, 0.73), flange_edges=())
    windscreen = brep_cut(ws_raw, brep_box(92.0, 104.0, 60.0, center=(778.0, 0.0, 988.0), rot_y_deg=42.0))   # both faces clear of the 3.8 mm screen

    dash_half = np.array([
        [(652,   0.0, 1002), (724,   0.0, 1004), (788,   0.0, 962)],
        [(652,  82.0,  996), (724,  78.0,  998), (785,  64.0, 958)],
        [(652, 138.0,  952), (724, 134.0,  956), (782, 114.0, 932)],
        [(655, 146.0,  918), (724, 142.0,  922), (778, 120.0, 912)],
    ], dtype=np.float64)
    dash_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(dash_half, u_creases={2: 1.6}, mirror_u0_y0=True, levels=2))
    dash_hood = make_class_a_flanged_panel(dash_grid, wall=3.5, flange_depth=6.5, outward_hint=(0.3, 0.0, 0.95))
    tft = brep_box(18.0, 152.0, 84.0, center=(656.0, 0.0, 962.0), rot_y_deg=-36.0)
    dash_final = brep_compound([dash_hood, tft])

    strobe_r = brep_box(22.0, 68.0, 19.0, center=(768.0, 38.0, 1012.0), rot_y_deg=42.0)
    strobe_b = brep_box(22.0, 68.0, 19.0, center=(768.0, -38.0, 1012.0), rot_y_deg=42.0)

    ws_rail_L = brep_fuse(
        brep_pipe([(768.0, 108.0, 974.0), (686.0, 106.0, 1066.0), (608.0, 102.0, 1154.0)], 8.5),
        brep_cyl(14.0, 15.0, at=(740.0, 107.0, 1006.0), axis=(0.68, 0.0, 0.73), centered=True),
        brep_cyl(14.0, 15.0, at=(648.0, 104.0, 1108.0), axis=(0.68, 0.0, 0.73), centered=True),
    )

    # Honda NT1100 Stalk Mirrors bolted directly onto ORIGINAL `P2.STEP` handlebar (`06_ghi_dong_3_1` at X=436, Y=215, Z=964)!
    mir_clamp = brep_cyl(22.0, 26.0, at=(436.0, 215.0, 964.0), axis=(-0.26, 0.96, -0.08), centered=True)
    mir_stalk = brep_pipe([(436.0, 215.0, 974.0), (464.0, 286.0, 1072.0), (484.0, 344.0, 1148.0)], 10.5)
    angs = np.linspace(0, 2 * math.pi, 14, endpoint=False)
    mir_loops = []
    for x_m, yc, zc, ry, rz in [(458.0, 374.0, 1156.0, 54.0, 28.0),
                                (492.0, 370.0, 1156.0, 48.0, 24.0),
                                (514.0, 362.0, 1154.0, 20.0, 11.0)]:
        mir_loops.append([(x_m, yc + ry * math.copysign(abs(math.cos(a))**0.75, math.cos(a)),
                           zc + rz * math.copysign(abs(math.sin(a))**0.78, math.sin(a))) for a in angs])
    mirror_L = brep_fuse(mir_clamp, mir_stalk, brep_loft_solid(mir_loops, ruled=False))

    return windscreen, dash_final, ws_rail_L, strobe_r, strobe_b, mirror_L


def build_calibrated_fender_seat_tail_panniers():
    """Calibrated Front Fender, Stepped Touring Seat (`Z=885 -> 1055`), High Tail (`>60 mm` above
    110 mm rear jounce!), and High-Tucked Faceted Panniers (`X=-1120..-655, Z=728..1062`) with
    flush rear taillight (`X=-1095`) satisfying UNECE R53 +-45 deg visibility!"""
    # 1. Sleek Chassis-Hugging Front Fender (`-56 .. +62 deg`, tight tire-hugging clearance!)
    cx, _, cz = FRONT_AXLE
    r_mid = FRONT_TIRE_R + 30.0
    angs_deg = [-56.0, -32.0, -8.0, 16.0, 40.0, 62.0]
    fend_half = np.zeros((4, len(angs_deg), 3), dtype=np.float64)
    for ui, (y_val, dr) in enumerate([(0.0, 14.0), (30.0, 11.0), (56.0, 2.0), (72.0, -14.0)]):
        for vj, ad in enumerate(angs_deg):
            a_eff = math.radians(ad * (1.0 - 0.12 * (y_val / 72.0) ** 2))
            rr = r_mid + dr
            fend_half[ui, vj] = (cx + rr * math.sin(a_eff), y_val, cz + rr * math.cos(a_eff))
    fend_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(fend_half, u_creases={2: 1.5}, mirror_u0_y0=True, levels=2))
    fender_front = make_class_a_flanged_panel(fend_grid, wall=3.2, flange_depth=6.5, outward_hint=(0.2, 0.0, 0.98))

    fg_ctrl = np.array([
        [(708,  76.0, 514), (748,  76.0, 444), (786,  76.0, 374)],
        [(710,  98.0, 530), (750,  98.0, 460), (788,  96.0, 388)],
        [(708, 124.0, 514), (748, 124.0, 444), (786, 122.0, 372)],
    ], dtype=np.float64)
    fender_guard_L = make_class_a_flanged_panel(
        eval_structured_subd_grid(fg_ctrl, u_creases={1: 1.6}, levels=2), wall=3.0, flange_depth=5.5, outward_hint=(0.3, 0.9, 0.2)
    )

    # 2. Stepped touring saddle resting on the `P2.STEP` frame rails
    def _seat_oval(x, w_lo, z_lo, w_hi, z_hi):
        angs = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        zc, rz = 0.5 * (z_lo + z_hi), 0.5 * (z_hi - z_lo)
        return [(x, (w_hi if math.sin(a) >= 0 else w_lo) * math.copysign(abs(math.cos(a))**0.78, math.cos(a)),
                 zc + rz * math.copysign(abs(math.sin(a))**0.76, math.sin(a))) for a in angs]

    # The base sits ON the donor frame (rails top Z=797, rear plate top Z=808 behind X=-425) with >= 35 mm of foam over them.
    # The old saddle hung 60 mm below the rail tops (frame tubes through the foam, 7 mm of foam at the dip); a 815 mm seat
    # height is not reachable on this frame with a real saddle: the dip is now ~838 mm.
    seat_rider = brep_loft_solid([
        _seat_oval(-470.0, 138, 812, 158, 866),
        _seat_oval(-385.0, 144, 800, 164, 846),
        _seat_oval(-290.0, 142, 800, 160, 838),
        _seat_oval(-205.0, 132, 800, 146, 840),
        _seat_oval(-150.0, 116, 800, 126, 850),
    ])
    seat_pillion = brep_loft_solid([
        _seat_oval(-835.0,  96, 818, 110, 900),
        _seat_oval(-725.0, 124, 812, 142, 908),
        _seat_oval(-595.0, 132, 812, 150, 904),
        _seat_oval(-505.0, 134, 812, 148, 894),
        _seat_oval(-478.0, 132, 812, 144, 872),
    ])

    # 3. Chassis-Hugging Flanged Tail Cowl (`X=-915..-345, Z=732..872`, wrapping `P2.STEP` rear subframe!)
    tail_ctrl_L = np.array([
        [(-915,  82.0, 864), (-785, 124.0, 862), (-635, 138.0, 842), (-475, 142.0, 808), (-345, 138.0, 768)],
        [(-915,  96.0, 838), (-785, 146.0, 832), (-635, 160.0, 810), (-475, 162.0, 778), (-345, 152.0, 740)],
        [(-915,  80.0, 808), (-785, 118.0, 798), (-635, 130.0, 778), (-475, 134.0, 748), (-345, 132.0, 718)],
    ], dtype=np.float64)
    tail_grid_L = eval_structured_subd_grid(tail_ctrl_L, u_creases={1: 1.85}, levels=2)
    tail_cowl_L = make_class_a_flanged_panel(tail_grid_L, wall=3.0, flange_depth=7.5, outward_hint=(0.0, 0.98, 0.15))

    Nt = compute_oriented_normals(tail_grid_L, outward_hint=(0.0, 0.98, 0.15))
    trim_tail_L = make_class_a_flanged_panel(tail_grid_L[3:8, 2:] + 1.5 * Nt[3:8, 2:], wall=2.2, flange_depth=3.2, outward_hint=(0.0, 0.98, 0.15))

    # Chassis-hugging undertray (`Z = 768..804` over rear axle -> clears 110mm rear jounce 744.4mm by >22mm AND hugs subframe!)
    ut_half = np.array([
        [(-905,   0.0, 804), (-765,   0.0, 782), (-625,   0.0, 772), (-465,   0.0, 748)],
        [(-905,  48.0, 806), (-765,  72.0, 788), (-625,  82.0, 776), (-465,  82.0, 754)],
        [(-905,  78.0, 810), (-765, 116.0, 798), (-625, 128.0, 780), (-465, 132.0, 756)],
    ], dtype=np.float64)
    ut_grid = _mirror_half_grid_across_y0(eval_structured_subd_grid(ut_half, mirror_u0_y0=True, levels=2))
    tail_undertray = make_class_a_flanged_panel(ut_grid, wall=3.2, flange_depth=6.0, outward_hint=(0.0, 0.0, -1.0))

    taillight = brep_loft_solid([
        [(-932, -42, 822), (-932, 0, 820), (-932, 42, 822), (-932, 58, 836), (-932, 52, 850), (-932, 0, 852), (-932, -52, 850), (-932, -58, 836)],
        [(-910, -52, 818), (-910, 0, 816), (-910, 52, 818), (-910, 68, 834), (-910, 62, 852), (-910, 0, 854), (-910, -62, 852), (-910, -68, 834)],
    ])

    rear_fender = brep_fuse(
        brep_pipe([(-895.0, 0.0, 802.0), (-978.0, 0.0, 706.0), (-1016.0, 0.0, 622.0)], 20.0),
        brep_box(7.0, 172.0, 120.0, center=(-1024.0, 0.0, 622.0), rot_y_deg=26.0),
        brep_cyl(14.0, 108.0, at=(-972.0, 0.0, 718.0), axis=(0, 1, 0), centered=True),
    )
    license_plate = brep_box(2.5, 166.0, 114.0, center=(-1034.0, 0.0, 616.0), rot_y_deg=26.0)

    # 4. Low-Slung, Subframe-Hugging Touring Panniers (`X=-928..-505, Z=595..875`, Clamped SubD Class-A Tub + Lid!)
    tub_ctrl_L = np.array([
        [(-924, 256.0, 842), (-835, 276.0, 868), (-695, 278.0, 872), (-565, 266.0, 846), (-512, 246.0, 804)],
        [(-924, 194.0, 836), (-835, 182.0, 860), (-695, 180.0, 864), (-565, 182.0, 838), (-512, 192.0, 798)],
        [(-924, 184.0, 738), (-835, 178.0, 732), (-695, 178.0, 728), (-565, 180.0, 726), (-512, 188.0, 728)],
        [(-924, 196.0, 646), (-835, 186.0, 608), (-695, 186.0, 598), (-565, 188.0, 620), (-512, 196.0, 654)],
        [(-924, 256.0, 678), (-835, 276.0, 648), (-695, 278.0, 636), (-565, 266.0, 650), (-512, 246.0, 678)],
    ], dtype=np.float64)
    tub_grid_L = eval_structured_subd_grid(tub_ctrl_L, u_creases={1: 1.95, 3: 1.95}, v_creases={1: 1.4, 3: 1.4}, levels=2)
    pannier_body_L = make_class_a_flanged_panel(
        tub_grid_L, wall=3.2, flange_depth=8.5, flange_thick=2.8, outward_hint=(0.0, -1.0, 0.0)
    )

    lid_ctrl_L = np.array([
        [(-924, 256.0, 842), (-835, 276.0, 868), (-695, 278.0, 872), (-565, 266.0, 846), (-512, 246.0, 804)],
        [(-922, 296.0, 828), (-833, 336.0, 850), (-695, 340.0, 854), (-567, 320.0, 830), (-514, 278.0, 792)],
        [(-922, 304.0, 766), (-833, 344.0, 760), (-695, 346.0, 754), (-567, 326.0, 748), (-514, 282.0, 742)],
        [(-922, 296.0, 696), (-833, 336.0, 668), (-695, 338.0, 654), (-567, 318.0, 666), (-514, 276.0, 690)],
        [(-924, 256.0, 678), (-835, 276.0, 648), (-695, 278.0, 636), (-565, 266.0, 650), (-512, 246.0, 678)],
    ], dtype=np.float64)
    lid_grid_L = eval_structured_subd_grid(lid_ctrl_L, u_creases={1: 1.95, 3: 1.90}, v_creases={1: 1.4, 3: 1.4}, levels=2)
    pannier_lid_L = make_class_a_flanged_panel(lid_grid_L, wall=3.2, flange_depth=9.0, flange_thick=3.0, outward_hint=(0.0, 1.0, 0.0))

    Nl = compute_oriented_normals(lid_grid_L, outward_hint=(0.0, 1.0, 0.0))
    pannier_trim_L = make_class_a_flanged_panel(lid_grid_L[0:5, 2:-2] + 1.5 * Nl[0:5, 2:-2], wall=2.2, flange_depth=3.4, outward_hint=(0.0, 0.92, 0.38))

    return (fender_front, fender_guard_L, seat_rider, seat_pillion, tail_cowl_L, trim_tail_L,
            tail_undertray, taillight, rear_fender, license_plate, pannier_body_L, pannier_lid_L, pannier_trim_L)


# ==============================================================================
# 3. CALIBRATED SUBFRAME RISER BRACKETS & OEM CHASSIS DRESS-UP KIT
# ==============================================================================

def build_mounts_and_oem_dressup():
    brkt_head_stay = brep_fuse(
        brep_box(28.0, 86.0, 26.0, center=(548.0, 0.0, 815.0)),
        brep_pipe([(548, 0, 815), (695, 0, 815), (755, 0, 875), (715, 0, 965)], 14.0),
        brep_pipe([(695, 0, 815), (735, 134, 835), (710, 168, 925)], 11.5),
        brep_pipe([(695, 0, 815), (735, -134, 835), (710, -168, 925)], 11.5),
    )

    brkt_side_upper_L = brep_fuse(
        brep_cyl(24.0, 12.0, at=(264.5, 196.0, 718.0), axis=(0, 1, 0)),
        brep_cyl(22.0, 32.0, at=(293.8, 184.0, 643.5), axis=(0, 1, 0)),
        brep_pipe([(264.5, 198.0, 718.0), (342.0, 212.0, 696.0), (458.0, 216.0, 754.0)], 10.5),
    )

    brkt_belly_L = brep_fuse(
        brep_pipe([(15.0, 174.0, 232.0), (175.0, 186.0, 232.0), (335.0, 182.0, 258.0)], 11.0),
        brep_box(22.0, 24.0, 6.0, center=(175.0, 186.0, 232.0)),
        brep_box(22.0, 24.0, 6.0, center=(335.0, 182.0, 258.0)),
    )

    rake = math.radians(FORK_RAKE_DEG)
    f_ax = (-math.sin(rake), 0.0, math.cos(rake))
    xm = 798.5 - (408.0 - 293.6) * math.tan(rake)
    brkt_fender_L = brep_fuse(
        brep_tube(65.0, 56.0, 22.0, at=(xm, FORK_Y, 408.0), axis=f_ax, centered=True),
        brep_box(22.0, 28.0, 15.0, center=(xm, 85.0, 408.0)),
    )

    # Compact tail/seat latch plate bolted DIRECTLY onto `P2.STEP`'s original rear subframe (`X=-792, Z=786`)!
    brkt_seat_latch = brep_fuse(
        brep_pipe([(-515, 118, 768), (-772, 114, 792), (-885, 78, 818)], 14.0),
        brep_pipe([(-515, -118, 768), (-772, -114, 792), (-885, -78, 818)], 14.0),
        brep_box(26.0, 156.0, 10.0, center=(-885.0, 0.0, 818.0)),
    )

    pannier_rack_L = brep_fuse(
        brep_pipe([(-545, 168, 782), (-865, 168, 796), (-875, 168, 654), (-565, 168, 646), (-545, 168, 782)], 13.0),
        brep_pipe([(-545, 168, 782), (-465, 122, 768)], 12.0),
        brep_pipe([(-865, 168, 796), (-772, 114, 792)], 12.0),
        brep_cyl(16.0, 14.0, at=(-595, 166, 782), axis=(0, 1, 0)),
        brep_cyl(16.0, 14.0, at=(-825, 166, 792), axis=(0, 1, 0)),
    )

    # Patrol rear beacon mast bolted directly to `P2.STEP` rear subframe end (`X=-795, Z=870..1150`)!
    beacon_mast = brep_fuse(
        brep_cyl(20.0, 115.0, at=(-795.0, 0.0, 870.0), axis=(0, 0, 1)),
        brep_cyl(26.0, 12.0, at=(-795.0, 0.0, 982.0), axis=(0, 0, 1)),
        brep_cyl(16.0, 74.0, at=(-795.0, 0.0, 992.0), axis=(0, 0, 1)),
        BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(-795.0, 0.0, 1064.0), gp_Dir(0, 0, 1)), 12.0, 32.0, 18.0).Solid(),
    )
    brkt_beacon = brep_cut(
        brep_fuse(
            brep_box(42.0, 110.0, 10.0, center=(-795.0, 0.0, 862.0)),
            brep_cyl(30.0, 32.0, at=(-795.0, 0.0, 856.0), axis=(0, 0, 1)),
        ),
        beacon_mast,
    )
    beacon_head = brep_fuse(
        brep_cyl(66.0, 80.0, at=(-795.0, 0.0, 1082.0), axis=(0, 0, 1)),
        *[brep_cyl(70.0, 5.0, at=(-795.0, 0.0, 1092.0 + i * 18.0), axis=(0, 0, 1)) for i in range(4)],
    )

    fx, _, fz = FRONT_AXLE
    outer_ring = brep_tube(310.0, 232.0, 5.0, at=(fx, 66.5, fz), axis=(0, 1, 0), centered=True)
    inner_carrier = brep_tube(238.0, 134.0, 5.5, at=(fx, 65.5, fz), axis=(0, 1, 0), centered=True)
    bobbins = [
        brep_cyl(13.0, 8.0, at=(fx + 117.0 * math.cos(2 * math.pi * k / 10), 66.0,
                                fz + 117.0 * math.sin(2 * math.pi * k / 10)), axis=(0, 1, 0), centered=True)
        for k in range(10)
    ]
    vent_holes = [
        brep_cyl(7.5, 12.0, at=(fx + (128.0 + 13.0 * (k % 2)) * math.cos(2 * math.pi * k / 24), 66.5,
                                fz + (128.0 + 13.0 * (k % 2)) * math.sin(2 * math.pi * k / 24)), axis=(0, 1, 0), centered=True)
        for k in range(24)
    ]
    brake_disc_front_L = brep_cut(brep_fuse(outer_ring, inner_carrier, *bobbins), *vent_holes)

    cal_c = (fx - 134.0 * math.cos(math.radians(24.0)), 66.5, fz + 134.0 * math.sin(math.radians(24.0)))
    brake_caliper_front_L = brep_fuse(
        brep_box(92.0, 46.0, 52.0, center=cal_c, rot_y_deg=-66.0),
        brep_cyl(32.0, 50.0, at=(cal_c[0] - 12.0, 66.5, cal_c[2] + 18.0), axis=(0, 1, 0), centered=True),
        brep_cyl(32.0, 50.0, at=(cal_c[0] + 14.0, 66.5, cal_c[2] - 18.0), axis=(0, 1, 0), centered=True),
    )

    rx, _, rz = REAR_AXLE
    brake_rear_assy = brep_fuse(
        brep_tube(256.0, 168.0, 5.2, at=(rx, -78.0, rz), axis=(0, 1, 0), centered=True),
        brep_box(76.0, 42.0, 46.0, center=(rx + 96.0, -78.0, rz + 72.0), rot_y_deg=38.0),
    )

    # Cast 10-Spoke Matte-Black Alloy Wheel Rims + Rear Tire Hugger Fender (closing hollow tire-ring silhouette!)
    f_spokes = [
        brep_pipe([
            (fx + 52.0 * math.cos(2 * math.pi * k / 10), (-18.0 if k % 2 else 18.0), fz + 52.0 * math.sin(2 * math.pi * k / 10)),
            (fx + 214.0 * math.cos(2 * math.pi * k / 10 + (0.16 if k % 2 else -0.16)), 0.0,
             fz + 214.0 * math.sin(2 * math.pi * k / 10 + (0.16 if k % 2 else -0.16))),
        ], 15.0)
        for k in range(10)
    ]
    wheel_rim_front = brep_fuse(
        brep_cyl(116.0, 106.0, at=(fx, 0.0, fz), axis=(0, 1, 0), centered=True),
        brep_tube(452.0, 420.0, 92.0, at=(fx, 0.0, fz), axis=(0, 1, 0), centered=True),
        *f_spokes,
    )

    r_spokes = [
        brep_pipe([
            (rx + 62.0 * math.cos(2 * math.pi * k / 10), (-26.0 if k % 2 else 26.0), rz + 62.0 * math.sin(2 * math.pi * k / 10)),
            (rx + 216.0 * math.cos(2 * math.pi * k / 10 + (0.16 if k % 2 else -0.16)), 0.0,
             rz + 216.0 * math.sin(2 * math.pi * k / 10 + (0.16 if k % 2 else -0.16))),
        ], 16.5)
        for k in range(10)
    ]
    hug_angs = [math.radians(a) for a in (18.0, 46.0, 76.0)]
    hug_half = np.array([
        [(rx + 332.0 * math.sin(a), yv, rz + 332.0 * math.cos(a)) for a in hug_angs]
        for yv in (0.0, 52.0, 92.0)
    ], dtype=np.float64)
    hugger_rear = make_class_a_flanged_panel(
        _mirror_half_grid_across_y0(eval_structured_subd_grid(hug_half, mirror_u0_y0=True, levels=2)),
        wall=3.0, flange_depth=5.0, outward_hint=(0.6, 0.0, 0.8),
    )
    wheel_rim_rear = brep_fuse(
        brep_cyl(138.0, 142.0, at=(rx, 0.0, rz), axis=(0, 1, 0), centered=True),
        brep_tube(454.0, 420.0, 138.0, at=(rx, 0.0, rz), axis=(0, 1, 0), centered=True),
        *r_spokes,
    )

    mc_x, mc_y, mc_z = -45.0, 178.0, 368.0
    motor_case_L = brep_fuse(
        brep_cyl(176.0, 22.0, at=(mc_x, mc_y, mc_z), axis=(0, 1, 0), centered=False),
        brep_cyl(128.0, 32.0, at=(mc_x + 6.0, mc_y, mc_z - 4.0), axis=(0, 1, 0), centered=False),
        *[brep_cyl(14.0, 26.0, at=(mc_x + 80.0 * math.cos(2 * math.pi * k / 8), mc_y,
                                   mc_z + 80.0 * math.sin(2 * math.pi * k / 8)), axis=(0, 1, 0)) for k in range(8)],
    )

    footpeg_L = brep_fuse(
        brep_pipe([(-155, 192, 412), (-215, 206, 346), (-325, 198, 455), (-495, 208, 575), (-445, 162, 655)], 18.0),
        brep_box(108.0, 6.0, 62.0, center=(-245.0, 208.0, 396.0), rot_y_deg=-22.0),
        brep_cyl(22.0, 88.0, at=(-215.0, 206.0, 346.0), axis=(0, 1, 0)),
        brep_cyl(20.0, 78.0, at=(-495.0, 208.0, 575.0), axis=(0, 1, 0)),
    )

    # Sculpted Aero Handguard mounted directly to ORIGINAL `P2.STEP` handlebar (`06_ghi_dong_3_1` bar-end at 391, 379, 944)!
    hg_ctrl = np.array([
        [(448, 232.0, 982), (474, 305.0, 978), (438, 386.0, 966)],
        [(456, 236.0, 958), (484, 310.0, 954), (444, 392.0, 944)],
        [(446, 232.0, 934), (470, 305.0, 930), (434, 386.0, 922)],
    ], dtype=np.float64)
    handguard_L = brep_fuse(
        make_class_a_flanged_panel(eval_structured_subd_grid(hg_ctrl, u_creases={1: 1.8}, levels=2),
                                   wall=2.8, flange_depth=5.5, outward_hint=(0.88, 0.44, 0.12)),
        brep_pipe([(391.0, 379.0, 944.0), (416.0, 392.0, 944.0), (442.0, 392.0, 944.0)], 12.0),
        brep_pipe([(432.0, 234.0, 958.0), (454.0, 236.0, 958.0)], 11.0),
    )

    kickstand = brep_fuse(
        brep_box(36.0, 24.0, 36.0, center=(-165.0, 178.0, 212.0)),
        brep_pipe([(-165.0, 182.0, 212.0), (-265.0, 224.0, 142.0), (-315.0, 248.0, 96.0)], 18.0),
        brep_box(58.0, 44.0, 8.0, center=(-318.0, 250.0, 92.0), rot_y_deg=12.0),
    )

    st_loops = [
        [(495, 244, 818), (495, 251, 826), (495, 244, 834), (495, 238, 826)],
        [(545, 238, 832), (545, 246, 841), (545, 238, 850), (545, 232, 841)],
        [(595, 230, 846), (595, 237, 854), (595, 230, 862), (595, 224, 854)],
    ]
    strobe_side_L = brep_loft_solid(st_loops, ruled=False)

    return {
        "BRKT_HEAD_STAY": brkt_head_stay,
        "BRKT_SIDE_UPPER_L": brkt_side_upper_L,
        "BRKT_BELLY_L": brkt_belly_L,
        "BRKT_FENDER_L": brkt_fender_L,
        "BRKT_SEAT_LATCH": brkt_seat_latch,
        "PANNIER_RACK_L": pannier_rack_L,
        "BRKT_BEACON_MAST": brkt_beacon,
        "BEACON_MAST_TUBE": beacon_mast,
        "BEACON_HEAD_RED": beacon_head,
        "BRAKE_DISC_FRONT_L": brake_disc_front_L,
        "BRAKE_CALIPER_FRONT_L": brake_caliper_front_L,
        "BRAKE_REAR_ASSY": brake_rear_assy,
        "WHEEL_RIM_FRONT": wheel_rim_front,
        "WHEEL_RIM_REAR": wheel_rim_rear,
        "REAR_HUGGER_FENDER": hugger_rear,
        "MOTOR_CASE_SCULPT_L": motor_case_L,
        "FOOTPEG_ASSY_L": footpeg_L,
        "HANDGUARD_L": handguard_L,
        "KICKSTAND_ASSY": kickstand,
        "STROBE_SIDE_L": strobe_side_L,
    }


STYLE_COLORS = {
    "FAIRING_NOSE_UPPER":    "#F2F4F7",
    "FAIRING_SIDE_UPPER_L":  "#F2F4F7",
    "FAIRING_SIDE_UPPER_R":  "#F2F4F7",
    "FAIRING_BELLY_L":       "#F2F4F7",
    "FAIRING_BELLY_R":       "#F2F4F7",
    "TANK_CLASS_A":          "#F2F4F7",
    "FENDER_FRONT":          "#F2F4F7",
    "FENDER_GUARD_L":        "#F2F4F7",
    "FENDER_GUARD_R":        "#F2F4F7",
    "TAIL_COWL_L":           "#F2F4F7",
    "TAIL_COWL_R":           "#F2F4F7",
    "PANNIER_LID_L":         "#F2F4F7",
    "PANNIER_LID_R":         "#F2F4F7",
    "TRIM_RED_UPPER_L":      "#C81420",
    "TRIM_RED_UPPER_R":      "#C81420",
    "TRIM_RED_BELLY_L":      "#C81420",
    "TRIM_RED_BELLY_R":      "#C81420",
    "TRIM_RED_TAIL_L":       "#C81420",
    "TRIM_RED_TAIL_R":       "#C81420",
    "TRIM_RED_TANK_L":       "#C81420",
    "TRIM_RED_TANK_R":       "#C81420",
    "PANNIER_TRIM_L":        "#C81420",
    "PANNIER_TRIM_R":        "#C81420",
    "OPTIC_DRL_BLADE_L":     "#FFA830",
    "OPTIC_DRL_BLADE_R":     "#FFA830",
    "OPTIC_REFLECTOR_L":     "#DCE2EA",
    "OPTIC_REFLECTOR_R":     "#DCE2EA",
    "OPTIC_LENS_L":          "#EAF2FC",
    "OPTIC_LENS_R":          "#EAF2FC",
    "OPTIC_FRIT_L":          "#121418",
    "OPTIC_FRIT_R":          "#121418",
    "OPTIC_HOUSING_L":       "#16181D",
    "OPTIC_HOUSING_R":       "#16181D",
    "WINDSCREEN_AERO":       "#DCE6F2",
    "STROBE_FRONT_RED":      "#EE1A24",
    "STROBE_FRONT_BLUE":     "#0E6BFF",
    "STROBE_SIDE_L":         "#0E6BFF",
    "STROBE_SIDE_R":         "#0E6BFF",
    "TAILLIGHT_ASSY":        "#DC141E",
    "BEACON_HEAD_RED":       "#EE1A24",
    "BRAKE_DISC_FRONT_L":    "#C8CFD8",
    "BRAKE_DISC_FRONT_R":    "#C8CFD8",
    "BRAKE_CALIPER_FRONT_L": "#8C7238",
    "BRAKE_CALIPER_FRONT_R": "#8C7238",
    "BRAKE_REAR_ASSY":       "#B8C0CA",
    "MOTOR_CASE_SCULPT_L":   "#7A7064",
    "MOTOR_CASE_SCULPT_R":   "#7A7064",
    "FOOTPEG_ASSY_L":        "#AEB5BE",
    "FOOTPEG_ASSY_R":        "#AEB5BE",
    "LICENSE_PLATE":         "#E6E8EC",
}


def _load_cached_p2_breps(brep_dir: str) -> dict[str, TopoDS_Shape]:
    mpath = os.path.join(brep_dir, "manifest.json")
    if not os.path.isfile(mpath):
        return {}
    out = {}
    builder = BRep_Builder()
    with open(mpath, encoding="utf-8") as f:
        items = json.load(f)
    for it in items:
        fp = os.path.join(brep_dir, it["brep"])
        if os.path.isfile(fp):
            s = TopoDS_Shape()
            BRepTools.Read_s(s, fp, builder)
            out[it["label"]] = s
    return out


def build_nt1100_class_a_project(
    project_dir: str,
    chassis_brep_dir: str | None = None,
    chassis_stl_dir: str | None = None,
    include_p2_in_step: bool = True,
) -> dict:
    t0 = time.time()
    KERNEL_NOTES.clear()
    out_dir = os.path.join(project_dir, "out")
    stl_dir = os.path.join(project_dir, "work", "style_stl")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(stl_dir, exist_ok=True)

    (nose, nose_half_grid, side_L, side_grid_L, trim_u_L, joggle_L,
     inner_cowl_L, gill_L, optics_L, dts_seam) = build_master_nose_and_side_fairing()
    (belly_L, belly_grid_L, trim_b_L, belly_skid,
     tank, tank_half_grid, trim_tank_L, service_hatch, knee_shroud_L) = build_calibrated_belly_and_tank()
    windscreen, dash, ws_rail_L, str_f_red, str_f_blu, mirror_L = build_calibrated_windscreen_and_cockpit()
    (fender_f, fguard_L, seat_r, seat_p, tail_L, trim_t_L, undertray,
     taillight, rfender, plate, pan_body_L, pan_lid_L, pan_trim_L) = build_calibrated_fender_seat_tail_panniers()
    mech = build_mounts_and_oem_dressup()

    style_parts: dict[str, TopoDS_Shape] = {
        "FAIRING_NOSE_UPPER":    nose,
        "OPTIC_HOUSING_L":       optics_L["housing"],
        "OPTIC_HOUSING_R":       brep_mirror_y(optics_L["housing"]),
        "OPTIC_REFLECTOR_L":     optics_L["reflector_chrome"],
        "OPTIC_REFLECTOR_R":     brep_mirror_y(optics_L["reflector_chrome"]),
        "OPTIC_DRL_BLADE_L":     optics_L["drl_guide"],
        "OPTIC_DRL_BLADE_R":     brep_mirror_y(optics_L["drl_guide"]),
        "OPTIC_FRIT_L":          optics_L["frit_border"],
        "OPTIC_FRIT_R":          brep_mirror_y(optics_L["frit_border"]),
        "OPTIC_LENS_L":          optics_L["outer_lens"],
        "OPTIC_LENS_R":          brep_mirror_y(optics_L["outer_lens"]),

        "WINDSCREEN_AERO":       windscreen,
        "DASH_INNER_SHROUD":     dash,
        "WINDSCREEN_BRKT_L":     ws_rail_L,
        "WINDSCREEN_BRKT_R":     brep_mirror_y(ws_rail_L),
        "STROBE_FRONT_RED":      str_f_red,
        "STROBE_FRONT_BLUE":     str_f_blu,
        "MIRROR_L":              mirror_L,
        "MIRROR_R":              brep_mirror_y(mirror_L),

        "FAIRING_SIDE_UPPER_L":  side_L,
        "FAIRING_SIDE_UPPER_R":  brep_mirror_y(side_L),
        "TRIM_RED_UPPER_L":      trim_u_L,
        "TRIM_RED_UPPER_R":      brep_mirror_y(trim_u_L),
        "JOGGLE_SEAM_NOSE_L":    joggle_L,
        "JOGGLE_SEAM_NOSE_R":    brep_mirror_y(joggle_L),
        "INNER_AERO_COWL_L":     inner_cowl_L,
        "INNER_AERO_COWL_R":     brep_mirror_y(inner_cowl_L),
        "AERO_GILL_LOUVER_L":    gill_L,
        "AERO_GILL_LOUVER_R":    brep_mirror_y(gill_L),
        "STROBE_SIDE_L":         mech["STROBE_SIDE_L"],
        "STROBE_SIDE_R":         brep_mirror_y(mech["STROBE_SIDE_L"]),

        "FAIRING_BELLY_L":       belly_L,
        "FAIRING_BELLY_R":       brep_mirror_y(belly_L),
        "TRIM_RED_BELLY_L":      trim_b_L,
        "TRIM_RED_BELLY_R":      brep_mirror_y(trim_b_L),
        "BELLY_SKID_PAN":        belly_skid,

        "TANK_CLASS_A":          tank,
        "TRIM_RED_TANK_L":       trim_tank_L,
        "TRIM_RED_TANK_R":       brep_mirror_y(trim_tank_L),
        "SERVICE_HATCH_CHARGE":  service_hatch,
        "KNEE_SHROUD_L":         knee_shroud_L,
        "KNEE_SHROUD_R":         brep_mirror_y(knee_shroud_L),

        "FENDER_FRONT":          fender_f,
        "FENDER_GUARD_L":        fguard_L,
        "FENDER_GUARD_R":        brep_mirror_y(fguard_L),

        "SEAT_RIDER":            seat_r,
        "SEAT_PILLION":          seat_p,
        "TAIL_COWL_L":           tail_L,
        "TAIL_COWL_R":           brep_mirror_y(tail_L),
        "TRIM_RED_TAIL_L":       trim_t_L,
        "TRIM_RED_TAIL_R":       brep_mirror_y(trim_t_L),
        "TAIL_UNDERTRAY":        undertray,
        "TAILLIGHT_ASSY":        taillight,
        "REAR_FENDER_TAG":       rfender,
        "LICENSE_PLATE":         plate,

        "PANNIER_BODY_L":        pan_body_L,
        "PANNIER_BODY_R":        brep_mirror_y(pan_body_L),
        "PANNIER_LID_L":         pan_lid_L,
        "PANNIER_LID_R":         brep_mirror_y(pan_lid_L),
        "PANNIER_TRIM_L":        pan_trim_L,
        "PANNIER_TRIM_R":        brep_mirror_y(pan_trim_L),

        "BRKT_HEAD_STAY":        mech["BRKT_HEAD_STAY"],
        "BRKT_SIDE_UPPER_L":     mech["BRKT_SIDE_UPPER_L"],
        "BRKT_SIDE_UPPER_R":     brep_mirror_y(mech["BRKT_SIDE_UPPER_L"]),
        "BRKT_BELLY_L":          mech["BRKT_BELLY_L"],
        "BRKT_BELLY_R":          brep_mirror_y(mech["BRKT_BELLY_L"]),
        "BRKT_FENDER_L":         mech["BRKT_FENDER_L"],
        "BRKT_FENDER_R":         brep_mirror_y(mech["BRKT_FENDER_L"]),
        "BRKT_SEAT_LATCH":       mech["BRKT_SEAT_LATCH"],
        "PANNIER_RACK_L":        mech["PANNIER_RACK_L"],
        "PANNIER_RACK_R":        brep_mirror_y(mech["PANNIER_RACK_L"]),
        "BRKT_BEACON_MAST":      mech["BRKT_BEACON_MAST"],
        "BEACON_MAST_TUBE":      mech["BEACON_MAST_TUBE"],
        "BEACON_HEAD_RED":       mech["BEACON_HEAD_RED"],

        "BRAKE_DISC_FRONT_L":    mech["BRAKE_DISC_FRONT_L"],
        "BRAKE_DISC_FRONT_R":    brep_mirror_y(mech["BRAKE_DISC_FRONT_L"]),
        "BRAKE_CALIPER_FRONT_L": mech["BRAKE_CALIPER_FRONT_L"],
        "BRAKE_CALIPER_FRONT_R": brep_mirror_y(mech["BRAKE_CALIPER_FRONT_L"]),
        "BRAKE_REAR_ASSY":       mech["BRAKE_REAR_ASSY"],
        "WHEEL_RIM_FRONT":       mech["WHEEL_RIM_FRONT"],
        "WHEEL_RIM_REAR":        mech["WHEEL_RIM_REAR"],
        "REAR_HUGGER_FENDER":    mech["REAR_HUGGER_FENDER"],
        "MOTOR_CASE_SCULPT_L":   mech["MOTOR_CASE_SCULPT_L"],
        "MOTOR_CASE_SCULPT_R":   brep_mirror_y(mech["MOTOR_CASE_SCULPT_L"]),
        "FOOTPEG_ASSY_L":        mech["FOOTPEG_ASSY_L"],
        "FOOTPEG_ASSY_R":        brep_mirror_y(mech["FOOTPEG_ASSY_L"]),
        "HANDGUARD_L":           mech["HANDGUARD_L"],
        "HANDGUARD_R":           brep_mirror_y(mech["HANDGUARD_L"]),
        "KICKSTAND_ASSY":        mech["KICKSTAND_ASSY"],
    }

    fit_rules = style_fit.load(project_dir)
    fit_actions = []
    if fit_rules:
        chassis_for_fit = _load_cached_p2_breps(chassis_brep_dir) if chassis_brep_dir else {}
        style_parts, fit_actions = style_fit.apply(style_parts, chassis_for_fit, fit_rules)

    for f in os.listdir(stl_dir):
        if f.endswith(".stl"):
            os.remove(os.path.join(stl_dir, f))
    invalid = part_problems(style_parts)          # every part, mirrored copies too: one valid closed solid each
    for name, shp in style_parts.items():
        export_shape_stl(shp, os.path.join(stl_dir, f"{name}.stl"))
    write_parts(style_parts, project_dir)         # the solids `cadfabric style check` measures
    print(f"  [1/3] Exported {len(style_parts)} parts in {time.time()-t0:.2f}s (not one valid solid: {invalid or 'none'})", flush=True)

    cagd_fairness = audit_cagd_surface_fairness({
        "FAIRING_NOSE_UPPER": nose_half_grid,
        "FAIRING_SIDE_UPPER_L": side_grid_L,
        "FAIRING_BELLY_L": belly_grid_L,
        "TANK_CLASS_A": tank_half_grid,
    })

    colors_full = {k: STYLE_COLORS.get(k, STYLE_COLORS.get(k.rsplit("_", 1)[0], "#242830")) for k in style_parts}
    bw_step = os.path.join(out_dir, "bodywork_class_a.step")
    export_named_step(style_parts, colors_full, bw_step, assy_name="NT1100_ClassA_Bodywork")

    p2_breps = _load_cached_p2_breps(chassis_brep_dir) if (include_p2_in_step and chassis_brep_dir) else {}
    unified_parts = dict(style_parts)
    for lbl, s in p2_breps.items():
        unified_parts[lbl] = s
        low = lbl.lower()
        if "phuoc" in low: colors_full[lbl] = "#C89C3B"
        elif "gap_sau" in low or "chang_ba" in low or "ghi_dong" in low: colors_full[lbl] = "#A8AEB6"
        elif "banh" in low: colors_full[lbl] = "#181A1E"
        else: colors_full[lbl] = "#262A30"

    uni_step = os.path.join(out_dir, "assembly.step")
    export_named_step(unified_parts, colors_full, uni_step, assy_name="NT1100_ClassA_Unified_P2")

    tar_path = os.path.join(out_dir, "stl.tar")
    with tarfile.open(tar_path, "w") as tf:
        for name in style_parts:
            tf.add(os.path.join(stl_dir, f"{name}.stl"), arcname=f"{name}.stl")
        if chassis_stl_dir and os.path.isdir(chassis_stl_dir):
            for fn in sorted(os.listdir(chassis_stl_dir)):
                if fn.endswith(".stl"):
                    tf.add(os.path.join(chassis_stl_dir, fn), arcname=fn)

    zebra_py = write_blender_zebra_script(
        stl_dir=stl_dir,
        out_png=os.path.join(out_dir, "renders", "Render_Zebra_ClassA.png"),
        script_path=os.path.join(project_dir, "work", "render_zebra.py"),
    )

    report = {
        "pipeline": "cadfabric.style",
        "version": "0.2.0-metrology",
        "archetype": "sport_touring_nt1100",
        "style_parts_count": len(style_parts),
        "p2_chassis_parts_count": len(p2_breps),
        "total_unified_parts": len(unified_parts),
        "invalid_solids": invalid,
        "fit_actions": fit_actions,
        "kernel_notes": list(KERNEL_NOTES),
        "design_parameters": {"return_flange_depth_mm": 8.5},
        "dts_seam_qa": dict(dts_seam, measured_on="design grids before trimming (intent, not the built solids)"),
        "cagd_fairness_qa": dict(cagd_fairness, measured_on="design grids before trimming (intent, not the built solids)"),
        "assembly_step_mb": round(os.path.getsize(uni_step) / 1e6, 2),
        "bodywork_step_mb": round(os.path.getsize(bw_step) / 1e6, 2),
        "zebra_script": zebra_py,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    with open(os.path.join(out_dir, "style_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report
