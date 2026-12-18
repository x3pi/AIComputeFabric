"""Standalone Clean-Slate Sovereign Blender Runner (`render_scene.py`).

Supports split Zone 04 (`mod_04a_interior.py` + `mod_04b_landscape.py`) with full fallback
to legacy `mod_04_landscape_interior.py`, plus camera sightline clearance & 3D self-inspection.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys

import bpy

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import scene_core as SC  # noqa: E402
import mod_01_structure_envelope as M1  # noqa: E402
import mod_02_facade_joinery as M2  # noqa: E402
import mod_03_materials_lighting as M3  # noqa: E402

_HAS_SPLIT_Z04 = os.path.isfile(os.path.join(_HERE, "mod_04a_interior.py")) and os.path.isfile(os.path.join(_HERE, "mod_04b_landscape.py"))
if _HAS_SPLIT_Z04:
    M4A = importlib.import_module("mod_04a_interior")
    M4B = importlib.import_module("mod_04b_landscape")
    _ZONE4_MODS = (M4A, M4B)
else:
    M4 = importlib.import_module("mod_04_landscape_interior")
    _ZONE4_MODS = (M4,)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--cams", default="front,angle34", help="Comma-separated: front,angle34,aerial,closeup,twilight,section_aa,all")
    ap.add_argument("--samples", type=int, default=28)
    ap.add_argument("--hero-samples", type=int, default=0)
    ap.add_argument("--light", default="auto")
    ap.add_argument("--res-scale", type=float, default=1.0)
    ap.add_argument("--hero-res-scale", type=float, default=0.0)
    ap.add_argument("--save-blend", default="")
    ap.add_argument("--export-glb", default="")
    args = ap.parse_args(argv)

    with open(os.path.join(_HERE, "brief.json"), "r", encoding="utf-8") as bf:
        brief = json.load(bf)
    with open(os.path.join(_HERE, "resources_manifest.json"), "r", encoding="utf-8") as rf:
        manifest = json.load(rf)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    backend = SC.configure_cycles_optix(sc, samples=args.samples)
    SC.setup_compositor(sc)

    col_struct = bpy.data.collections.new("Sov_Structure")
    col_facade = bpy.data.collections.new("Sov_Facade")
    col_light = bpy.data.collections.new("Sov_Lighting")
    col_interior = bpy.data.collections.new("Sov_Interior")
    col_land = bpy.data.collections.new("Sov_LandscapeInterior")
    col_bim = bpy.data.collections.new("BIM_OpenBIM_Core")
    for c in (col_struct, col_facade, col_light, col_interior, col_land, col_bim):
        sc.collection.children.link(c)

    ph = manifest.get("polyhaven_pack") or {}
    models_manifest = ph.get("models") or {}
    pbr_packs = {k: v for k, v in (ph.get("pbr_textures") or {}).items() if v and os.path.isdir(v)}
    hdris = ph.get("hdris") or {}
    brief["pbr_packs"] = pbr_packs
    brief["available_cc0_models"] = sorted(models_manifest.keys())

    ctx = {
        "bpy": bpy,
        "scene": sc,
        "brief": brief,
        "manifest": manifest,
        "pbr_packs": pbr_packs,
        "hdris": hdris,
        "spec_fixtures": brief.get("spec_fixtures") or [],
        "collections": {
            "structure": col_struct,
            "facade": col_facade,
            "lighting": col_light,
            "interior": col_interior,
            "landscape": col_land,
            "bim_core": col_bim,
        },
        "helpers": {
            "place_photoreal_asset": SC.create_asset_placer(models_manifest),
        },
    }

    # Run M4a/M4b (or M4) BEFORE M3 so M3 upgrades all materials cleanly
    mod_reports = []
    for mod in (M1, M2, *_ZONE4_MODS, M3):
        mod_reports.append(mod.build(ctx))
    mod_reports.append(SC.build_bim_core(ctx))

    all_geo_cols = [col_struct, col_facade, col_interior, col_land, col_bim]

    bpy.context.view_layer.update()
    uv_count = 0
    for c in all_geo_cols:
        for obj in c.objects:
            if obj.type == "MESH" and not obj.get("preserve_uv"):
                if SC.apply_uvmap_metric_1m(obj, "UVMap_Metric_1m"):
                    uv_count += 1

    SC.sanitize_mesh_normals(all_geo_cols)
    qa_res = SC.run_mesh_qa(all_geo_cols, manifest.get("mesh_qa_path"))

    if args.save_blend:
        bpath = os.path.abspath(os.path.join(_HERE, args.save_blend))
        try:
            bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
        except Exception:
            pass
        bpy.ops.wm.save_as_mainfile(filepath=bpath, compress=True)
        b1 = bpath + "1"
        if os.path.isfile(b1):
            try:
                os.remove(b1)
            except OSError:
                pass

    cam_data = bpy.data.cameras.new("SovereignCam")
    cam_obj = bpy.data.objects.new("SovereignCam", cam_data)
    sc.collection.objects.link(cam_obj)
    sc.camera = cam_obj

    pcore = brief["primary_core"]
    cx, cz, sx, sz, y0 = float(pcore["cx"]), float(pcore["cz"]), float(pcore["sx"]), float(pcore["sz"]), float(pcore["y0"])
    fh = float(brief["floor_height_m"])
    floors = max(1, int(brief["floors"]))
    span_y = max(3.5, floors * fh + 0.9)
    front_z = cz + sz * 0.5
    eff_light = str(args.light or "auto").strip().lower()
    if eff_light in ("", "auto"):
        eff_light = str(brief.get("lighting_mode") or "blue_hour").strip().lower()
    hero_dist = max(11.5, span_y * 1.85, sx * 1.75)
    eye_y = 1.60 if floors == 1 else 2.10
    hero_tgt = (cx, y0 + span_y * (0.44 if floors == 1 else 0.48), cz + sz * (0.16 if floors == 1 else 0.12))
    front_x = cx if floors == 1 else (cx + max(1.1, sx * 0.20))
    front_lens = 32.0 if floors == 1 else 28.0
    close_y = y0 + (min(fh * 0.52, span_y * 0.45) if floors == 1 else fh * 1.38)

    custom_cams = ctx.get("custom_cameras") if isinstance(ctx.get("custom_cameras"), dict) else {}
    int_cfg = custom_cams.get("interior") if isinstance(custom_cams.get("interior"), dict) else {}
    int_pos = tuple(int_cfg["pos"]) if isinstance(int_cfg.get("pos"), (list, tuple)) and len(int_cfg["pos"]) == 3 else (cx - sx * 0.14, y0 + 1.48, cz - sz * 0.28)
    int_tgt = tuple(int_cfg["tgt"]) if isinstance(int_cfg.get("tgt"), (list, tuple)) and len(int_cfg["tgt"]) == 3 else (cx + sx * 0.04, y0 + 1.40, front_z + 0.6)
    int_lens = float(int_cfg.get("lens_mm") or 22.0)

    all_cams = {
        "front": ("01_hero_front.png", eff_light, (front_x, eye_y, front_z + hero_dist), hero_tgt, front_lens, 0.02 if floors == 1 else 0.03, 1024, 576, True),
        "angle34": ("02_angle_34_hero.png", eff_light, (cx + max(6.0, sx * 1.15, span_y * 0.62), eye_y + 0.6, front_z + hero_dist * 0.88), hero_tgt, 26.0, 0.03 if floors == 1 else 0.04, 1024, 576, True),
        "aerial": ("03_aerial_axon.png", "daylight", (cx - max(7.5, sx * 1.35), y0 + max(5.8, span_y * 1.35), front_z + hero_dist * 0.95), (cx, y0 + span_y * 0.40, cz), 28.0, 0.01, 960, 540, False),
        "closeup": ("04_closeup_material.png", eff_light, (cx + sx * 0.38, close_y, front_z + max(4.8, sx * 0.72)), (cx - sx * 0.08, close_y, front_z - 0.10), 40.0, 0.0, 960, 540, False),
        "twilight": ("05_twilight_glow.png", "blue_hour", (cx + max(6.0, sx * 1.15), eye_y + 0.2, front_z + hero_dist * 0.90), hero_tgt, 26.0, 0.03, 1024, 576, False),
        "interior": ("07_interior_hero.png", str(int_cfg.get("light") or eff_light), int_pos, int_tgt, int_lens, 0.0, 1024, 576, True),
    }

    req = [c.strip().lower() for c in str(args.cams).split(",") if c.strip()]
    if "all" in req:
        req = ["front", "angle34", "aerial", "closeup", "twilight", "section_aa", "interior", "plan_cutaway"]

    rdir = os.path.join(_HERE, "renders")
    os.makedirs(rdir, exist_ok=True)
    rendered = []

    self_inspection = {}
    parity_2d_3d = {}
    try:
        cam_ray_map = {k: (v[2], v[3]) for k, v in all_cams.items()}
        parity_2d_3d = SC.verify_2d_3d_geometric_parity(
            [col_struct], [col_facade], [col_interior], [col_light], [col_bim], brief
        )
        self_inspection = {
            "collisions": SC.inspect_interior_collisions_3d([col_interior, col_land, col_bim], [col_struct, col_bim]),
            "sightlines": SC.verify_window_sightlines(cam_ray_map, [col_land], pcore),
            "materials_pbr": SC.audit_scene_materials_pbr(all_geo_cols),
            "parity_2d_3d": parity_2d_3d,
        }
    except Exception:
        self_inspection = {}
        parity_2d_3d = {}

    for ckey in req:
        if ckey in ("section_aa", "plan_cutaway"):
            continue
        if ckey not in all_cams:
            continue
        fname, lmode, cpos, ctgt, lens, sh_y, rx, ry, is_hero = all_cams[ckey]
        use_scale = float(args.hero_res_scale) if (is_hero and float(args.hero_res_scale) > 0.0) else float(args.res_scale)
        use_spp = int(args.hero_samples) if (is_hero and int(args.hero_samples) > 0) else int(args.samples)
        sc.cycles.samples = max(4, use_spp)
        sc.render.resolution_x = max(320, int(round(rx * use_scale)))
        sc.render.resolution_y = max(180, int(round(ry * use_scale)))
        hdri_p = hdris.get(lmode) or hdris.get("blue_hour")
        custom_fn = ctx.get("custom_world_fn")
        if callable(custom_fn):
            custom_fn(sc, lmode, hdri_p)
        else:
            raw_ov = ctx.get("lighting_overrides")
            ov = raw_ov.get(lmode, raw_ov) if isinstance(raw_ov, dict) and lmode in raw_ov else raw_ov
            ov_kw = (
                {k: v for k, v in ov.items() if k in ("strength", "rot_z_deg", "tint_rgb", "tint_factor", "sun_energy", "exposure")}
                if isinstance(ov, dict)
                else {}
            )
            SC.setup_hdri_world(sc, lmode, hdri_p, **ov_kw)
        SC.point_camera(cam_obj, cpos, ctgt, lens_mm=lens, shift_y=sh_y, use_dof=(ckey != "interior"), fstop=8.0)
        out_p = os.path.join(rdir, fname)
        sc.render.filepath = out_p
        hidden_prev = []
        if ckey != "interior":
            hidden_prev = SC.apply_camera_sightline_clearance(ckey, cpos, ctgt, [col_land], pcore)
        try:
            bpy.ops.render.render(write_still=True)
        finally:
            for hobj, prev_hide in hidden_prev:
                try:
                    hobj.hide_render = prev_hide
                except Exception:
                    pass
        if os.path.isfile(out_p):
            rendered.append(out_p)

    if "section_aa" in req:
        sc.cycles.samples = max(4, int(args.samples))
        sc.render.resolution_x = max(320, int(round(1024 * float(args.res_scale))))
        sc.render.resolution_y = max(180, int(round(576 * float(args.res_scale))))
        sec_p = os.path.join(rdir, "06_section_AA_cutaway.png")
        mp_sec = SC._bim_envelope_mapper(brief)
        bim_core = brief.get("bim_core") or {}
        has_ug = any(float(eq.get("cy") or 0.0) < -0.1 for eq in (bim_core.get("mep_equipment") or []))
        has_roof_eq = any(str(eq.get("kind") or "").upper() in ("ROOF_TANK", "SOLAR_HEATER") for eq in (bim_core.get("mep_equipment") or []))
        sec_cut_x = cx
        stairs_list = bim_core.get("stairs") or []
        if stairs_list and stairs_list[0].get("stair_x_range_yup"):
            stx0, stx1 = stairs_list[0]["stair_x_range_yup"]
            mx0, mx1 = mp_sec["map_x"](stx0), mp_sec["map_x"](stx1)
            sec_cut_x = min(mp_sec["ax1"] - 0.45, max(cx + 0.35, mx0 + (mx1 - mx0) * 0.42))
        sec_ymin = -1.75 if has_ug else min(y0, 0.0)
        sec_ymax = max(y0 + span_y, (mp_sec["roof_deck_y"] + 1.75) if has_roof_eq else (mp_sec["y_tops"][-1] + 0.6))
        bounds_yup = {
            "min": [mp_sec["ax0"] - 0.4, sec_ymin, mp_sec["az0"] - 0.6],
            "max": [mp_sec["ax1"] + 0.4, sec_ymax, mp_sec["az1"] + 1.4],
        }
        SC.run_section_aa_cutaway(
            sc,
            cam_obj,
            all_geo_cols,
            sec_cut_x,
            sec_p,
            bounds_yup,
            hdris.get("daylight"),
        )
        if os.path.isfile(sec_p):
            rendered.append(sec_p)

    plan_ortho_by_storey = {}
    if "plan_cutaway" in req:
        is_cinema_pass = int(args.hero_samples) >= 128
        pc_spp = max(96, int(args.samples)) if is_cinema_pass else max(4, int(args.samples))
        pc_scale = max(1.25, float(args.res_scale)) if is_cinema_pass else float(args.res_scale)
        sc.cycles.samples = pc_spp
        sc.render.resolution_x = max(320, int(round(1024 * pc_scale)))
        sc.render.resolution_y = max(180, int(round(576 * pc_scale)))
        pc_p = os.path.join(rdir, "08_floorplan_cutaway.png")
        pc_ortho_p = os.path.join(rdir, "09_plan_ortho_topdown.png")
        mp_pc = SC._bim_envelope_mapper(brief)
        pc_cfg = custom_cams.get("plan_cutaway") if isinstance(custom_cams.get("plan_cutaway"), dict) else {}
        cut_y = float(pc_cfg.get("cut_y") or (y0 + fh - 0.14))
        pc_pos = tuple(pc_cfg["pos"]) if isinstance(pc_cfg.get("pos"), (list, tuple)) and len(pc_cfg["pos"]) == 3 else None
        pc_tgt = tuple(pc_cfg["tgt"]) if isinstance(pc_cfg.get("tgt"), (list, tuple)) and len(pc_cfg["tgt"]) == 3 else None
        pc_lens = float(pc_cfg.get("lens_mm") or 34.0)
        pc_bounds = {
            "min": [mp_pc["ax0"] - 1.2, y0, mp_pc["az0"] - 1.2],
            "max": [mp_pc["ax1"] + 1.2, y0 + fh, mp_pc["az1"] + 2.4],
        }
        SC.run_horizontal_plan_cutaway(
            sc,
            cam_obj,
            all_geo_cols,
            cut_y,
            pc_p,
            pc_bounds,
            hdris.get("daylight"),
            cam_pos_yup=pc_pos,
            cam_tgt_yup=pc_tgt,
            lens_mm=pc_lens,
            ortho_out_path=pc_ortho_p,
        )
        if os.path.isfile(pc_p):
            rendered.append(pc_p)
        if os.path.isfile(pc_ortho_p):
            rendered.append(pc_ortho_p)

        # Render per-storey orthographic cutaway slices (`09_plan_ortho_F1.png`, `09_plan_ortho_F2.png`, ...)
        l2d = brief.get("layout_2d") if isinstance(brief.get("layout_2d"), dict) else {}
        z_datums = l2d.get("z_datums_m") if isinstance(l2d.get("z_datums_m"), dict) else {}
        hab_slices = []
        for sid, zd in z_datums.items():
            if not isinstance(zd, dict) or zd.get("is_roof"):
                continue
            hab_slices.append((
                str(sid),
                int(zd.get("idx") or 0),
                float(zd.get("y_floor") or y0),
                float(zd.get("ortho_cut_y") or (float(zd.get("y_floor") or y0) + 1.20)),
                float(zd.get("height_m") or fh),
            ))
        hab_slices.sort(key=lambda t: t[1])
        if not hab_slices:
            hab_slices = [(f"F{k + 1}", k, y0 + k * fh, y0 + k * fh + 1.20, fh) for k in range(floors)]
        for sid, s_idx, s_yf, s_cut_y, s_fh in hab_slices:
            s_ortho_p = os.path.join(rdir, f"09_plan_ortho_{sid}.png")
            s_bounds = {
                "min": [mp_pc["ax0"] - 1.2, s_yf, mp_pc["az0"] - 1.2],
                "max": [mp_pc["ax1"] + 1.2, s_yf + s_fh, mp_pc["az1"] + 2.4],
            }
            SC.run_horizontal_plan_cutaway(
                sc,
                cam_obj,
                all_geo_cols,
                s_cut_y,
                "",
                s_bounds,
                hdris.get("daylight"),
                ortho_out_path=s_ortho_p,
                y_min_yup=(s_yf - 0.30) if s_idx > 0 else None,
                render_perspective=False,
            )
            if os.path.isfile(s_ortho_p):
                plan_ortho_by_storey[sid] = s_ortho_p
                rendered.append(s_ortho_p)

    glb_info = None
    if args.export_glb:
        gpath = os.path.abspath(os.path.join(_HERE, args.export_glb))
        glb_info = SC.export_web_glb(sc, all_geo_cols, gpath, brief)

    payload = {
        "ok": True,
        "cycles_backend": backend,
        "uv_metric_1m_count": uv_count,
        "mesh_qa": qa_res,
        "self_inspection": self_inspection,
        "parity_2d_3d": parity_2d_3d,
        "plan_ortho_by_storey": plan_ortho_by_storey,
        "glb_export": glb_info,
        "modules": mod_reports,
        "renders": rendered,
    }
    print("SOVEREIGN_RENDER_OK:" + json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
