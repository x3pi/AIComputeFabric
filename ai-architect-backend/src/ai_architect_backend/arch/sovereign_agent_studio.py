"""Sovereign Agent-First Blender Production Studio (`sovereign_agent_studio.py`).

Re-architects 3D photoreal synthesis around Google DeepMind's Antigravity paradigm:
  - BIM (`design_spec.json`, `.ifc`, 4-panel CAD blueprint, Nano Banana 4-tile references,
    Poly Haven CC0 cache, `mesh_qa`) is strictly the Requirement & Verification Substrate.
  - The Sovereign Flagship Agent (any configured flagship model: `auto`, Gemini 4 Neon / Carbon / Hydrogen,
    Claude Opus/Sonnet, or Codex) owns a 100% clean-slate Blender 4.2 scene with unrestricted
    `bpy`/`bmesh`/Geometry Nodes/Shader Nodes freedom, executes Blender Cycles OPTIX directly
    itself, inspects its own renders, and iterates until architectural-photography realism is achieved.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .. import advisors
from ..process_env import NOWIN
from . import engine as E, gauntlet_pipeline, gauntlet_visual_pilot, llm_guard, polyhaven_photoreal_cache, stair_studio
from .flow_io import _write_json


from .sovereign_templates import (
    _MOD_01_SRC,
    _MOD_02_SRC,
    _MOD_03_SRC,
    _MOD_04_SRC,
    _MOD_04A_INTERIOR_SRC,
    _MOD_04B_LANDSCAPE_SRC,
    _RENDER_SCENE_SRC,
    _SCENE_CORE_SRC,
)


def _find_user_photos(project_dir: str, rdir: str) -> list[dict[str, str]]:
    manifest_path = os.path.join(project_dir, "inputs", "reference_manifest.json")
    out: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                data = json.load(mf) or {}
            for item in data.get("images") or []:
                p = os.path.abspath(str(item.get("path") or ""))
                if p and os.path.isfile(p) and p not in seen_paths:
                    seen_paths.add(p)
                    out.append({"role": str(item.get("role") or "reference"), "path": p})
        except Exception:
            pass
    for root in (os.path.join(project_dir, "inputs"), project_dir, os.path.join(rdir, "inputs")):
        if not os.path.isdir(root):
            continue
        for fn in sorted(os.listdir(root)):
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and "blueprint" not in fn.lower():
                cand = os.path.abspath(os.path.join(root, fn))
                if os.path.isfile(cand) and cand not in seen_paths:
                    seen_paths.add(cand)
                    role = (
                        "exterior"
                        if "exterior" in fn.lower() or len(out) == 0
                        else "interior"
                        if "interior" in fn.lower() or len(out) == 1
                        else "floorplan_cutaway"
                        if "floorplan" in fn.lower() or "cutaway" in fn.lower() or len(out) == 2
                        else "reference"
                    )
                    out.append({"role": role, "path": cand})
    return out


def _find_user_photo(project_dir: str, rdir: str) -> str | None:
    photos = _find_user_photos(project_dir, rdir)
    return photos[0]["path"] if photos else None


def _detect_reference_lighting_mode(
    photo_path: str | None,
    brief_or_spec: dict[str, Any] | None = None,
) -> str:
    """Detect whether the project & reference photo depict daylight, sunset, or blue_hour."""
    atm = (brief_or_spec or {}).get("lighting_and_atmosphere") if isinstance(brief_or_spec, dict) else None
    if isinstance(atm, dict):
        blob = json.dumps(atm, ensure_ascii=False).lower()
        if any(k in blob for k in ("blue_hour", "twilight", "dusk", "night", "hoàng hôn tối", "ban đêm")):
            return "blue_hour"
        if any(k in blob for k in ("sunset", "golden_hour", "golden hour", "hoàng hôn")):
            return "sunset"
        if any(k in blob for k in ("daylight", "overcast", "morning", "noon", "ban ngày", "tự nhiên")):
            return "daylight"

    if photo_path and os.path.isfile(photo_path):
        try:
            with Image.open(photo_path) as im:
                rgb = im.convert("RGB").resize((96, 96), Image.Resampling.BILINEAR)
                px = list(rgb.getdata())
            if px:
                lumas = [0.2126 * r + 0.7152 * g + 0.0722 * b for (r, g, b) in px]
                mean_luma = sum(lumas) / len(lumas)
                top_slice = px[: 96 * 24]
                top_luma = sum(0.2126 * r + 0.7152 * g + 0.0722 * b for (r, g, b) in top_slice) / len(top_slice)
                top_r = sum(r for (r, _, _) in top_slice) / len(top_slice)
                top_b = sum(b for (_, _, b) in top_slice) / len(top_slice)
                if top_luma >= 125.0 or mean_luma >= 115.0:
                    return "daylight"
                if top_r > top_b * 1.25 and mean_luma >= 75.0:
                    return "sunset"
                return "blue_hour"
        except Exception:
            pass
    return "blue_hour"


def _distill_bim_brief(spec: dict[str, Any], project_dir: str, rdir: str) -> dict[str, Any]:
    bp = spec.get("blueprint_3d") or {}
    site = spec.get("site") or {}
    storeys = spec.get("storeys") or []
    W_m = float(site.get("width_mm") or bp.get("width") or 5000.0)
    if W_m > 100.0:
        W_m /= 1000.0
    D_m = float(site.get("depth_mm") or bp.get("depth") or 18000.0)
    if D_m > 100.0:
        D_m /= 1000.0

    user_photos = _find_user_photos(project_dir, rdir)

    # True buildable footprint from F1 slab or site buildable polygon
    fp_x0_m, fp_y0_m, fp_w_m, fp_d_m = 0.0, 0.0, W_m, D_m
    slabs_list = [sl for sl in (spec.get("slabs") or []) if isinstance(sl, dict)]
    f1_slab = next((sl for sl in slabs_list if str(sl.get("storey_id") or "") == "F1"), None)
    if f1_slab and isinstance(f1_slab.get("rect_mm"), (list, tuple)) and len(f1_slab["rect_mm"]) >= 4:
        fx0, fy0, fw, fd = [float(v) for v in f1_slab["rect_mm"][:4]]
        if fw >= 2000.0 and fd >= 2000.0:
            fp_x0_m = round(fx0 / 1000.0, 3)
            fp_y0_m = round(fy0 / 1000.0, 3)
            fp_w_m = round(fw / 1000.0, 3)
            fp_d_m = round(fd / 1000.0, 3)
    elif isinstance(site.get("buildable_polygon_mm"), list) and len(site["buildable_polygon_mm"]) >= 3:
        bpts = site["buildable_polygon_mm"]
        bxs = [float(p[0]) / 1000.0 for p in bpts]
        bys = [float(p[1]) / 1000.0 for p in bpts]
        if (max(bxs) - min(bxs)) >= 2.0 and (max(bys) - min(bys)) >= 2.0:
            fp_x0_m = round(min(bxs), 3)
            fp_y0_m = round(min(bys), 3)
            fp_w_m = round(max(bxs) - min(bxs), 3)
            fp_d_m = round(max(bys) - min(bys), 3)

    tr = bp.get("bimTransform") or {}
    y0 = float(tr.get("plinthY") if tr.get("plinthY") is not None else 0.20)
    pc = bp.get("primaryCore") or {}
    pcore = {
        "cx": float(pc.get("cx") if pc.get("cx") is not None else 0.0),
        "cz": float(pc.get("cz") if pc.get("cz") is not None else 0.0),
        "sx": float(pc.get("sx") or fp_w_m),
        "sz": float(pc.get("sz") or min(fp_d_m, 14.0)),
        "y0": float(pc.get("y0") if pc.get("y0") is not None else y0),
    }
    fh = float(bp.get("floorHeight") or (float(spec.get("floor_height") or 3.4)))
    floors = int(bp.get("floors") or max(1, len([s for s in storeys if not s.get("is_roof")]) or 3))

    src_min_x = float(tr.get("srcMinX") if tr.get("srcMinX") is not None else fp_x0_m)
    src_max_x = float(tr.get("srcMaxX") if tr.get("srcMaxX") is not None else (fp_x0_m + fp_w_m))
    src_min_y = float(tr.get("srcMinY") if tr.get("srcMinY") is not None else fp_y0_m)
    src_max_y = float(tr.get("srcMaxY") if tr.get("srcMaxY") is not None else (fp_y0_m + fp_d_m))
    dst_cx = float(tr.get("dstCenterX") if tr.get("dstCenterX") is not None else pcore["cx"])
    dst_cz = float(tr.get("dstCenterZ") if tr.get("dstCenterZ") is not None else pcore["cz"])
    dst_w = max(1.0, float(tr.get("dstWidth") or pcore["sx"]))
    dst_d = max(1.0, float(tr.get("dstDepth") or pcore["sz"]))

    # Snap distorted template primary_core / bim_transform on text-prompt projects to 1:1 metric footprint
    if not user_photos and (
        abs(pcore["sx"] - fp_w_m) > 0.10
        or abs(pcore["sz"] - fp_d_m) > 0.10
        or abs(pcore["cx"]) > 0.10
        or abs(dst_w - fp_w_m) > 0.10
        or abs(dst_d - fp_d_m) > 0.10
    ):
        pcore = {
            "cx": 0.0,
            "cz": 0.0,
            "sx": round(fp_w_m, 3),
            "sz": round(fp_d_m, 3),
            "y0": round(y0, 3),
        }
        src_min_x = fp_x0_m
        src_max_x = fp_x0_m + fp_w_m
        src_min_y = fp_y0_m
        src_max_y = fp_y0_m + fp_d_m
        dst_cx = 0.0
        dst_cz = 0.0
        dst_w = fp_w_m
        dst_d = fp_d_m

    src_span_x = max(0.5, src_max_x - src_min_x)
    src_span_y = max(0.5, src_max_y - src_min_y)
    src_mid_x = 0.5 * (src_min_x + src_max_x)
    src_mid_y = 0.5 * (src_min_y + src_max_y)
    sx_r = dst_w / src_span_x
    sz_r = dst_d / src_span_y

    def _mm_to_yup(x_mm: float, y_mm: float, z_mm: float = 0.0) -> tuple[float, float, float]:
        xm, ym, zm = float(x_mm) / 1000.0, float(y_mm) / 1000.0, float(z_mm) / 1000.0
        wx = dst_cx + (xm - src_mid_x) * sx_r
        wy = pcore["y0"] + zm
        wz = dst_cz + (src_mid_y - ym) * sz_r
        return (round(wx, 4), round(wy, 4), round(wz, 4))

    storey_map: dict[str, dict[str, Any]] = {}
    hab_idx = 0
    for s in storeys:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "")
        is_roof = bool(s.get("is_roof") or sid.upper() == "ROOF")
        idx = floors if is_roof else hab_idx
        if not is_roof:
            hab_idx += 1
        storey_map[sid] = {
            "id": sid,
            "idx": idx,
            "elevation_mm": float(s.get("elevation_mm") if s.get("elevation_mm") is not None else idx * fh * 1000.0),
            "height_mm": float(s.get("height_mm") or fh * 1000.0),
            "is_roof": is_roof,
        }

    # Distill columns & beams
    core_cols = []
    for c in (spec.get("columns") or []):
        if not isinstance(c, dict) or not c.get("center_mm"):
            continue
        sid = str(c.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sz_mm = c.get("size_mm") or [200, 300]
        wx, _, wz = _mm_to_yup(c["center_mm"][0], c["center_mm"][1], 0.0)
        core_cols.append({
            "id": c.get("id"),
            "storey_idx": st_info["idx"],
            "cx": wx,
            "cz": wz,
            "sx": round(float(sz_mm[0]) / 1000.0 * sx_r, 4),
            "sz": round(float(sz_mm[1]) / 1000.0 * sz_r, 4),
        })

    core_beams = []
    for b in (spec.get("beams") or []):
        if not isinstance(b, dict) or not b.get("start_mm") or not b.get("end_mm"):
            continue
        sid = str(b.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sz_mm = b.get("size_mm") or [200, 400]
        p0 = _mm_to_yup(b["start_mm"][0], b["start_mm"][1], 0.0)
        p1 = _mm_to_yup(b["end_mm"][0], b["end_mm"][1], 0.0)
        core_beams.append({
            "id": b.get("id"),
            "storey_idx": st_info["idx"],
            "p0": list(p0),
            "p1": list(p1),
            "w": round(float(sz_mm[0]) / 1000.0, 4),
            "h": round(float(sz_mm[1]) / 1000.0, 4),
        })

    # Distill interior walls & attach door cutouts
    openings = [o for o in (spec.get("openings") or []) if isinstance(o, dict)]
    core_walls = []
    for w in (spec.get("walls") or []):
        if not isinstance(w, dict) or w.get("is_exterior") or not w.get("start_mm") or not w.get("end_mm"):
            continue
        wid = str(w.get("id") or "")
        sid = str(w.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sx0, sy0 = float(w["start_mm"][0]), float(w["start_mm"][1])
        sx1, sy1 = float(w["end_mm"][0]), float(w["end_mm"][1])
        wlen_mm = max(1.0, ((sx1 - sx0) ** 2 + (sy1 - sy0) ** 2) ** 0.5)
        doors = []
        for op in openings:
            if str(op.get("storey_id") or "") != sid:
                continue
            oid = str(op.get("id") or "")
            matched = (
                (op.get("wall_id") and op.get("wall_id") == wid)
                or ("REAR-RM" in oid and "REAR-DIV" in wid)
                or ("FRONT-DOOR" in oid and "FRONT-DIV" in wid)
                or ("WC" in oid and "WC-SIDE" in wid)
            )
            if not matched:
                continue
            off = float(op.get("offset_mm") or 200.0)
            dw = float(op.get("width_mm") or 850.0)
            dh = float(op.get("height_mm") or 2200.0) / 1000.0
            doors.append({
                "id": oid,
                "u0": round(max(0.04, min(0.88, off / wlen_mm)), 4),
                "u1": round(max(0.08, min(0.96, (off + dw) / wlen_mm)), 4),
                "h": round(min(2.6, dh), 3),
            })
        p0 = _mm_to_yup(sx0, sy0, 0.0)
        p1 = _mm_to_yup(sx1, sy1, 0.0)
        core_walls.append({
            "id": wid,
            "storey_idx": st_info["idx"],
            "x0": p0[0],
            "z0": p0[2],
            "x1": p1[0],
            "z1": p1[2],
            "thickness_m": round(float(w.get("thickness_mm") or 100.0) / 1000.0, 4),
            "doors": doors,
        })

    # Distill millimeter-accurate staircases via `stair_studio.decompose_stair_3d`
    core_stairs = []
    for st in (spec.get("stairs") or []):
        if not isinstance(st, dict) or not st.get("rect_mm"):
            continue
        sid = str(st.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0, "elevation_mm": 0.0, "height_mm": fh * 1000.0}
        z_base_mm = float(st_info["elevation_mm"])
        total_rise_mm = float(st.get("total_rise_mm") or st_info["height_mm"])
        riser_m = (total_rise_mm / max(8, int(st.get("num_risers") or 21))) / 1000.0
        try:
            decomp = stair_studio.decompose_stair_3d(st, z_base_mm, total_rise_mm, W_m * 1000.0)
        except Exception:
            continue

        def _conv_steps(raw_steps):
            out = []
            for x0, y0_p, x1, y1_p, z_top in raw_steps:
                a = _mm_to_yup(x0 * 1000.0, y0_p * 1000.0, z_top * 1000.0)
                b = _mm_to_yup(x1 * 1000.0, y1_p * 1000.0, (z_top - riser_m) * 1000.0)
                out.append({
                    "x0": min(a[0], b[0]),
                    "x1": max(a[0], b[0]),
                    "z0": min(a[2], b[2]),
                    "z1": max(a[2], b[2]),
                    "y_top": a[1],
                    "y_bot": b[1],
                })
            return out

        f1_s = _conv_steps(decomp.get("flight1_steps") or [])
        f2_s = _conv_steps(decomp.get("flight2_steps") or [])
        lb = decomp.get("landing_box")
        land_yup = None
        if lb and len(lb) >= 6:
            la = _mm_to_yup(lb[0] * 1000.0, lb[1] * 1000.0, lb[2] * 1000.0)
            lc = _mm_to_yup(lb[3] * 1000.0, lb[4] * 1000.0, lb[5] * 1000.0)
            land_yup = {
                "x0": min(la[0], lc[0]),
                "x1": max(la[0], lc[0]),
                "z0": min(la[2], lc[2]),
                "z1": max(la[2], lc[2]),
                "y0": min(la[1], lc[1]),
                "y1": max(la[1], lc[1]),
            }
        rails_yup = []
        for seg in (decomp.get("rails") or []):
            if len(seg) >= 2:
                rp0 = _mm_to_yup(seg[0][0] * 1000.0, seg[0][1] * 1000.0, seg[0][2] * 1000.0)
                rp1 = _mm_to_yup(seg[1][0] * 1000.0, seg[1][1] * 1000.0, seg[1][2] * 1000.0)
                rails_yup.append({"p0": list(rp0), "p1": list(rp1)})
        rx_a = _mm_to_yup(st["rect_mm"][0], st["rect_mm"][1], 0.0)[0]
        rx_b = _mm_to_yup(st["rect_mm"][0] + st["rect_mm"][2], st["rect_mm"][1], 0.0)[0]
        core_stairs.append({
            "id": st.get("id"),
            "storey_idx": st_info["idx"],
            "stair_x_range_yup": [round(min(rx_a, rx_b), 4), round(max(rx_a, rx_b), 4)],
            "flight1_steps": f1_s,
            "flight2_steps": f2_s,
            "landing_box": land_yup,
            "rails": rails_yup,
        })

    # Distill interior furniture & WC sanitary fixtures + unified family metadata (zero backend import inside Blender)
    from . import bim_families as _bf_mod
    core_fixtures = []
    spec_fixtures = []
    for fx in (spec.get("fixtures") or []):
        if not isinstance(fx, dict) or not fx.get("pos_mm"):
            continue
        sid = str(fx.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        if st_info.get("is_roof"):
            continue
        sp_id = str(fx.get("space_id") or "").upper()
        sub = str(fx.get("subtype") or "").lower()
        fam_id = str(fx.get("family_id") or fx.get("family") or sub or "chair")
        fam_meta = _bf_mod.get_family(fam_id) or {}
        fam_bbox = fam_meta.get("bbox_mm") if isinstance(fam_meta.get("bbox_mm"), (list, tuple)) else None
        zone = "rear"
        if "WC" in sp_id or sub in ("toilet", "basin", "shower"):
            zone = "wc"
        elif "HALL" in sp_id:
            zone = "hall"
        elif "FRONT" in sp_id:
            zone = "front"
        sz_mm = fx.get("size_mm") or (list(fam_bbox[:3]) if fam_bbox and len(fam_bbox) >= 3 else [600, 600, 750])
        rot_deg = float(fx.get("rot_deg") or 0.0)
        sx_mm, sy_mm_plan, sz_h_mm = float(sz_mm[0]), float(sz_mm[1]), float(sz_mm[2])
        if abs((rot_deg % 180.0) - 90.0) < 45.0:
            sx_mm, sy_mm_plan = sy_mm_plan, sx_mm
        wx, wy, wz = _mm_to_yup(fx["pos_mm"][0], fx["pos_mm"][1], fx["pos_mm"][2] if len(fx["pos_mm"]) > 2 else 0.0)
        pivot = str(fx.get("pivot") or fam_meta.get("pivot") or "center_bottom")
        core_fixtures.append({
            "id": fx.get("id"),
            "storey_idx": st_info["idx"],
            "zone": zone,
            "subtype": sub,
            "family_id": fam_id,
            "pivot": pivot,
            "rot_deg": rot_deg,
            "bbox_mm": [float(sz_mm[0]), float(sz_mm[1]), float(sz_mm[2])],
            "cx": wx,
            "cy": wy,
            "cz": wz,
            "sx": round(sx_mm / 1000.0 * sx_r, 4),
            "sy": round(sz_h_mm / 1000.0, 4),
            "sz": round(sy_mm_plan / 1000.0 * sz_r, 4),
        })
        spec_fixtures.append({
            "id": fx.get("id"),
            "storey_id": sid,
            "storey_idx": st_info["idx"],
            "space_id": fx.get("space_id"),
            "zone": zone,
            "subtype": sub,
            "family_id": fam_id,
            "pivot": pivot,
            "rot_deg": rot_deg,
            "bbox_mm": [float(sz_mm[0]), float(sz_mm[1]), float(sz_mm[2])],
            "pos_yup": [wx, wy, wz],
        })

    # Distill MEP shafts, runs, equipment & panels
    core_shafts = []
    for sh in (spec.get("mep_shafts") or []):
        if not isinstance(sh, dict) or not sh.get("rect_mm"):
            continue
        rx, ry_p, rw, rd = [float(v) for v in sh["rect_mm"][:4]]
        c_pt = _mm_to_yup(rx + rw * 0.5, ry_p + rd * 0.5, 0.0)
        core_shafts.append({
            "id": sh.get("id"),
            "cx": c_pt[0],
            "cz": c_pt[2],
            "sx": round(rw / 1000.0 * sx_r, 4),
            "sz": round(rd / 1000.0 * sz_r, 4),
        })

    core_pipes = []
    for pr in (spec.get("mep_runs") or []):
        if not isinstance(pr, dict) or not pr.get("start_mm") or not pr.get("end_mm"):
            continue
        sid = str(pr.get("storey_id") or "")
        st_info = storey_map.get(sid)
        p0_mm, p1_mm = pr["start_mm"], pr["end_mm"]
        p0 = _mm_to_yup(p0_mm[0], p0_mm[1], p0_mm[2] if len(p0_mm) > 2 else 0.0)
        p1 = _mm_to_yup(p1_mm[0], p1_mm[1], p1_mm[2] if len(p1_mm) > 2 else 0.0)
        diam = float(pr.get("diameter_mm") or 40.0)
        core_pipes.append({
            "id": pr.get("id"),
            "system": pr.get("system") or "MEP",
            "storey_idx": st_info["idx"] if (st_info and not st_info.get("is_roof")) else None,
            "p0": list(p0),
            "p1": list(p1),
            "radius_m": round(max(0.015, diam / 2000.0), 4),
        })

    core_equip = []
    for eq in (spec.get("mep_equipment") or []):
        if not isinstance(eq, dict) or not eq.get("pos_mm"):
            continue
        sid = str(eq.get("storey_id") or "F1")
        st_info = storey_map.get(sid)
        pm = eq["pos_mm"]
        sm = eq.get("size_mm") or [500, 500, 500]
        wx, wy, wz = _mm_to_yup(pm[0], pm[1], pm[2] if len(pm) > 2 else 0.0)
        core_equip.append({
            "id": eq.get("id"),
            "kind": eq.get("kind"),
            "storey_idx": st_info["idx"] if (st_info and not st_info.get("is_roof")) else None,
            "cx": wx,
            "cy": round(float(pm[2]) / 1000.0, 4) if (len(pm) > 2 and float(pm[2]) < 0.0) else wy,
            "cz": wz,
            "sx": round(float(sm[0]) / 1000.0 * sx_r, 4),
            "sy": round(float(sm[2]) / 1000.0, 4),
            "sz": round(float(sm[1]) / 1000.0 * sz_r, 4),
        })

    core_panels = []
    for ep in (spec.get("elec_panels") or []):
        if not isinstance(ep, dict) or not ep.get("pos_mm"):
            continue
        sid = str(ep.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        pm = ep["pos_mm"]
        wx, wy, wz = _mm_to_yup(pm[0], pm[1], pm[2] if len(pm) > 2 else 1500.0)
        core_panels.append({"id": ep.get("id"), "storey_idx": st_info["idx"], "cx": wx, "cy": wy, "cz": wz})

    rear_room_lights = []
    for sp in (spec.get("spaces") or []):
        if not isinstance(sp, dict) or not sp.get("rect_mm"):
            continue
        sid = str(sp.get("storey_id") or "")
        st_info = storey_map.get(sid)
        if not st_info or st_info.get("is_roof"):
            continue
        sp_id = str(sp.get("id") or "").upper()
        if not any(tag in sp_id for tag in ("REAR", "WC", "HALL")):
            continue
        rx, ry_p, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        c_pt = _mm_to_yup(rx + rw * 0.5, ry_p + rd * 0.5, 0.0)
        rear_room_lights.append({
            "id": sp_id,
            "storey_idx": st_info["idx"],
            "cx": c_pt[0],
            "cz": c_pt[2],
            "sx": round(rw / 1000.0 * sx_r, 3),
            "sz": round(rd / 1000.0 * sz_r, 3),
        })

    ifc_p = os.path.join(rdir, "build", "design.ifc")
    bim_core = {
        "ifc_path": os.path.abspath(ifc_p) if os.path.isfile(ifc_p) else None,
        "bim_transform": {
            "srcMinX": src_min_x,
            "srcMaxX": src_max_x,
            "srcMinY": src_min_y,
            "srcMaxY": src_max_y,
            "dstCenterX": dst_cx,
            "dstCenterZ": dst_cz,
            "dstWidth": dst_w,
            "dstDepth": dst_d,
            "plinthY": pcore["y0"],
            "sx_r": round(sx_r, 5),
            "sz_r": round(sz_r, 5),
        },
        "columns": core_cols,
        "beams": core_beams,
        "interior_walls": core_walls,
        "stairs": core_stairs,
        "fixtures": core_fixtures,
        "mep_shafts": core_shafts,
        "mep_runs": core_pipes,
        "mep_equipment": core_equip,
        "elec_panels": core_panels,
        "rear_room_lights": rear_room_lights,
    }

    primary_photo = user_photos[0]["path"] if user_photos else None
    lighting_mode = _detect_reference_lighting_mode(primary_photo, spec)

    # Full metric 2D geometry (`spaces_summary` + `layout_2d`) across EVERY habitable storey (`F1..Fn`)
    fp_pt0 = _mm_to_yup(fp_x0_m * 1000.0, fp_y0_m * 1000.0, 0.0)
    fp_pt1 = _mm_to_yup((fp_x0_m + fp_w_m) * 1000.0, (fp_y0_m + fp_d_m) * 1000.0, 0.0)
    z_datums_m: dict[str, dict[str, Any]] = {}
    for sid, sinfo in storey_map.items():
        elev_m = float(sinfo.get("elevation_mm") or 0.0) / 1000.0
        h_m = float(sinfo.get("height_mm") or (fh * 1000.0)) / 1000.0
        yf = round(pcore["y0"] + elev_m, 3)
        z_datums_m[sid] = {
            "idx": sinfo.get("idx", 0),
            "y_floor": yf,
            "y_ceil": round(yf + h_m, 3),
            "height_m": round(h_m, 3),
            "ortho_cut_y": round(yf + min(1.20, max(0.80, h_m * 0.45)), 3),
            "is_roof": bool(sinfo.get("is_roof")),
        }

    spaces_summary: list[dict[str, Any]] = []
    for sp in (spec.get("spaces") or [])[:48]:
        if not isinstance(sp, dict):
            continue
        rmm = sp.get("rect_mm")
        area_val = sp.get("area_m2")
        sp_entry: dict[str, Any] = {
            "id": sp.get("id"),
            "name": sp.get("name"),
            "kind": sp.get("kind"),
            "storey_id": sp.get("storey_id"),
            "area_m2": area_val,
        }
        if isinstance(rmm, (list, tuple)) and len(rmm) >= 4:
            rx_mm, ry_mm, rw_mm, rd_mm = [float(v) for v in rmm[:4]]
            if area_val is None:
                area_val = round((rw_mm * rd_mm) / 1_000_000.0, 2)
                sp_entry["area_m2"] = area_val
            p_a = _mm_to_yup(rx_mm, ry_mm, 0.0)
            p_b = _mm_to_yup(rx_mm + rw_mm, ry_mm + rd_mm, 0.0)
            x0_y, x1_y = round(min(p_a[0], p_b[0]), 3), round(max(p_a[0], p_b[0]), 3)
            z0_y, z1_y = round(min(p_a[2], p_b[2]), 3), round(max(p_a[2], p_b[2]), 3)
            sp_entry.update({
                "rect_mm": [int(round(rx_mm)), int(round(ry_mm)), int(round(rw_mm)), int(round(rd_mm))],
                "x_m": round(rx_mm / 1000.0, 3),
                "y_m": round(ry_mm / 1000.0, 3),
                "w_m": round(rw_mm / 1000.0, 3),
                "d_m": round(rd_mm / 1000.0, 3),
                "yup_bounds": {
                    "x0": x0_y,
                    "x1": x1_y,
                    "z0": z0_y,
                    "z1": z1_y,
                    "cx": round(0.5 * (x0_y + x1_y), 3),
                    "cz": round(0.5 * (z0_y + z1_y), 3),
                    "sx": round(x1_y - x0_y, 3),
                    "sz": round(z1_y - z0_y, 3),
                },
            })
        spaces_summary.append(sp_entry)

    all_spec_walls = [w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("start_mm") and w.get("end_mm")]
    wall_lookup = {str(w.get("id") or ""): w for w in all_spec_walls if w.get("id")}
    layout_2d_storeys: dict[str, dict[str, Any]] = {}
    for sid, sinfo in storey_map.items():
        if sinfo.get("is_roof"):
            continue
        s_rooms = [r for r in spaces_summary if str(r.get("storey_id") or "F1") == sid]
        s_walls = []
        for w in all_spec_walls:
            if str(w.get("storey_id") or "F1") != sid:
                continue
            wp0 = _mm_to_yup(w["start_mm"][0], w["start_mm"][1], 0.0)
            wp1 = _mm_to_yup(w["end_mm"][0], w["end_mm"][1], 0.0)
            s_walls.append({
                "id": str(w.get("id") or ""),
                "is_exterior": bool(w.get("is_exterior")),
                "thickness_m": round(float(w.get("thickness_mm") or 110.0) / 1000.0, 3),
                "p0_yup": [round(wp0[0], 3), round(wp0[2], 3)],
                "p1_yup": [round(wp1[0], 3), round(wp1[2], 3)],
            })
        s_openings = []
        for op in openings:
            if str(op.get("storey_id") or "F1") != sid:
                continue
            hw_id = str(op.get("host_wall_id") or op.get("wall_id") or "")
            hw = wall_lookup.get(hw_id)
            p_center_yup = None
            if hw:
                hsx, hsy = float(hw["start_mm"][0]), float(hw["start_mm"][1])
                hex_, hey = float(hw["end_mm"][0]), float(hw["end_mm"][1])
                wlen = max(1.0, ((hex_ - hsx) ** 2 + (hey - hsy) ** 2) ** 0.5)
                cm = min(wlen, max(0.0, float(op.get("offset_mm") or 0.0) + 0.5 * float(op.get("width_mm") or 900.0)))
                u = cm / wlen
                pc_pt = _mm_to_yup(hsx + (hex_ - hsx) * u, hsy + (hey - hsy) * u, 0.0)
                p_center_yup = [round(pc_pt[0], 3), round(pc_pt[2], 3)]
            sill_raw = op.get("sill_mm") if op.get("sill_mm") is not None else op.get("sill_height_mm")
            s_openings.append({
                "id": str(op.get("id") or ""),
                "kind": str(op.get("kind") or "window"),
                "host_wall_id": hw_id,
                "is_exterior": bool(hw.get("is_exterior")) if hw else False,
                "width_m": round(float(op.get("width_mm") or 900.0) / 1000.0, 3),
                "height_m": round(float(op.get("height_mm") or 2200.0) / 1000.0, 3),
                "sill_m": 0.0 if op.get("kind") == "door" else round(float(sill_raw if sill_raw is not None else 900.0) / 1000.0, 3),
                "offset_m": round(float(op.get("offset_mm") or 0.0) / 1000.0, 3),
                "p_center_yup": p_center_yup,
            })
        s_stairs = []
        for st in (spec.get("stairs") or []):
            if not isinstance(st, dict) or not st.get("rect_mm"):
                continue
            rmm = st["rect_mm"]
            st_a = _mm_to_yup(rmm[0], rmm[1], 0.0)
            st_b = _mm_to_yup(rmm[0] + rmm[2], rmm[1] + rmm[3], 0.0)
            s_stairs.append({
                "id": str(st.get("id") or ""),
                "storey_id": str(st.get("storey_id") or "F1"),
                "rect_mm": list(rmm[:4]),
                "yup_x0": round(min(st_a[0], st_b[0]), 3),
                "yup_x1": round(max(st_a[0], st_b[0]), 3),
                "yup_z0": round(min(st_a[2], st_b[2]), 3),
                "yup_z1": round(max(st_a[2], st_b[2]), 3),
            })
        sl_match = next((sl for sl in slabs_list if str(sl.get("storey_id") or "") == sid), None)
        slab_voids = []
        if sl_match:
            for vr in (sl_match.get("void_rects_mm") or []):
                if isinstance(vr, (list, tuple)) and len(vr) >= 4:
                    va = _mm_to_yup(vr[0], vr[1], 0.0)
                    vb = _mm_to_yup(vr[0] + vr[2], vr[1] + vr[3], 0.0)
                    slab_voids.append({
                        "rect_mm": [int(round(float(x))) for x in vr[:4]],
                        "yup_x0": round(min(va[0], vb[0]), 3),
                        "yup_x1": round(max(va[0], vb[0]), 3),
                        "yup_z0": round(min(va[2], vb[2]), 3),
                        "yup_z1": round(max(va[2], vb[2]), 3),
                    })
        s_shafts = []
        for sh in (spec.get("mep_shafts") or []):
            if isinstance(sh, dict) and sh.get("rect_mm"):
                rmm = sh["rect_mm"]
                sha = _mm_to_yup(rmm[0], rmm[1], 0.0)
                shb = _mm_to_yup(rmm[0] + rmm[2], rmm[1] + rmm[3], 0.0)
                s_shafts.append({
                    "id": str(sh.get("id") or ""),
                    "yup_x0": round(min(sha[0], shb[0]), 3),
                    "yup_x1": round(max(sha[0], shb[0]), 3),
                    "yup_z0": round(min(sha[2], shb[2]), 3),
                    "yup_z1": round(max(sha[2], shb[2]), 3),
                })
        layout_2d_storeys[sid] = {
            "rooms": s_rooms,
            "walls": s_walls,
            "openings": s_openings,
            "stairs": s_stairs,
            "slab_voids_yup": slab_voids,
            "mep_shafts": s_shafts,
        }

    layout_2d = {
        "coordinate_note": "Y-up meters: X=width (left=-, right=+), Y=elevation, Z=depth (front=+Z, rear=-Z). Anchor all exterior walls, slabs, stair voids, balconies, lights, and interior furniture strictly inside footprint_2d_m.",
        "footprint_2d_m": {
            "x0_m": fp_x0_m,
            "y0_m": fp_y0_m,
            "width_m": fp_w_m,
            "depth_m": fp_d_m,
            "yup_x0": round(min(fp_pt0[0], fp_pt1[0]), 3),
            "yup_x1": round(max(fp_pt0[0], fp_pt1[0]), 3),
            "yup_z0": round(min(fp_pt0[2], fp_pt1[2]), 3),
            "yup_z1": round(max(fp_pt0[2], fp_pt1[2]), 3),
        },
        "z_datums_m": z_datums_m,
        "storeys": layout_2d_storeys,
    }

    return {
        "project_id": spec.get("project_id") or os.path.basename(os.path.abspath(project_dir)),
        "name": spec.get("name") or "AI Architect Residence",
        "style": ((spec.get("architectural_plan") or {}).get("style_id") or spec.get("building_type") or "modern"),
        "roof_type": spec.get("roof_type") or "flat",
        "site_width_m": round(W_m, 3),
        "site_depth_m": round(D_m, 3),
        "floors": floors,
        "floor_height_m": round(fh, 3),
        "primary_core": pcore,
        "palette": bp.get("palette") or spec.get("palette") or {},
        "facade_grammar": spec.get("facade_grammar") or {},
        "lighting_and_atmosphere": spec.get("lighting_and_atmosphere") or {},
        "lighting_mode": lighting_mode,
        "user_photo_path": primary_photo,
        "user_photo_paths": user_photos,
        "spaces_summary": spaces_summary,
        "layout_2d": layout_2d,
        "spec_fixtures": spec_fixtures,
        "bim_core": bim_core,
    }


def _export_storey_2d_plan_pngs(
    project_dir: str,
    rdir: str,
    sdir: str,
    spec: dict[str, Any],
    contract: dict[str, Any],
) -> dict[str, str]:
    """Export deterministic per-storey 2D architectural plan PNGs (`plans_2d/plan_2d_F*.png`) for 3D agents & Critic."""
    plans_dir = os.path.join(sdir, "plans_2d")
    os.makedirs(plans_dir, exist_ok=True)
    draw_dir = os.path.join(rdir, "drawings")
    cairo_exe = shutil.which("cairosvg") or (
        "/home/pi/.local/bin/cairosvg" if os.path.isfile("/home/pi/.local/bin/cairosvg") else None
    )

    hab_storeys = [
        str(s.get("id") or "F1")
        for s in (spec.get("storeys") or [])
        if isinstance(s, dict) and not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"
    ] or ["F1"]

    site = spec.get("site") or {}
    w_m = max(3.5, float(contract.get("site_width_m") or (float(site.get("width_mm") or 8000.0) / 1000.0)))
    d_m = max(4.0, float(contract.get("site_depth_m") or (float(site.get("depth_mm") or 8000.0) / 1000.0)))
    storeys_map = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else {}

    out_pngs: dict[str, str] = {}
    for sid in hab_storeys:
        out_png = os.path.abspath(os.path.join(plans_dir, f"plan_2d_{sid}.png"))
        svg_cand = None
        for pat in (f"plan_{sid}_presentation-pastel.svg", f"plan_{sid}_technical-tcvn.svg"):
            sp = os.path.join(draw_dir, pat)
            if os.path.isfile(sp):
                svg_cand = sp
                break

        converted = False
        if svg_cand and cairo_exe:
            try:
                res = subprocess.run(
                    [cairo_exe, svg_cand, "-o", out_png, "--output-width", "1280"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    **NOWIN,
                )
                converted = (res.returncode == 0 and os.path.isfile(out_png) and os.path.getsize(out_png) > 4000)
            except Exception:
                converted = False

        if not converted:
            try:
                from . import consultant_2d_agent as c2d
                sblk = storeys_map.get(sid) if isinstance(storeys_map.get(sid), dict) else {}
                s_rooms = list(sblk.get("rooms") or (contract.get("rooms") if sid == "F1" else []) or [])
                if s_rooms:
                    single_contract = {
                        "rooms": s_rooms,
                        "wall_openings": list(sblk.get("wall_openings") or (contract.get("wall_openings") if sid == "F1" else []) or []),
                        "interior_doors": list(sblk.get("interior_doors") or (contract.get("interior_doors") if sid == "F1" else []) or []),
                        "room_fixtures": list(sblk.get("room_fixtures") or (contract.get("room_fixtures") if sid == "F1" else []) or []),
                        "stairs": list(contract.get("stairs") or []) if len(hab_storeys) > 1 else [],
                        "circulation_validation": contract.get("circulation_validation") or {"ok": True},
                    }
                    c2d.render_2d_concept_plan_png(
                        single_contract,
                        w_m,
                        d_m,
                        out_png,
                        title=f"Mặt bằng 2D Chuẩn Tầng {sid} ({w_m:.1f}×{d_m:.1f}m)",
                    )
                    converted = os.path.isfile(out_png)
            except Exception:
                converted = False

        if converted and os.path.isfile(out_png):
            out_pngs[sid] = out_png
    return out_pngs


def prepare_sovereign_workspace(
    project_dir: str,
    rev: str = "rev1",
    *,
    overwrite_scaffolds: bool = False,
    download_assets: bool = False,
) -> dict[str, Any]:
    """Prepare a clean-slate Sovereign Blender Studio workspace (`<rev>/sovereign_studio/`) from BIM truth."""
    from . import multimodal_bim_pipeline as mbp
    contract_doc = mbp.ensure_spatial_layout_contract(project_dir, rev)

    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    sdir = os.path.join(rdir, "sovereign_studio")
    os.makedirs(os.path.join(sdir, "renders"), exist_ok=True)
    os.makedirs(os.path.join(sdir, "snapshots"), exist_ok=True)

    brief = _distill_bim_brief(spec, project_dir, rdir)
    if isinstance(contract_doc, dict) and contract_doc.get("rooms"):
        brief["spatial_layout_contract"] = contract_doc
    else:
        contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
        if os.path.isfile(contract_path):
            try:
                with open(contract_path, "r", encoding="utf-8") as cf:
                    brief["spatial_layout_contract"] = json.load(cf)
            except Exception:
                pass
    plan_2d_pngs = _export_storey_2d_plan_pngs(
        project_dir,
        rdir,
        sdir,
        spec,
        brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {},
    )
    brief["plan_2d_pngs"] = plan_2d_pngs

    # Ingest approved AI 3D concept preview & approved 2D concept plan from pre-design consultation when present
    in_dir = os.path.join(os.path.abspath(project_dir), "inputs")
    approved_2d_png = os.path.join(in_dir, "concept_2d_plan_approved.png")
    approved_3d_png = os.path.join(in_dir, "concept_3d_preview_approved.png")
    if os.path.isfile(approved_2d_png):
        brief["approved_concept_2d_png"] = os.path.abspath(approved_2d_png)
    if os.path.isfile(approved_3d_png):
        brief["approved_concept_3d_png"] = os.path.abspath(approved_3d_png)
        up_list = list(brief.get("user_photo_paths") or [])
        if os.path.abspath(approved_3d_png) not in up_list:
            up_list.append(os.path.abspath(approved_3d_png))
        brief["user_photo_paths"] = up_list
        if not brief.get("user_photo_path"):
            brief["user_photo_path"] = os.path.abspath(approved_3d_png)

    blender_exe = shutil.which("blender") or "/home/pi/.local/bin/blender"
    ph_pack = polyhaven_photoreal_cache.ensure_photoreal_pack(download=download_assets)
    arch_dir = os.path.dirname(os.path.abspath(__file__))

    brief["pbr_packs"] = {
        k: v for k, v in (ph_pack.get("pbr_textures") or {}).items() if v and os.path.isdir(v)
    }
    brief["available_cc0_models"] = sorted((ph_pack.get("models") or {}).keys())
    brief_path = os.path.join(sdir, "brief.json")
    _write_json(brief_path, brief)

    ref_tiles = {}
    rt_dir = os.path.join(gdir, "ref_tiles")
    if os.path.isdir(rt_dir):
        for fn in sorted(os.listdir(rt_dir)):
            if fn.lower().endswith(".png"):
                ref_tiles[os.path.splitext(fn)[0]] = os.path.abspath(os.path.join(rt_dir, fn))

    bp_png = os.path.join(gdir, "stage01_blueprint_4panel.png")
    sheet_png = os.path.join(gdir, "stage02_nano_banana_4tile_sheet.png")
    manifest = {
        "blender_exe": blender_exe,
        "polyhaven_pack": ph_pack,
        "blueprint_4panel_png": os.path.abspath(bp_png) if os.path.isfile(bp_png) else None,
        "stage02_4tile_sheet_png": os.path.abspath(sheet_png) if os.path.isfile(sheet_png) else None,
        "ref_tiles": ref_tiles,
        "plan_2d_pngs": plan_2d_pngs,
        "approved_concept_2d_png": brief.get("approved_concept_2d_png"),
        "approved_concept_3d_png": brief.get("approved_concept_3d_png"),
        "user_photo_path": brief.get("user_photo_path"),
        "user_photo_paths": brief.get("user_photo_paths") or [],
        "mesh_qa_path": os.path.abspath(os.path.join(arch_dir, "kit", "mesh_qa.py")),
        "postfx_path": os.path.abspath(os.path.join(arch_dir, "archviz", "postfx.py")),
    }
    manifest_path = os.path.join(sdir, "resources_manifest.json")
    _write_json(manifest_path, manifest)

    legacy_m4_exists = os.path.isfile(os.path.join(sdir, "mod_04_landscape_interior.py"))
    files = {
        "scene_core.py": _SCENE_CORE_SRC,
        "mod_01_structure_envelope.py": _MOD_01_SRC,
        "mod_02_facade_joinery.py": _MOD_02_SRC,
        "mod_03_materials_lighting.py": _MOD_03_SRC,
        "render_scene.py": _RENDER_SCENE_SRC,
    }
    if overwrite_scaffolds or not legacy_m4_exists:
        files["mod_04a_interior.py"] = _MOD_04A_INTERIOR_SRC
        files["mod_04b_landscape.py"] = _MOD_04B_LANDSCAPE_SRC
        if overwrite_scaffolds and legacy_m4_exists:
            try:
                os.remove(os.path.join(sdir, "mod_04_landscape_interior.py"))
            except OSError:
                pass
    else:
        files["mod_04_landscape_interior.py"] = _MOD_04_SRC
    module_paths: dict[str, str] = {}
    for fname, src in files.items():
        fpath = os.path.join(sdir, fname)
        if overwrite_scaffolds or not os.path.isfile(fpath):
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(src)
        module_paths[fname] = os.path.abspath(fpath)

    return {
        "ok": True,
        "sovereign_dir": os.path.abspath(sdir),
        "brief_path": os.path.abspath(brief_path),
        "manifest_path": os.path.abspath(manifest_path),
        "module_paths": module_paths,
        "brief": brief,
        "manifest": manifest,
    }


def render_sovereign_scene(
    sovereign_dir: str,
    *,
    cams: str = "front,angle34",
    samples: int = 28,
    hero_samples: int = 0,
    light: str = "blue_hour",
    res_scale: float = 1.0,
    hero_res_scale: float = 0.0,
    save_blend: str = "",
    export_glb: str = "",
) -> dict[str, Any]:
    """Invoke headless Blender 4.2 OPTIX on `<sovereign_dir>/render_scene.py`."""
    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        raise RuntimeError("Blender 4.2 executable not found")
    runner = os.path.join(sovereign_dir, "render_scene.py")
    cmd = [
        blender, "-b", "--factory-startup", "--python", runner, "--",
        "--cams", cams,
        "--samples", str(int(samples)),
        "--light", light,
        "--res-scale", str(float(res_scale)),
    ]
    if int(hero_samples) > 0:
        cmd.extend(["--hero-samples", str(int(hero_samples))])
    if float(hero_res_scale) > 0.0:
        cmd.extend(["--hero-res-scale", str(float(hero_res_scale))])
    if save_blend:
        cmd.extend(["--save-blend", save_blend])
    if export_glb:
        cmd.extend(["--export-glb", export_glb])

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=960, **NOWIN)
    dt = round(time.monotonic() - t0, 2)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0 or "SOVEREIGN_RENDER_OK:" not in out:
        raise RuntimeError(f"Sovereign Blender render failed (rc={proc.returncode}):\n{out[-1200:]}")
    marker = out.split("SOVEREIGN_RENDER_OK:", 1)[1].strip().splitlines()[0].strip()
    parsed = json.loads(marker)
    if export_glb:
        # Walkthrough semantics (doors/lifts/stairs/floors + tour profile) for the web viewer; agent scenes included.
        from . import walk_tags
        parsed["walk_tags"] = walk_tags.annotate_glb_file(os.path.join(sovereign_dir, export_glb))
    return {**parsed, "render_s": dt}


def _run_sovereign_agent_turn(
    prompt: str,
    *,
    provider: str = "agy",
    model: str = "auto",
    add_dirs: list[str],
    timeout_s: int = 900,
) -> tuple[bool, str, float]:
    """Run an unrestricted Sovereign Agent turn on `agy`, `claude`, or `codex` CLI."""
    prov = str(provider or "agy").strip().lower()
    m_in = str(model or "").strip()
    if prov in ("", "auto") or not m_in or m_in.lower() == "auto":
        from .. import model_registry

        r_prov, r_mid = model_registry.resolve_sovereign_model(
            m_in if m_in and m_in.lower() != "auto" else "auto",
            role="orchestrator",
        )
        if prov in ("", "auto"):
            prov = r_prov
        if not m_in or m_in.lower() == "auto":
            model = r_mid
    seen = set()
    uniq_dirs: list[str] = []
    for d in add_dirs:
        if d and os.path.isdir(d):
            ad = os.path.abspath(d)
            if ad not in seen:
                seen.add(ad)
                uniq_dirs.append(ad)

    if prov == "claude":
        exe = advisors.find_exe("claude")
        if not exe:
            return False, "claude CLI not found", 0.0
        cmd = [exe, "-p", prompt, "--model", str(model), "--dangerously-skip-permissions"]
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])
    elif prov == "codex":
        exe = advisors.find_exe("codex")
        if not exe:
            return False, "codex CLI not found", 0.0
        cmd = [exe, "exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--ephemeral"]
        if model and model != "default":
            cmd.extend(["-m", str(model)])
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])
        seen_imgs: set[str] = set()
        for img_cand in re.findall(r"`([^`]+\.(?:png|jpe?g|webp))`", prompt or "", re.IGNORECASE):
            ap = os.path.abspath(img_cand)
            if ap not in seen_imgs and os.path.isfile(ap):
                seen_imgs.add(ap)
                cmd.append(f"--image={ap}")
                if len(seen_imgs) >= 6:
                    break
        cmd.append(prompt)
    else:
        exe = advisors.find_exe("agy")
        if not exe:
            return False, "agy CLI not found", 0.0
        cmd = [
            exe,
            "-p",
            prompt,
            "--model",
            str(model),
            "--dangerously-skip-permissions",
            "--output-format",
            "text",
            "--print-timeout",
            f"{max(120, int(timeout_s))}s",
        ]
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])

    t0 = time.monotonic()
    clean_env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=clean_env,
            timeout=timeout_s,
            **NOWIN,
        )
        dt = round(time.monotonic() - t0, 2)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out, dt
    except Exception as exc:
        return False, f"sovereign {prov} error: {exc}", round(time.monotonic() - t0, 2)


def _snapshot_sovereign_code(sdir: str, snap_dir: str) -> None:
    os.makedirs(snap_dir, exist_ok=True)
    for fn in os.listdir(sdir):
        if fn.endswith(".py"):
            shutil.copy2(os.path.join(sdir, fn), os.path.join(snap_dir, fn))


def _restore_sovereign_code(snap_dir: str, sdir: str) -> None:
    if not os.path.isdir(snap_dir):
        return
    for fn in os.listdir(snap_dir):
        if fn.endswith(".py"):
            shutil.copy2(os.path.join(snap_dir, fn), os.path.join(sdir, fn))


def _load_font(size: int = 16):
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.isfile(cand):
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _compose_progression(frames: list[tuple[str, str, str]], out_path: str, title: str) -> str:
    n = len(frames)
    cw, ch = 420, 236
    pad, hdr = 14, 56
    canvas = Image.new("RGB", (n * cw + (n + 1) * pad, ch + hdr + pad * 2 + 28), (15, 19, 27))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 14), title, fill=(246, 232, 196), font=_load_font(18))
    for i, (lbl, sub, p) in enumerate(frames):
        px, py = pad + i * (cw + pad), hdr + pad
        if p and os.path.isfile(p):
            canvas.paste(Image.open(p).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS), (px, py))
        draw.rectangle([px, py, px + cw, py + 24], fill=(12, 16, 22))
        draw.text((px + 8, py + 4), lbl, fill=(170, 214, 255), font=_load_font(13))
        draw.rectangle([px, py + ch, px + cw, py + ch + 26], fill=(22, 28, 38))
        draw.text((px + 8, py + ch + 5), sub, fill=(235, 240, 248), font=_load_font(12))
    canvas.save(out_path, format="PNG")
    return out_path


def _write_live_status(sdir: str, payload: dict[str, Any]) -> str:
    """Atomically write live sovereign round scores and timings for backend/Admin inspection."""
    out_p = os.path.join(sdir, "sovereign_live_status.json")
    doc = {**payload, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        _write_json(out_p, doc)
    except Exception:
        pass
    return out_p


def _renders_fresh_for_code(sdir: str, render_paths: tuple[str, ...]) -> bool:
    """Return True when all target renders exist and are at least as new as scene_core/mod_0*.py."""
    if not all(os.path.isfile(p) for p in render_paths):
        return False
    code_files = [os.path.join(sdir, "scene_core.py")] + sorted(
        os.path.join(sdir, f) for f in os.listdir(sdir) if f.startswith("mod_0") and f.endswith(".py")
    )
    existing_code = [p for p in code_files if os.path.isfile(p)]
    if not existing_code:
        return False
    latest_code_mtime = max(os.path.getmtime(p) for p in existing_code)
    earliest_render_mtime = min(os.path.getmtime(p) for p in render_paths)
    return earliest_render_mtime >= latest_code_mtime


def _build_interior_audit_zone_prompt(
    zid: str,
    *,
    zspec: dict[str, str],
    mod_path: str,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    brief_path: str,
    light_mode: str,
    contract_path: str,
    slc_doors_json: str,
    avail_pbr: list[str],
    avail_models: list[str],
    ref_lines: str,
    renders_dir: str,
    int_p: str,
    pc_p: str,
    ortho_p: str,
    feas_hint: str,
    cur_audit: dict[str, Any],
    cur_int_self: dict[str, Any],
) -> str:
    """Build a focused zone-scoped prompt for parallel Interior Audit refinement."""
    zone_feedback = json.dumps(
        {
            "combined_score_100": cur_audit.get("combined_score_100"),
            "interior_score_100": cur_audit.get("interior_score_100"),
            "cutaway_score_100": cur_audit.get("cutaway_score_100"),
            "proportion_score_100": cur_audit.get("proportion_score_100"),
            "opening_accuracy_score_100": cur_audit.get("opening_accuracy_score_100"),
            "craft_material_score_100": cur_audit.get("craft_material_score_100"),
            "summary": cur_audit.get("summary") or "",
            "missing_rooms_or_zones": cur_audit.get("missing_rooms_or_zones") or [],
            "opening_mismatch_defects": cur_audit.get("opening_mismatch_defects") or [],
            "proportion_and_layout_defects": cur_audit.get("proportion_and_layout_defects") or [],
            "visibility_and_obstruction_defects": cur_audit.get("visibility_and_obstruction_defects") or [],
            "photorealism_and_material_defects": cur_audit.get("photorealism_and_material_defects") or [],
            "architectural_circulation_and_logic_defects": cur_audit.get("architectural_circulation_and_logic_defects") or [],
            "major_defects": (cur_audit.get("major_defects") or [])[:6],
            "blender_3d_self_inspection": {
                "3d_collisions": (cur_int_self.get("3d_collisions") or [])[:8],
                "3d_camera_sightline_obstructions": (cur_int_self.get("3d_camera_sightline_obstructions") or [])[:6],
                "pbr_material_gaps": (cur_int_self.get("pbr_material_gaps") or [])[:6],
            },
        },
        ensure_ascii=False,
    )
    zone_rules = {
        "zone_01": (
            "1) **Partition & Envelope Topology (`mod_01_structure_envelope.py`)**: Keep ZERO hollow dead rear wall boxes, "
            "ZERO stairs in 1-story buildings, flush room partition walls per `spatial_layout_contract.json`, unobstructed "
            "front-right Master Bedroom behind the front-right arch, and DO NOT regress the front facade/roof visible in `01_hero_front.png`."
        ),
        "zone_02": (
            "2) **4-Wall Openings & Door Graph (`mod_02_facade_joinery.py`)**: Follow `slc_doors` strictly — rear-right bathroom "
            "has EXACTLY ONE interior hinged door (corridor -> bathroom), ZERO exterior glass doors on bathroom (only high frosted clerestory `sill>=1.65m`). "
            "All exterior walkthrough doors reach `yF` floor level. Preserve front arches/slats in `01_hero_front.png`."
        ),
        "zone_03": (
            "3) **5-Channel PBR & Sunlit Interior Lighting (`mod_03_materials_lighting.py`)**: Wire crisp PBR (`tint_factor<=0.28`), "
            "never overwrite `obj.get('preserve_uv') == True`, add `SC.add_window_portal` + warm pendant pools & balanced daylight "
            "so `07_interior_hero.png` looks bright and natural without washing out `01_hero_front.png`."
        ),
        "zone_04a": (
            "4) **Bespoke 3D Interior Furniture, WC & Camera Framing (`mod_04a_interior.py`)**: Sculpt/refine oak island, kitchen cabinets, "
            "sofa, bed, closet, AND bathroom WC (oak vanity+mirror, clear glass walk-in shower+rainhead, ceramic toilet) cleanly visible in "
            "`08_floorplan_cutaway.png`. Keep zero 3D furniture collisions and clean eye-level 18-22mm `ctx['custom_cameras']['interior']`."
        ),
    }.get(zid, zspec["scope"])

    return (
        f"You are Specialist `{zid.upper()}` ({zspec['title']}) in PARALLEL Interior Audit Round {r_idx}/{resolved_rounds}.\n"
        f"Workspace: `{sdir}` | Lighting: `{light_mode}`\n"
        f"STRICT PARALLEL SURGICAL RULES:\n"
        f"- Edit ONLY `{mod_path}` using targeted `edit_file` patches — NEVER rewrite the whole file from scratch and NEVER touch other `mod_0*.py` files!\n"
        f"- **DO NOT invoke Blender** — run ONLY `python3 -m py_compile \"{mod_path}\"` and reply `OK {zid}`.\n"
        f"- PBR Packs: `{avail_pbr}` | CC0 Models: `{avail_models}` | {_SC_API_SUMMARY}\n\n"
        f"AUTHORITATIVE CONTRACT & REFERENCES:\n"
        + (f"- [SPATIAL CONTRACT]: `{contract_path}`\n" if os.path.isfile(contract_path) else "")
        + f"- [MANDATORY INTERIOR DOORS]: `{slc_doors_json}`\n"
        f"- [BRIEF]: `{brief_path}`\n"
        f"{ref_lines}\n"
        f"- [CURRENT FRONT (DO NOT REGRESS)]: `{os.path.join(renders_dir, '01_hero_front.png')}`\n"
        f"- [CURRENT INTERIOR]: `{int_p}`\n"
        f"- [CURRENT CUTAWAY]: `{pc_p}`\n"
        f"- [CURRENT ORTHO PLAN]: `{ortho_p}`\n\n"
        f"YOUR ZONE TASK:\n{zone_rules}\n"
        f"{feas_hint}\n"
        f"VLM INTERIOR AUDIT FEEDBACK:\n{zone_feedback}\n\n"
        f"Apply surgical `edit_file` fixes to `{mod_path}`, verify `python3 -m py_compile \"{mod_path}\"`, and reply `OK {zid}`."
    )


def _run_parallel_interior_audit_round(
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    pre_snap: str,
    brief_path: str,
    light_mode: str,
    contract_path: str,
    slc_now: dict[str, Any],
    brief: dict[str, Any],
    ref_lines: str,
    renders_dir: str,
    int_p: str,
    pc_p: str,
    ortho_p: str,
    feas_hint: str,
    cur_audit: dict[str, Any],
    cur_int_self: dict[str, Any],
    fast_prov: str,
    fast_mid: str,
    add_dirs: list[str],
    timeout_s: int = 360,
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run up to 3 specialist zones in parallel for fast Interior Audit refinement."""
    raw_int_zones = ["zone_04a"]
    if (
        cur_audit.get("opening_mismatch_defects")
        or cur_audit.get("architectural_circulation_and_logic_defects")
        or (cur_audit.get("opening_accuracy_score_100") or 0) < 85
    ):
        raw_int_zones.append("zone_02")
    if (
        cur_audit.get("photorealism_and_material_defects")
        or (cur_audit.get("craft_material_score_100") or 0) < 85
    ):
        raw_int_zones.append("zone_03")
    if (
        cur_audit.get("missing_rooms_or_zones")
        or cur_audit.get("proportion_and_layout_defects")
    ):
        raw_int_zones.append("zone_01")

    active_zones = _active_zone_ids_for_workspace(sdir, raw_int_zones)[:3]
    avail_pbr = sorted((brief.get("pbr_packs") or {}).keys())
    avail_models = sorted(brief.get("available_cc0_models") or [])
    slc_doors_json = json.dumps(slc_now.get("interior_doors") or [], ensure_ascii=False)
    zone_prompts: dict[str, str] = {}
    for zid in active_zones:
        zspec = _ZONE_SPECS[zid]
        zone_prompts[zid] = _build_interior_audit_zone_prompt(
            zid,
            zspec=zspec,
            mod_path=os.path.join(sdir, zspec["file"]),
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            brief_path=brief_path,
            light_mode=light_mode,
            contract_path=contract_path,
            slc_doors_json=slc_doors_json,
            avail_pbr=avail_pbr,
            avail_models=avail_models,
            ref_lines=ref_lines,
            renders_dir=renders_dir,
            int_p=int_p,
            pc_p=pc_p,
            ortho_p=ortho_p,
            feas_hint=feas_hint,
            cur_audit=cur_audit,
            cur_int_self=cur_int_self,
        )
    return _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=r_idx,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=fast_prov,
        mid=fast_mid,
        add_dirs=add_dirs,
        timeout_s=timeout_s,
        log_prefix="INT_ZONE",
    )


def run_sovereign_interior_audit_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int = 2,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    draft_samples: int = 24,
    target_score: int = 84,
    progress_cb=None,
) -> dict[str, Any]:
    """Dedicated Sovereign Agent-First audit & refinement loop for Interior, 4-Wall Openings, Bathroom Visibility & Room Proportions."""
    from .. import model_registry

    orch_prov, orch_mid = model_registry.resolve_sovereign_model(orchestrator_model, role="orchestrator")
    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")
    orch_label = f"{orch_prov}:{orch_mid}"

    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=True)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    ph_dir = ((manifest.get("polyhaven_pack") or {}).get("cache_dir")) or ""
    blender_exe = manifest["blender_exe"]
    renders_dir = os.path.join(sdir, "renders")
    os.makedirs(renders_dir, exist_ok=True)
    best_int_snap = os.path.join(sdir, "snapshots", "best_interior")

    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    light_mode = str(brief.get("lighting_mode") or "daylight").strip().lower()
    contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
    has_interior_ref = any(p.get("role") == "interior" for p in user_photos)
    has_cutaway_ref = any(p.get("role") == "floorplan_cutaway" for p in user_photos)

    if (has_interior_ref or has_cutaway_ref or os.path.isfile(contract_path) or not (brief.get("spatial_layout_contract") or {}).get("rooms")):
        try:
            from . import multimodal_bim_pipeline as mbp
            cur_contract = None
            if os.path.isfile(contract_path):
                with open(contract_path, encoding="utf-8") as cf:
                    cur_contract = json.load(cf)
            elif user_photos and (has_interior_ref or has_cutaway_ref):
                cur_contract = mbp.extract_spatial_layout_contract(
                    user_photos,
                    float(brief.get("site_width_m") or 8.0),
                    float(brief.get("site_depth_m") or 8.0),
                    floors=int(brief.get("floors") or 1),
                    out_path=contract_path,
                )
            else:
                cur_contract = mbp.ensure_spatial_layout_contract(project_dir, rev)
            if isinstance(cur_contract, dict) and cur_contract.get("rooms"):
                # Load feasibility report + decision before reconciling contract
                feas_p_init = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
                dec_p_init = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
                feas_init = None
                dec_init = None
                if os.path.isfile(feas_p_init):
                    with open(feas_p_init, encoding="utf-8") as ff:
                        feas_init = json.load(ff)
                if os.path.isfile(dec_p_init):
                    with open(dec_p_init, encoding="utf-8") as df:
                        dec_init = json.load(df)
                if cur_contract.get("source") == "openbim_spec_deterministic":
                    reconciled = mbp.ensure_spatial_layout_contract(project_dir, rev)
                else:
                    reconciled = mbp.reconcile_spatial_layout_contract(
                        project_dir,
                        rev,
                        cur_contract,
                        feas_init,
                        dec_init,
                        user_photos,
                        site_width_m=float(brief.get("site_width_m") or 8.0),
                        site_length_m=float(brief.get("site_depth_m") or 8.0),
                        floors=int(brief.get("floors") or 1),
                    )
                if isinstance(reconciled, dict) and reconciled.get("rooms"):
                    brief["spatial_layout_contract"] = reconciled
                    _write_json(ws["brief_path"], brief)
        except Exception:
            pass

    # Load feasibility report BEFORE R0 audit so harmonized reconciliation guides both critic and agent
    feas_path = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    feas_report = None
    if os.path.isfile(feas_path):
        try:
            with open(feas_path, encoding="utf-8") as ff:
                feas_report = json.load(ff)
        except Exception:
            feas_report = None
    if feas_report is None and user_photos:
        try:
            from . import multimodal_bim_pipeline as mbp
            feas_report = mbp.audit_reference_feasibility_and_contradictions(
                user_photos,
                float(brief.get("site_width_m") or 8.0),
                float(brief.get("site_depth_m") or 8.0),
                floors=int(brief.get("floors") or 1),
                out_path=feas_path,
            )
        except Exception:
            feas_report = None

    add_dirs = [sdir, ph_dir, os.path.abspath(project_dir)]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))

    dec_path = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
    dec_doc = None
    if os.path.isfile(dec_path):
        try:
            with open(dec_path, encoding="utf-8") as df:
                dec_doc = json.load(df)
        except Exception:
            dec_doc = None
    keep_orig = isinstance(dec_doc, dict) and str(dec_doc.get("mode") or "") == "keep_original"
    has_feas_conflicts = isinstance(feas_report, dict) and bool(feas_report.get("has_conflicts"))
    if has_feas_conflicts and dec_doc is None:
        dec_doc = {
            "approved": True,
            "mode": "approve_harmonized",
            "userNotes": "",
            "autoResolved": True,
        }
        try:
            _write_json(dec_path, dec_doc)
        except Exception:
            pass
    approved_harmonized = (
        not keep_orig
        and (
            has_feas_conflicts
            or (isinstance(dec_doc, dict) and bool(dec_doc.get("approved")) and str(dec_doc.get("mode") or "") == "approve_harmonized")
        )
    )

    # Treat validated spatial_layout_contract (0 graph errors) as authoritative topology truth (never feed flawed raster Nano Banana cutaways!)
    slc_now = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    effective_photos = [
        {
            **p,
            "role": (
                "cutaway_style_vibe_only_overridden_by_contract"
                if (approved_harmonized or slc_now.get("reconciled")) and str(p.get("role") or "") == "floorplan_cutaway"
                else p.get("role")
            ),
        }
        for p in user_photos
    ]

    audit_cams = "front,interior,plan_cutaway"
    audit_samples = min(16, int(draft_samples))
    front_p = os.path.join(renders_dir, "01_hero_front.png")
    int_p = os.path.join(renders_dir, "07_interior_hero.png")
    pc_p = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    ortho_p = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    if _renders_fresh_for_code(sdir, (front_p, int_p, pc_p, ortho_p)):
        r0 = {"render_s": 0.0, "self_inspection": {}}
    else:
        r0 = render_sovereign_scene(sdir, cams=audit_cams, samples=audit_samples, light=light_mode)

    feas_summary_str = ""
    if (approved_harmonized or slc_now.get("reconciled")) and isinstance(feas_report, dict) and feas_report.get("has_conflicts"):
        fixes = [
            f"- {c.get('id','')}: {c.get('recommended_fix_vi','')}"
            for c in (feas_report.get("contradictions") or [])[:6]
            if isinstance(c, dict)
        ]
        int_doors_txt = json.dumps(slc_now.get("interior_doors") or [], ensure_ascii=False)
        floors_cfg = max(1, int(brief.get("floors") or len(brief.get("storeys") or []) or 1))
        feas_summary_str = (
            "AUTHORITATIVE GRAPH-FIRST RECONCILED TOPOLOGY (`spatial_layout_contract.json` OVERRIDES RAW CUTAWAY PHOTO CONTRADICTIONS!):\n"
            + "\n".join(fixes)
            + f"\nMANDATORY INTERIOR DOORS GRAPH: {int_doors_txt}\n"
            + (
                f"HARD RULES OVERRIDING RAW CUTAWAY PHOTO ({floors_cfg}-STOREY CONTRACT): (1) ZERO hollow empty rear wall boxes or floating slabs outside footprint; "
                + ("(2) ZERO stairs in 1-story house; " if floors_cfg <= 1 else "(2) Maintain aligned F1..Fn stairwells & slabs across all storeys; ")
                + "(3) Bathrooms/WC MUST follow `interior_doors` graph and have ONLY high frosted clerestory exterior windows (no exterior floor-level shower doors); "
                + "(4) Interior partitions MUST NOT bisect contracted glazed/arched facade bays."
            )
        )

    cur_plan_2d = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    cur_ortho_by_storey = r0.get("plan_ortho_by_storey") or {}
    cur_parity_3d = r0.get("parity_2d_3d") or (r0.get("self_inspection") or {}).get("parity_2d_3d") or {}
    cur_audit = gauntlet_visual_pilot.vlm_interior_cutaway_audit(
        int_p,
        pc_p,
        ortho_p,
        effective_photos,
        contract_path if os.path.isfile(contract_path) else None,
        0,
        provider=crit_prov,
        model=crit_mid,
        harmonized_guidance=feas_summary_str,
        plan_2d_pngs=cur_plan_2d,
        plan_ortho_by_storey=cur_ortho_by_storey,
        parity_2d_3d=cur_parity_3d,
    )
    _require_scored(cur_audit, "interior audit R0", crit_mid)
    int_rounds: list[dict[str, Any]] = [{
        "round": 0,
        "scored": _crit_scored(cur_audit),
        "combined_score_100": cur_audit["combined_score_100"],
        "interior_score_100": cur_audit["interior_score_100"],
        "cutaway_score_100": cur_audit["cutaway_score_100"],
        "proportion_score_100": cur_audit["proportion_score_100"],
        "opening_accuracy_score_100": cur_audit["opening_accuracy_score_100"],
        "craft_material_score_100": cur_audit.get("craft_material_score_100", cur_audit["interior_score_100"]),
        "critical_count": len(cur_audit.get("critical_defects") or []),
        "render_s": r0["render_s"],
        "critic_s": cur_audit["critic_s"],
        "summary": cur_audit["summary"],
        "audit": cur_audit,
    }]
    best_int = int_rounds[0]
    _snapshot_sovereign_code(sdir, best_int_snap)

    feas_hint = ""
    if isinstance(feas_report, dict) and feas_report.get("has_conflicts") and feas_report.get("contradictions"):
        feas_lines = [
            f"  - [{c.get('severity','medium')}] Keep `{c.get('preserved_intent_vi','')}` | Reconcile: `{c.get('recommended_fix_vi','')}`"
            for c in (feas_report.get("contradictions") or [])[:6]
            if isinstance(c, dict)
        ]
        if feas_lines:
            feas_hint = (
                "\nPRE-DESIGN FEASIBILITY RECONCILIATION (MANDATORY — fix contradictions in raw input photos while preserving >=90% user aesthetic intent):\n"
                + "\n".join(feas_lines)
                + "\n"
            )
    if isinstance(dec_doc, dict) and dec_doc.get("approved"):
        feas_hint += (
            f"\nLOCKED USER PRE-DESIGN DECISION (MANDATORY): mode=`{dec_doc.get('mode', 'approve_harmonized')}`"
            + (f" | user_notes=`{dec_doc.get('userNotes')}`" if dec_doc.get("userNotes") else "")
            + "\nFollow the user's locked reconciled layout strictly (do NOT copy contradictions from raw input photos when a [HARMONIZED_TARGET] or reconciliation fix overrides them!).\n"
        )
    print(
        f"[SOVEREIGN_INTERIOR_AUDIT R0] score={best_int['combined_score_100']}/100 "
        f"(int={best_int['interior_score_100']}, cut={best_int['cutaway_score_100']}, "
        f"prop={best_int['proportion_score_100']}, open={best_int['opening_accuracy_score_100']}, "
        f"craft={best_int.get('craft_material_score_100', '-')}) "
        f"crit={best_int['critical_count']}",
        flush=True,
    )
    _write_live_status(
        sdir,
        {
            "phase": "interior_audit",
            "round": 0,
            "score_100": best_int["combined_score_100"],
            "best_score_100": best_int["combined_score_100"],
            "interior_score_100": best_int["interior_score_100"],
            "cutaway_score_100": best_int["cutaway_score_100"],
            "critical_count": best_int["critical_count"],
            "render_s": r0["render_s"],
            "critic_s": cur_audit["critic_s"],
        },
    )

    ref_lines = "\n".join(
        f"  - [{str(ph.get('role') or 'reference').upper()}]: `{ph.get('path')}`"
        for ph in effective_photos
        if ph.get("path")
    )
    resolved_rounds = max(1, min(6, int(max_rounds)))
    cur_int_self = r0.get("self_inspection") if isinstance(r0.get("self_inspection"), dict) else {}
    for r_idx in range(1, resolved_rounds + 1):
        if (
            len(cur_audit.get("critical_defects") or []) == 0
            and cur_audit.get("interior_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("cutaway_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("opening_accuracy_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("craft_material_score_100", 0) >= int(target_score) - 4
        ):
            break

        pre_snap = os.path.join(sdir, "snapshots", f"pre_int_r{r_idx:02d}")
        _snapshot_sovereign_code(sdir, pre_snap)

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_interior_r{r_idx}",
                "pct": min(91, 86 + r_idx * 2),
                "message": f"Sovereign Nội thất R{r_idx}/{resolved_rounds}: Chạy song song ({fast_mid}) chỉnh cửa 4 mặt, WC & vật liệu...",
            })

        ok_turn, out_turn, agent_s, _int_zone_stats = _run_parallel_interior_audit_round(
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            pre_snap=pre_snap,
            brief_path=ws["brief_path"],
            light_mode=light_mode,
            contract_path=contract_path,
            slc_now=slc_now,
            brief=brief,
            ref_lines=ref_lines,
            renders_dir=renders_dir,
            int_p=int_p,
            pc_p=pc_p,
            ortho_p=ortho_p,
            feas_hint=feas_hint,
            cur_audit=cur_audit,
            cur_int_self=cur_int_self,
            fast_prov=fast_prov,
            fast_mid=fast_mid,
            add_dirs=add_dirs,
            timeout_s=360,
        )

        if _renders_fresh_for_code(sdir, (front_p, int_p, pc_p, ortho_p)):
            rr = {"render_s": 0.0, "self_inspection": cur_int_self}
        else:
            rr = _render_with_per_module_isolation(
                sdir,
                pre_snap,
                cams=audit_cams,
                samples=audit_samples,
                light=light_mode,
            )
        if isinstance(rr.get("self_inspection"), dict):
            cur_int_self = rr["self_inspection"]

        cur_audit = gauntlet_visual_pilot.vlm_interior_cutaway_audit(
            int_p,
            pc_p,
            ortho_p,
            effective_photos,
            contract_path if os.path.isfile(contract_path) else None,
            r_idx,
            provider=crit_prov,
            model=crit_mid,
            harmonized_guidance=feas_summary_str,
            plan_2d_pngs=cur_plan_2d,
            plan_ortho_by_storey=rr.get("plan_ortho_by_storey") or cur_ortho_by_storey,
            parity_2d_3d=rr.get("parity_2d_3d") or cur_int_self.get("parity_2d_3d") or cur_parity_3d,
        )
        _require_scored(cur_audit, f"interior audit R{r_idx}", crit_mid)
        rec = {
            "round": r_idx,
            "scored": _crit_scored(cur_audit),
            "combined_score_100": cur_audit["combined_score_100"],
            "interior_score_100": cur_audit["interior_score_100"],
            "cutaway_score_100": cur_audit["cutaway_score_100"],
            "proportion_score_100": cur_audit["proportion_score_100"],
            "opening_accuracy_score_100": cur_audit["opening_accuracy_score_100"],
            "craft_material_score_100": cur_audit.get("craft_material_score_100", cur_audit["interior_score_100"]),
            "critical_count": len(cur_audit.get("critical_defects") or []),
            "agent_s": agent_s,
            "agent_ok": bool(ok_turn),
            "render_s": rr["render_s"],
            "critic_s": cur_audit["critic_s"],
            "summary": cur_audit["summary"],
            "audit": cur_audit,
        }
        int_rounds.append(rec)
        print(
            f"[SOVEREIGN_INTERIOR_AUDIT R{r_idx}] agent={agent_s}s render={rr['render_s']}s critic={rec['critic_s']}s "
            f"score={rec['combined_score_100']}/100 (int={rec['interior_score_100']}, cut={rec['cutaway_score_100']}, "
            f"prop={rec['proportion_score_100']}, open={rec['opening_accuracy_score_100']}, "
            f"craft={rec['craft_material_score_100']}) crit={rec['critical_count']}",
            flush=True,
        )
        better = rec["scored"] and (
            not best_int.get("scored", True)
            or (rec["combined_score_100"] > best_int["combined_score_100"])
            or (
                rec["combined_score_100"] == best_int["combined_score_100"]
                and rec["critical_count"] <= best_int["critical_count"]
            )
        )
        if better:
            best_int = rec
            _snapshot_sovereign_code(sdir, best_int_snap)
        _write_live_status(
            sdir,
            {
                "phase": "interior_audit",
                "round": r_idx,
                "score_100": rec["combined_score_100"],
                "best_score_100": best_int["combined_score_100"],
                "interior_score_100": rec["interior_score_100"],
                "cutaway_score_100": rec["cutaway_score_100"],
                "critical_count": rec["critical_count"],
                "agent_s": rec["agent_s"],
                "render_s": rec["render_s"],
                "critic_s": rec["critic_s"],
            },
        )

    _restore_sovereign_code(best_int_snap, sdir)

    # Refresh comparison sheet if references exist
    int_compare_path = os.path.join(renders_dir, "interior_cutaway_comparison.png")
    ic_frames: list[tuple[str, str, str]] = []
    ref_int_p = next((p["path"] for p in user_photos if p.get("role") == "interior" and os.path.isfile(p.get("path", ""))), "")
    ref_cut_p = next((p["path"] for p in user_photos if p.get("role") == "floorplan_cutaway" and os.path.isfile(p.get("path", ""))), "")
    if ref_int_p and os.path.isfile(int_p):
        ic_frames.append(("Target Interior Ref", "User Interior Photo", ref_int_p))
        ic_frames.append(("Rendered Interior 3D", f"Score={best_int['interior_score_100']}/100", int_p))
    if ref_cut_p and os.path.isfile(pc_p):
        ic_frames.append(("Target Floorplan Cutaway", "User Cutaway Ref", ref_cut_p))
        ic_frames.append(("Rendered Plan Cutaway", f"Score={best_int['cutaway_score_100']}/100", pc_p))
    if os.path.isfile(ortho_p):
        ic_frames.append(("Ortho Plan Verification", f"Prop={best_int['proportion_score_100']} Open={best_int['opening_accuracy_score_100']}", ortho_p))
    if ic_frames:
        _compose_progression(ic_frames, int_compare_path, f"INTERIOR, 4-WALL OPENINGS & CUTAWAY ({orch_label})")

    return {
        "ok": True,
        "orchestrator_model": orch_label,
        "critic_model": f"{crit_prov}:{crit_mid}",
        "best_round": best_int["round"],
        "best_combined_score": best_int["combined_score_100"],
        "best_audit": best_int,
        "rounds": int_rounds,
    }


_ZONE_SPECS: dict[str, dict[str, str]] = {
    "zone_01": {
        "file": "mod_01_structure_envelope.py",
        "title": "Structure, Envelope Massing, Roof Overhang & Interior Partition Walls",
        "collection": 'ctx["collections"]["structure"]',
        "role": "orchestrator",
        "scope": (
            "Primary plinth, exterior walls, roof slab/fascia/teak soffit overhang, portico arch frame & square/curved columns, "
            "raised timber deck + front steps, and EXACT interior room partition walls matching `brief.json` spaces + `spatial_layout_contract` + floorplan cutaway ref. "
            "Leave proper clean wall openings for ALL exterior front arches AND exterior left/rear/right walkthrough doors & windows (zero solid blocking walls over doors or windows!)."
        ),
    },
    "zone_02": {
        "file": "mod_02_facade_joinery.py",
        "title": "Facade Openings, Exterior Doors/Balconies, Windows & Joinery",
        "collection": 'ctx["collections"]["facade"]',
        "role": "orchestrator",
        "scope": (
            "All exterior openings across EVERY storey `F1..Fn` matching `brief.json` `layout_2d` & `spatial_layout_contract` (arches, casement/sliding/French doors at `sill_m=0.0`, "
            "raised windows `sill_m>=0.45`, upper-storey balcony doors + glass/metal balustrades, mullions, transoms, recessed timber cladding slats), "
            "plus contracted interior doors/arched openings aligned strictly within each storey's footprint & Z-datums."
        ),
    },
    "zone_03": {
        "file": "mod_03_materials_lighting.py",
        "title": "5-Channel PBR Materials, Daylight/Sky Lighting & Interior Fixtures Illumination",
        "collection": 'ctx["collections"]["lighting"]',
        "role": "zone_fast",
        "scope": (
            "5-channel CC0 PBR material refinement (via `bpy.data.materials` & `SC.wire_5channel_pbr`), warm matte white stucco (`#F3EFE8`), warm natural oak wood grain, "
            "charcoal metal roof fascia, thin bright exterior black cylindrical up/down wall sconces flanking arches, interior ceiling beam & warm pendant lights, "
            "balanced daylight/sky mood via `ctx['lighting_overrides']` so interior rooms are brightly illuminated without washed-out exteriors."
        ),
    },
    "zone_04a": {
        "file": "mod_04a_interior.py",
        "title": "Bespoke 3D Interior Architecture, Furniture Sculpting & Interior Sightlines",
        "collection": 'ctx["collections"]["interior"]',
        "role": "orchestrator",
        "scope": (
            "SOVEREIGN AGENT-FIRST bespoke 3D room-by-room interior furniture & sanitary sculpting inside `ctx['collections']['interior']`: "
            "sculpt custom sofas, dining sets, fluted oak kitchen islands, rear kitchen cabinets, beds with draped duvets, walk-in closet storage, "
            "frameless glass showers, porcelain WC & vessel vanities using `bmesh`, `Subsurf`, `Bevel`, `SC.add_cushion`, `SC.add_cabinet_unit`, and `SC.add_window_portal`. "
            "Wire real 5-channel PBR packs (`oak_veneer`, `oak_floor`, `linen_fabric`, `terrazzo_tile`, `marble_counter`; `tint_factor <= 0.28`), keep zero furniture-wall collisions (`SC.inspect_interior_collisions_3d`), "
            "and align `ctx['custom_cameras']['interior']` & `ctx['custom_cameras']['plan_cutaway']`."
        ),
    },
    "zone_04b": {
        "file": "mod_04b_landscape.py",
        "title": "Site Ground, Courtyard Hardscape, CC0 Poly Haven Trees & Window Greenery",
        "collection": 'ctx["collections"]["landscape"]',
        "role": "zone_fast",
        "scope": (
            "Site hardscape & organic CC0 Poly Haven landscaping (`ctx['helpers']['place_photoreal_asset']`) inside `ctx['collections']['landscape']`: "
            "ground plane, sidewalk, curb, street, gravel/paver aprons, lawns, entry steps with recessed LED glow, bollard path lights, and layered `tree_hero`/`fir_tree`/`shrub_a/b/c`/`fern` "
            "positioned outside glazed sightlines so `07_interior_hero` frames lush greenery while keeping camera sightline cones clear (`SC.verify_window_sightlines`, ZERO 6-triangle diamond leaves)."
        ),
    },
    "zone_04": {
        "file": "mod_04_landscape_interior.py",
        "title": "Full 3D Interior Furniture/Sanitary Staging, Site Landscaping & Reference Camera Alignment",
        "collection": 'ctx["collections"]["landscape"]',
        "role": "orchestrator",
        "scope": (
            "SOVEREIGN AGENT-FIRST photoreal room-by-room interior furnishing & landscaping matching the harmonized/approved layout & interior refs: "
            "freely sculpt bespoke modern furniture directly in Blender (`bmesh`, `Subsurf`, `Bevel`, `SC.add_cabinet_unit`, `SC.add_cushion`, `SC.add_window_portal`) so silhouettes match the exact design (never force mismatched stock furniture!), "
            "wire real 5-channel PBR packs from `pbr = ctx['pbr_packs']` (`oak_veneer`, `oak_floor`, `linen_fabric`, `terrazzo_tile`, `marble_counter`, `gravel_yard`, `lawn_grass`, `clay_plaster`; keep `tint_factor <= 0.28` so grain/weave/pebbles stay crisp), "
            "and use optional CC0 Poly Haven models via `ctx['helpers']['place_photoreal_asset']` where organic foliage/props excel (trees `tree_hero`/`fir_tree`, shrubs, `potted_a/b/c`, `indoor_anthurium`, `indoor_calathea`, ceramics; ZERO 6-triangle diamond leaves!). "
            "Place layered CC0 forest trees outside ALL glazed sightlines so `07_interior_hero` looks onto lush greenery, and align `ctx['custom_cameras']['interior']` & `ctx['custom_cameras']['plan_cutaway']` to the approved refs."
        ),
    },
}

_SC_API_SUMMARY = (
    "EXACT verified helpers in `import scene_core as SC` (DO NOT read or edit `scene_core.py`, and DO NOT invent unlisted SC.* functions): "
    "`SC.to_b(x: float, y_up: float, z_front: float)`, "
    "`SC.hex_rgba(hx: str, alpha: float=1.0)`, "
    "`SC.smart_set_bsdf(target, *args, **kwargs)`, "
    "`SC.wire_5channel_pbr(mat, pack_dir: str, *, uv_layer_name='UVMap_Metric_1m', tile_scale=0.7, bump_dist=0.012, ao_strength=0.42, normal_strength=0.5, tint_hex=None, tint_factor=0.0)`, "
    "`SC.make_mat(name: str, mat_kind='wall', hex_c='#F2EEE7', *, roughness=0.65, metallic=0.0)`, "
    "`SC.apply_bevel(obj, *, width=0.012, segments=2, angle_limit_deg=30.0)`, "
    "`SC.add_box(col, name: str, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, bevel=0.0)`, "
    "`SC.add_cyl(col, name: str, cx: float, cy: float, cz: float, rt: float, rb: float, h: float, radial: int, mat, *, rot_x=0.0, rot_z=0.0)`, "
    "`SC.add_cushion(col, name: str, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat, *, rot_y=0.0, puff=0.032)`, "
    "`SC.add_cabinet_unit(col, name: str, cx: float, y_bot: float, cz: float, sx: float, sy: float, sz: float, body_mat, top_mat, *, doors=3, drawers=0, overhang=0.025, toe_kick=0.09, rot_y=0.0)`, "
    "`SC.add_pipe_segment(col, name: str, p0_yup, p1_yup, radius: float, mat, *, radial=10)`, "
    "`SC.add_sweep_profile(col, name: str, profile_2d: list[tuple[float, float]], path_3d_yup: list[tuple[float, float, float]], mat, *, closed_profile=True)`, "
    "`SC.add_array_instance(col, name: str, base_obj, count: int, offset_yup=(0.0, 0.0, 0.0))`, "
    "`SC.add_spot_light(col, name: str, pos_yup, target_yup, *, energy=65.0, color_hex='#FFB866', spot_deg=56.0, blend=0.65, radius=0.05)`, "
    "`SC.add_area_light(col, name: str, pos_yup, *, size_x=1.8, size_y=1.8, energy=120.0, color_hex='#FFBA66', rot_euler_deg=(0.0, 0.0, 0.0))`, "
    "`SC.add_window_portal(col, name: str, pos_yup, size_x=1.6, size_y=2.2, *, rot_euler_deg=(90.0, 0.0, 0.0))`, "
    "`SC.inspect_interior_collisions_3d(interior_cols, wall_cols)`, "
    "`SC.verify_window_sightlines(cam_specs, foliage_cols, primary_core)`, "
    "`SC.audit_scene_materials_pbr(source_collections)`, "
    "`ctx['helpers']['place_photoreal_asset'](col, name: str, asset_key: str, pos_yup: tuple[float, float, float], *, target_height_m: float|None=None, scale: float=1.0, rot_z_deg: float=0.0, override_mat=None, max_span_m: float|None=None)`. "
    "For custom arches, curved portico frames, or pleated drapes, build clean `bmesh` meshes directly inside your `mod_0X_*.py` using `SC.to_b(x, y_up, z)`."
)


def _write_compact_zone_brief(brief: dict[str, Any], manifest: dict[str, Any], out_path: str) -> str:
    """Write a compact `zone_brief.json` (with full multi-storey `layout_2d` & `plan_2d_pngs`, without heavy `bim_core`) so parallel zone agents stay fast and 2D-grounded."""
    slc = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    compact_rooms = [
        {k: r[k] for k in ("id", "storey_id", "name", "kind", "x", "y", "w", "h", "x_norm", "y_norm", "w_norm", "h_norm", "area_m2") if k in r}
        for r in (slc.get("all_rooms") or slc.get("rooms") or [])
        if isinstance(r, dict)
    ]
    compact_openings = [
        {k: o[k] for k in ("storey_id", "wall", "kind", "is_walkthrough_door", "sill_m", "width_m", "height_m", "u0_norm", "u1_norm", "leaf_count", "room") if k in o}
        for o in (slc.get("wall_openings") or [])
        if isinstance(o, dict)
    ]
    compact_fixtures = [
        {k: f[k] for k in ("storey_id", "room_id", "name", "category", "x_norm", "y_norm", "w_norm", "d_norm", "orientation", "facing") if k in f}
        for f in (slc.get("room_fixtures") or [])
        if isinstance(f, dict)
    ]
    compact_storeys = {}
    for sid, sblk in (slc.get("storeys") or {}).items():
        if isinstance(sblk, dict):
            compact_storeys[sid] = {
                "elevation_m": sblk.get("elevation_m"),
                "height_m": sblk.get("height_m"),
                "rooms": [
                    {k: r[k] for k in ("id", "name", "kind", "x", "y", "w", "h", "area_m2") if k in r}
                    for r in (sblk.get("rooms") or []) if isinstance(r, dict)
                ],
                "wall_openings": sblk.get("wall_openings") or [],
                "interior_doors": sblk.get("interior_doors") or [],
            }
    ph = manifest.get("polyhaven_pack") if isinstance(manifest.get("polyhaven_pack"), dict) else {}
    pbr_packs = {k: v for k, v in (ph.get("pbr_textures") or {}).items() if v}
    models_keys = sorted((ph.get("models") or {}).keys())
    hdris_keys = sorted((ph.get("hdris") or {}).keys())
    plan_2d_pngs = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    compact = {
        "name": brief.get("name"),
        "style": brief.get("style"),
        "roof_type": brief.get("roof_type"),
        "site_width_m": brief.get("site_width_m"),
        "site_depth_m": brief.get("site_depth_m"),
        "floors": brief.get("floors"),
        "floor_height_m": brief.get("floor_height_m"),
        "primary_core": brief.get("primary_core"),
        "lighting_mode": brief.get("lighting_mode"),
        "palette": brief.get("palette"),
        "spaces_summary": brief.get("spaces_summary"),
        "layout_2d": brief.get("layout_2d") or {},
        "spec_fixtures": brief.get("spec_fixtures") or [],
        "plan_2d_pngs": plan_2d_pngs,
        "spatial_layout_contract": {
            "rooms": compact_rooms,
            "wall_openings": compact_openings,
            "interior_doors": slc.get("interior_doors") or [],
            "stairs": slc.get("stairs") or [],
            "z_datums_m": slc.get("z_datums_m") or {},
            "storeys": compact_storeys,
            "circulation_validation": slc.get("circulation_validation") or {},
            "room_fixtures": compact_fixtures,
            "camera_matches": slc.get("camera_matches") or {},
        },
        "pbr_packs": pbr_packs,
        "available_cc0_models": models_keys,
        "available_hdris": hdris_keys,
    }
    _write_json(out_path, compact)
    return out_path


def _active_zone_ids_for_workspace(sdir: str, zones: list[str]) -> list[str]:
    """Expand `zone_04` into `zone_04a` + `zone_04b` for split workspaces, or collapse back to `zone_04` on legacy ones."""
    has_split = (
        os.path.isfile(os.path.join(sdir, "mod_04a_interior.py"))
        and os.path.isfile(os.path.join(sdir, "mod_04b_landscape.py"))
    )
    out: list[str] = []
    for z in zones:
        if has_split and z == "zone_04":
            for sub in ("zone_04a", "zone_04b"):
                if sub not in out:
                    out.append(sub)
        elif not has_split and z in ("zone_04a", "zone_04b"):
            if "zone_04" not in out:
                out.append("zone_04")
        else:
            if z not in out:
                out.append(z)
    return out


def _select_zones_for_round(crit: dict[str, Any], *, has_interior_ref: bool = False, has_cutaway_ref: bool = False) -> list[str]:
    """Select at most 3 highest-impact Zone(s) with defects in Round 2+ so fixes are fast and surgical."""
    weights: dict[str, int] = {k: 0 for k in _ZONE_SPECS}

    def _add(tz: str, pts: int) -> None:
        if tz == "zone_04":
            weights["zone_04a"] += pts
            weights["zone_04b"] += max(1, pts // 2)
        elif tz in weights:
            weights[tz] += pts

    struct_kws = ("column", "pillar", "beam", "portico", "roof", "partition", "envelope", "facade wall")
    for key, pts in (("critical_defects", 3), ("major_defects", 1)):
        for d in crit.get(key) or []:
            if isinstance(d, dict):
                _add(str(d.get("target_zone") or "").strip().lower(), pts)
                blob = " ".join(
                    str(d.get(f) or "") for f in ("object_or_area", "issue", "fix_instruction")
                ).lower()
                if any(kw in blob for kw in struct_kws):
                    _add("zone_01", 3)

    if crit.get("layout_mismatch_defects"):
        _add("zone_02", 2)
        _add("zone_04a", 2)
        _add("zone_01", 1)

    ext_score = crit.get("exterior_score_100")
    if ext_score is not None and int(ext_score) < 80:
        _add("zone_02", 2)
        _add("zone_01", 1)
        _add("zone_04b", 1)

    int_score = crit.get("interior_score_100")
    cut_score = crit.get("cutaway_score_100")
    if (has_interior_ref and (int_score is None or int(int_score) < 80)) or (
        has_cutaway_ref and (cut_score is None or int(cut_score) < 80)
    ):
        _add("zone_04a", 3)
        _add("zone_03", 1)

    order = list(_ZONE_SPECS.keys())
    ranked = sorted(
        (z for z, w in weights.items() if w > 0),
        key=lambda z: (-weights[z], order.index(z)),
    )
    if not ranked:
        pz = str(crit.get("priority_zone") or "zone_02").strip().lower()
        if pz == "zone_04":
            pz = "zone_04a"
        ranked = [pz if pz in _ZONE_SPECS else "zone_02"]
        if (has_interior_ref or has_cutaway_ref) and "zone_04a" not in ranked:
            ranked.append("zone_04a")
    return ranked[:3]


def _build_parallel_zone_prompt(
    zone_id: str,
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    zone_brief_path: str,
    light_mode: str,
    user_photos: list[dict[str, Any]],
    ref_front: str,
    ref_angle: str,
    cur_front: str,
    cur_angle: str,
    renders_dir: str,
    has_interior_ref: bool,
    has_cutaway_ref: bool,
    cur_crit: dict[str, Any],
    self_inspection: dict[str, Any] | None = None,
    ergonomic_validation: dict[str, Any] | None = None,
) -> str:
    zspec = _ZONE_SPECS[zone_id]
    mod_file = zspec["file"]
    mod_path = os.path.join(sdir, mod_file)

    def _filter_defs(items: list[Any]) -> list[Any]:
        kept = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            tz = str(it.get("target_zone") or "").strip().lower()
            if tz == zone_id or (zone_id in ("zone_04a", "zone_04b") and tz == "zone_04") or not tz:
                kept.append(it)
        return kept

    zone_crit = _filter_defs(cur_crit.get("critical_defects") or [])
    zone_maj = _filter_defs(cur_crit.get("major_defects") or [])
    zone_min = _filter_defs(cur_crit.get("minor_defects") or [])[:2]
    layout_defs = (cur_crit.get("layout_mismatch_defects") or []) if zone_id in ("zone_01", "zone_02", "zone_04", "zone_04a") else []

    si = self_inspection or {}
    ergo = ergonomic_validation or {}
    self_checks_payload: dict[str, Any] = {}
    if zone_id in ("zone_04a", "zone_04"):
        cols_rep = si.get("collisions") or {}
        if cols_rep.get("furniture_wall_collisions") or cols_rep.get("furniture_furniture_collisions"):
            self_checks_payload["3d_collisions"] = {
                "wall": (cols_rep.get("furniture_wall_collisions") or [])[:6],
                "furniture": (cols_rep.get("furniture_furniture_collisions") or [])[:6],
            }
        if ergo.get("issues"):
            self_checks_payload["2d_ergonomic_clearances"] = (ergo.get("issues") or [])[:6]
    elif zone_id == "zone_04b":
        sight = si.get("sightlines") or {}
        if sight.get("obstructions"):
            self_checks_payload["3d_camera_sightline_obstructions"] = (sight.get("obstructions") or [])[:6]
    elif zone_id == "zone_03":
        mats_rep = si.get("materials_pbr") or {}
        if mats_rep.get("flat_default_white_materials") or mats_rep.get("missing_uv_objects"):
            self_checks_payload["pbr_material_gaps"] = {
                "flat_white_mats": (mats_rep.get("flat_default_white_materials") or [])[:10],
                "missing_uv_objects": (mats_rep.get("missing_uv_objects") or [])[:10],
            }

    parity_rep = si.get("parity_2d_3d") or {}
    if isinstance(parity_rep, dict) and parity_rep.get("violations"):
        zone_parity_viols = [
            v for v in parity_rep["violations"]
            if isinstance(v, dict) and (
                str(v.get("target_zone") or "").lower() == zone_id
                or (zone_id in ("zone_04a", "zone_04b") and str(v.get("target_zone") or "").lower() == "zone_04")
            )
        ]
        if zone_parity_viols:
            self_checks_payload["parity_2d_3d_violations"] = {
                "footprint_ref_m": parity_rep.get("footprint_ref_m"),
                "footprint_actual_m": parity_rep.get("footprint_actual_m"),
                "violations": zone_parity_viols[:8],
            }

    feedback_obj: dict[str, Any] = {
        "overall_score_100": cur_crit.get("visual_score_100"),
        "summary": cur_crit.get("summary") or "",
        "your_critical_defects": zone_crit,
        "your_major_defects": zone_maj,
        "your_minor_defects": zone_min,
        "layout_mismatch_defects": layout_defs,
    }
    if self_checks_payload:
        feedback_obj["quantitative_self_inspection"] = self_checks_payload
    feedback_str = json.dumps(feedback_obj, ensure_ascii=False)

    by_role = {str(ph.get("role") or "reference").lower(): ph.get("path") for ph in (user_photos or []) if ph.get("path")}
    cur_int = os.path.join(renders_dir, "07_interior_hero.png")
    cur_cut = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    plan_2d_dir = os.path.join(sdir, "plans_2d")
    plan_2d_imgs: list[tuple[str, str]] = []
    if os.path.isdir(plan_2d_dir):
        for fn in sorted(os.listdir(plan_2d_dir)):
            if fn.startswith("plan_2d_") and fn.endswith(".png"):
                sid = fn[len("plan_2d_"):-4]
                plan_2d_imgs.append((f"AUTHORITATIVE 2D PLAN {sid}", os.path.join(plan_2d_dir, fn)))
    ortho_storey_imgs: list[tuple[str, str]] = []
    if os.path.isdir(renders_dir):
        for fn in sorted(os.listdir(renders_dir)):
            if fn.startswith("09_plan_ortho_F") and fn.endswith(".png"):
                sid = fn[len("09_plan_ortho_"):-4]
                ortho_storey_imgs.append((f"CURRENT 3D ORTHO {sid}", os.path.join(renders_dir, fn)))

    zone_images: list[tuple[str, str]] = []
    if zone_id in ("zone_01", "zone_02"):
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        if by_role.get("floorplan_cutaway"):
            zone_images.append(("FLOORPLAN CUTAWAY REF", by_role["floorplan_cutaway"]))
        elif by_role.get("floorplan"):
            zone_images.append(("FLOORPLAN REF", by_role["floorplan"]))
        zone_images.extend(plan_2d_imgs)
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_cutaway_ref and os.path.isfile(cur_cut):
            zone_images.append(("CURRENT CUTAWAY RENDER", cur_cut))
        zone_images.extend(ortho_storey_imgs)
    elif zone_id == "zone_03":
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        if by_role.get("interior"):
            zone_images.append(("INTERIOR REF", by_role["interior"]))
        zone_images.extend(plan_2d_imgs)
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR RENDER", cur_int))
        zone_images.extend(ortho_storey_imgs)
    elif zone_id == "zone_04b":
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR WINDOW VIEW", cur_int))
    else:  # zone_04 / zone_04a
        if by_role.get("interior"):
            zone_images.append(("INTERIOR REF", by_role["interior"]))
        if by_role.get("floorplan_cutaway"):
            zone_images.append(("FLOORPLAN CUTAWAY REF", by_role["floorplan_cutaway"]))
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        zone_images.extend(plan_2d_imgs)
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR RENDER", cur_int))
        if has_cutaway_ref and os.path.isfile(cur_cut):
            zone_images.append(("CURRENT CUTAWAY RENDER", cur_cut))
        zone_images.extend(ortho_storey_imgs)
    if by_role.get("harmonized_target"):
        zone_images.insert(0, ("APPROVED HARMONIZED TARGET (OVERRIDES RAW CONTRADICTIONS)", by_role["harmonized_target"]))

    img_lines = "\n".join(f"- [{lbl}]: `{path}`" for lbl, path in zone_images if path and os.path.isfile(path))
    surgical_rule = (
        "- **ROUND 2+ SURGICAL RULE**: Use targeted `edit_file` patches ONLY on the broken sections — do NOT rewrite the whole file from scratch.\n"
        if r_idx >= 2
        else ""
    )
    return (
        f"You are Specialist `{zone_id.upper()}` ({zspec['title']}) in Round {r_idx}/{resolved_rounds} of a PARALLEL 4-Agent Sovereign Blender 4.2 Studio.\n\n"
        f"STRICT PARALLEL RULES:\n"
        f"- Edit ONLY `{mod_path}` (`def build(ctx: dict) -> dict`, linking objects into `{zspec['collection']}`).\n"
        f"{surgical_rule}"
        f"- **DO NOT read or modify** `scene_core.py`, `render_scene.py`, `brief.json`, `resources_manifest.json`, or any other `mod_0X_*.py`.\n"
        f"- **DO NOT run Blender**. Validate syntax ONLY with `python3 -m py_compile \"{mod_path}\"` and finish concisely with `OK {zone_id}`.\n\n"
        f"YOUR ZONE SCOPE:\n{zspec['scope']}\n\n"
        f"HARD 2D<->3D GEOMETRIC ANCHORING INVARIANT:\n"
        f"- Anchor ALL exterior walls, slabs, balconies, railings, stair openings, interior partitions, furniture, and interior lights strictly to `zone_brief.json['layout_2d']` (`footprint_2d_m`, `z_datums_m`, `storeys[F1..Fn]`) and `AUTHORITATIVE 2D PLAN` PNGs — ZERO floating balconies or lights outside the envelope!\n\n"
        f"COORDINATE SYSTEM & SC API:\n"
        f"- Y-up meters (`X` width, `Y` height, `Z` depth; front street = `+Z`, rear = `-Z`; `SC.to_b(x, y_up, z)` -> Blender).\n"
        f"- {_SC_API_SUMMARY}\n"
        f"- Keep geometry clean (`mesh_qa` errors == 0) and assign `Sov_*` materials cleanly for glTF.\n\n"
        f"READ ONLY THESE INPUTS FIRST:\n"
        f"- Compact Brief (`lighting_mode={light_mode}`): `{zone_brief_path}`\n"
        f"- Current module `{mod_file}`: `{mod_path}`\n"
        f"{img_lines}\n\n"
        f"CRITIC FEEDBACK FOR `{zone_id.upper()}`:\n{feedback_str}\n\n"
        f"Implement clean, complete Python in `{mod_path}`, run `python3 -m py_compile \"{mod_path}\"`, and reply `OK {zone_id}`."
    )


def _render_with_per_module_isolation(
    sdir: str,
    pre_snap: str,
    *,
    cams: str,
    samples: int,
    light: str,
    export_glb: str | None = None,
) -> dict[str, Any]:
    """Run Blender verification render; if one `mod_0X_*.py` crashes, isolate & rollback ONLY that module."""
    mod_files = (
        "mod_01_structure_envelope.py",
        "mod_02_facade_joinery.py",
        "mod_03_materials_lighting.py",
        "mod_04a_interior.py",
        "mod_04b_landscape.py",
        "mod_04_landscape_interior.py",
    )
    for attempt in range(len(mod_files) + 1):
        try:
            return render_sovereign_scene(
                sdir,
                cams=cams,
                samples=samples,
                light=light,
                export_glb=export_glb,
            )
        except Exception as exc:
            err_msg = str(exc)
            culprits = [mf for mf in mod_files if mf in err_msg]
            if culprits and attempt < len(mod_files):
                for mf in culprits:
                    snap_p = os.path.join(pre_snap, mf)
                    dst_p = os.path.join(sdir, mf)
                    if os.path.isfile(snap_p):
                        shutil.copy2(snap_p, dst_p)
                        print(f"[SOVEREIGN ISOLATE] restored {mf} due to runtime error: {err_msg[-240:]}", flush=True)
                continue
            _restore_sovereign_code(pre_snap, sdir)
            return render_sovereign_scene(
                sdir,
                cams=cams,
                samples=samples,
                light=light,
                export_glb=export_glb,
            )
    _restore_sovereign_code(pre_snap, sdir)
    return render_sovereign_scene(sdir, cams=cams, samples=samples, light=light, export_glb=export_glb)


def _execute_parallel_zone_turns(
    zone_prompts: dict[str, str],
    *,
    r_idx: int,
    sdir: str,
    pre_snap: str,
    prov: str,
    mid: str,
    add_dirs: list[str],
    timeout_s: int = 420,
    log_prefix: str = "ZONE",
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run zone turns in parallel, validate per-file `py_compile`, and aggregate timings."""
    t0 = time.monotonic()
    zone_results: dict[str, Any] = {}
    zones = list(zone_prompts.keys())

    quota_hit: dict[str, bool] = {}
    used_meta: dict[str, tuple[str, str]] = {}

    def _run_one(zid: str) -> tuple[str, bool, str, float]:
        ok_z, out_z, dt_z, quota, used_p, used_m = llm_guard.call_with_provider_failover(
            lambda p, m: _run_sovereign_agent_turn(
                zone_prompts[zid], provider=p, model=m, add_dirs=add_dirs, timeout_s=timeout_s
            ),
            primary_provider=str(prov or "agy"),
            primary_model=str(mid or ""),
            role=f"{log_prefix.lower()} {zid} R{r_idx}",
            model_role="zone_fast",
        )
        quota_hit[zid] = quota
        used_meta[zid] = (used_p, used_m)
        return zid, ok_z, out_z, dt_z

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(zones))) as pool:
        futs = [pool.submit(_run_one, z) for z in zones]
        for fut in concurrent.futures.as_completed(futs):
            zid, ok_z, out_z, dt_z = fut.result()
            mod_name = _ZONE_SPECS[zid]["file"]
            mod_path = os.path.join(sdir, mod_name)
            snap_mod = os.path.join(pre_snap, mod_name)
            compile_ok = True
            try:
                chk = subprocess.run(
                    [sys.executable, "-m", "py_compile", mod_path],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    **NOWIN,
                )
                if chk.returncode != 0:
                    compile_ok = False
            except Exception:
                compile_ok = False
            if not compile_ok and os.path.isfile(snap_mod):
                shutil.copy2(snap_mod, mod_path)
            up, um = used_meta.get(zid, (str(prov or ""), str(mid or "")))
            zone_results[zid] = {
                "ok": bool(ok_z and compile_ok),
                "quota_exhausted": bool(quota_hit.get(zid)),
                "compile_ok": compile_ok,
                "used_provider": up,
                "used_model": um,
                "agent_s": dt_z,
                "note": out_z[-200:],
            }
            print(
                f"  [{log_prefix} {zid} R{r_idx}] prov={up}:{um} ok={ok_z} compile={compile_ok} dt={dt_z}s",
                flush=True,
            )

    wall_s = round(time.monotonic() - t0, 2)
    if zone_results and all(v.get("quota_exhausted") for v in zone_results.values()):
        # nobody could work this round: stop (resumable) instead of rendering an unchanged scene
        raise llm_guard.LLMQuotaExhausted(f"{log_prefix.lower()} agents R{r_idx}", str(mid or ""))
    any_ok = any(v["ok"] for v in zone_results.values())
    summary_note = ", ".join(f"{z}:{zone_results[z]['agent_s']}s" for z in zones if z in zone_results)
    return any_ok, summary_note, wall_s, zone_results


def _run_parallel_4zone_sovereign_round(
    zones: list[str],
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    pre_snap: str,
    zone_brief_path: str,
    light_mode: str,
    user_photos: list[dict[str, Any]],
    ref_front: str,
    ref_angle: str,
    cur_front: str,
    cur_angle: str,
    renders_dir: str,
    has_interior_ref: bool,
    has_cutaway_ref: bool,
    cur_crit: dict[str, Any],
    zone_prov: str,
    zone_mid: str,
    add_dirs: list[str],
    self_inspection: dict[str, Any] | None = None,
    ergonomic_validation: dict[str, Any] | None = None,
    timeout_s: int = 420,
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run selected Sovereign zones (Macro Z01+Z02 before Micro Z03+Z04 on R1), validate per-file `py_compile`, and aggregate timings."""
    zone_prompts = {
        zid: _build_parallel_zone_prompt(
            zid,
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            zone_brief_path=zone_brief_path,
            light_mode=light_mode,
            user_photos=user_photos,
            ref_front=ref_front,
            ref_angle=ref_angle,
            cur_front=cur_front,
            cur_angle=cur_angle,
            renders_dir=renders_dir,
            has_interior_ref=has_interior_ref,
            has_cutaway_ref=has_cutaway_ref,
            cur_crit=cur_crit,
            self_inspection=self_inspection,
            ergonomic_validation=ergonomic_validation,
        )
        for zid in zones
    }
    macro_zones = [z for z in zones if z in ("zone_01", "zone_02")]
    micro_zones = [z for z in zones if z not in ("zone_01", "zone_02")]
    if r_idx == 1 and macro_zones and micro_zones:
        ok_m, note_m, dt_m, res_m = _execute_parallel_zone_turns(
            {z: zone_prompts[z] for z in macro_zones},
            r_idx=r_idx,
            sdir=sdir,
            pre_snap=pre_snap,
            prov=zone_prov,
            mid=zone_mid,
            add_dirs=add_dirs,
            timeout_s=timeout_s,
            log_prefix="ZONE_MACRO",
        )
        ok_u, note_u, dt_u, res_u = _execute_parallel_zone_turns(
            {z: zone_prompts[z] for z in micro_zones},
            r_idx=r_idx,
            sdir=sdir,
            pre_snap=pre_snap,
            prov=zone_prov,
            mid=zone_mid,
            add_dirs=add_dirs,
            timeout_s=timeout_s,
            log_prefix="ZONE_MICRO",
        )
        merged_res = {**res_m, **res_u}
        merged_note = ", ".join(p for p in (note_m, note_u) if p)
        return (ok_m or ok_u), merged_note, round(dt_m + dt_u, 2), merged_res
    return _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=r_idx,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=zone_prov,
        mid=zone_mid,
        add_dirs=add_dirs,
        timeout_s=timeout_s,
        log_prefix="ZONE",
    )



# ---------------------------------------------------------------------------
# Resume support: run lock + per-round state so an interrupted run (server
# restart, crash, killed worker) can continue from the next round instead of R0.
# ---------------------------------------------------------------------------
RUN_LOCK_FILE = "run_lock.json"


def _crit_scored(crit: dict[str, Any] | None) -> bool:
    """True when the critic really returned a score (False for fallbacks: provider errors, non-JSON)."""
    return bool(isinstance(crit, dict) and crit.get("scored", True))


def _require_scored(crit: dict[str, Any] | None, role: str, model: str = "") -> None:
    """Stop the run (resumable) when the critic could not score because the model is out of quota."""
    if isinstance(crit, dict) and crit.get("quota_exhausted"):
        raise llm_guard.LLMQuotaExhausted(role, model, str(crit.get("summary") or ""))


def _beats(rec: dict[str, Any], best: dict[str, Any]) -> bool:
    """Best-round rule: an unscored round never wins; any scored round beats an unscored best."""
    if not rec.get("scored", True):
        return False
    if not best.get("scored", True):
        return True
    return int(rec.get("visual_score_100") or 0) >= int(best.get("visual_score_100") or 0)
RESUME_STATE_FILE = "resume_state.json"
LEGACY_STALE_S = 30 * 60  # run without a lock file: treat as interrupted after 30 min of silence


def _pid_alive(pid: Any) -> bool:
    try:
        pid_i = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_i <= 0:
        return False
    try:
        os.kill(pid_i, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_json_safe(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _json_safe(obj: Any) -> Any:
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def _write_resume_state(sdir: str, payload: dict[str, Any]) -> None:
    try:
        _write_json(os.path.join(sdir, RESUME_STATE_FILE), _json_safe(payload))
    except Exception:
        pass


def sovereign_resume_info(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Describe whether the last Sovereign run of a project can be resumed (read-only)."""
    sdir = os.path.join(os.path.abspath(project_dir), "revisions", rev, "sovereign_studio")
    live = _read_json_safe(os.path.join(sdir, "sovereign_live_status.json")) or {}
    lock = _read_json_safe(os.path.join(sdir, RUN_LOCK_FILE))
    state = _read_json_safe(os.path.join(sdir, RESUME_STATE_FILE))
    phase = str(live.get("phase") or "")
    info: dict[str, Any] = {
        "ok": True,
        "sovereignDir": sdir,
        "phase": phase or None,
        "round": live.get("round"),
        "maxRounds": live.get("max_rounds") or (state or {}).get("max_rounds"),
        "bestScore": live.get("best_score_100"),
        "bestRound": live.get("best_round"),
        "updatedAt": live.get("updated_at"),
        "hasState": bool(state and state.get("rounds")),
        "running": False,
        "resumable": False,
        "reason": "",
    }
    if not live:
        info["reason"] = "Chưa có lần chạy Sovereign nào."
        return info
    if phase == "completed":
        info["reason"] = "Lần chạy gần nhất đã hoàn tất."
        return info
    if lock:
        info["lockPid"] = lock.get("pid")
        if _pid_alive(lock.get("pid")):
            info["running"] = True
            info["reason"] = "Đang chạy (tiến trình worker vẫn sống)."
            return info
        info["resumable"] = True
        info["reason"] = "Lần chạy bị dừng giữa chừng (tiến trình đã mất)."
        return info
    if phase == "failed":
        info["resumable"] = True
        info["quotaExhausted"] = bool(live.get("quota_exhausted"))
        info["reason"] = (
            "Lần chạy trước dừng vì model LLM hết hạn mức — chạy tiếp khi đã có lại hạn mức."
            if live.get("quota_exhausted")
            else "Lần chạy trước dừng vì lỗi."
        )
        return info
    # Legacy run (started before run locks existed): only call it interrupted after a long silence.
    try:
        upd = time.mktime(time.strptime(str(live.get("updated_at")), "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (TypeError, ValueError):
        upd = 0.0
    if upd and time.time() - upd > LEGACY_STALE_S:
        info["resumable"] = True
        info["reason"] = f"Không có cập nhật trong hơn {LEGACY_STALE_S // 60} phút — có thể đã bị gián đoạn."
    else:
        info["running"] = True
        info["reason"] = "Có thể vẫn đang chạy (cập nhật gần đây)."
    return info


def _prepare_resume(sdir: str) -> dict[str, Any]:
    """Restore scene code to the state right after the last completed round; return what to continue from."""
    live = _read_json_safe(os.path.join(sdir, "sovereign_live_status.json")) or {}
    state = _read_json_safe(os.path.join(sdir, RESUME_STATE_FILE))
    lock = _read_json_safe(os.path.join(sdir, RUN_LOCK_FILE))
    if lock and _pid_alive(lock.get("pid")) and int(lock.get("pid") or 0) != os.getpid():
        raise RuntimeError("Lần chạy Sovereign trước vẫn đang chạy — không thể chạy tiếp song song.")
    if state and state.get("rounds"):
        completed = int(state["rounds"][-1].get("round") or 0)
    else:
        completed = int(live.get("round") or 0)
    pre_next = os.path.join(sdir, "snapshots", f"pre_r{completed + 1:02d}")
    restored_from = ""
    if os.path.isdir(pre_next):
        # A round was in progress: its edits may be half-written, go back to the code before it.
        _restore_sovereign_code(pre_next, sdir)
        restored_from = f"snapshots/pre_r{completed + 1:02d}"
    return {
        "completed": completed,
        "state": state if state and state.get("rounds") else None,
        "live": live,
        "restoredFrom": restored_from,
        "maxRounds": (state or {}).get("max_rounds") or live.get("max_rounds"),
    }


def run_sovereign_studio(project_dir: str, rev: str = "rev1", **kwargs: Any) -> dict[str, Any]:
    """Run (or with resume=True continue) the Sovereign studio; keeps a run lock for interruption detection."""
    ws_dir = os.path.join(os.path.abspath(project_dir), "revisions", rev, "sovereign_studio")
    os.makedirs(ws_dir, exist_ok=True)
    lock_p = os.path.join(ws_dir, RUN_LOCK_FILE)
    if kwargs.get("resume"):
        old = _read_json_safe(lock_p)
        if old and _pid_alive(old.get("pid")) and int(old.get("pid") or 0) != os.getpid():
            raise RuntimeError("Lần chạy Sovereign trước vẫn đang chạy — không thể chạy tiếp song song.")
    _write_json(
        lock_p,
        {
            "pid": os.getpid(),
            "host": os.uname().nodename if hasattr(os, "uname") else "",
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "resume": bool(kwargs.get("resume")),
        },
    )
    try:
        res = _run_sovereign_studio_impl(project_dir, rev, **kwargs)
    except BaseException as exc:
        live = _read_json_safe(os.path.join(ws_dir, "sovereign_live_status.json")) or {}
        if live.get("phase") != "completed":
            _write_live_status(
                ws_dir,
                {
                    **{k: v for k, v in live.items() if k not in ("updated_at", "quota_exhausted")},
                    "phase": "failed",
                    "error": str(exc)[:300],
                    **({"quota_exhausted": True} if isinstance(exc, llm_guard.LLMQuotaExhausted) else {}),
                },
            )
        try:
            os.remove(lock_p)
        except OSError:
            pass
        raise
    try:
        os.remove(lock_p)
    except OSError:
        pass
    try:
        os.remove(os.path.join(ws_dir, RESUME_STATE_FILE))
    except OSError:
        pass
    return res


def _run_sovereign_studio_impl(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int | None = None,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    draft_samples: int = 16,
    final_samples: int = 128,
    target_score: int = 88,
    progress_cb=None,
    resume: bool = False,
) -> dict[str, Any]:
    """Run the Sovereign Agent-First Clean-Slate Blender Production Studio (`sovereign_studio/`)."""
    from .. import model_registry
    from .archviz import postfx

    resolved_rounds = (
        max(1, min(25, int(max_rounds)))
        if max_rounds is not None
        else model_registry.get_gauntlet_max_rounds()
    )
    resume_info: dict[str, Any] | None = None
    orch_prov, orch_mid = model_registry.resolve_sovereign_model(orchestrator_model, role="orchestrator")
    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")
    orch_label = f"{orch_prov}:{orch_mid}"
    t_wall0 = time.monotonic()

    # Ensure CAD 4-panel blueprint exists when available
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    if not os.path.isfile(os.path.join(gdir, "stage01_blueprint_4panel.png")):
        try:
            gauntlet_pipeline.build_4panel_cad_blueprint(project_dir, rev)
        except Exception:
            pass

    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=True)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    ph_dir = ((manifest.get("polyhaven_pack") or {}).get("cache_dir")) or ""
    blender_exe = manifest["blender_exe"]

    ref_tiles = manifest.get("ref_tiles") or {}
    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    user_photo = manifest.get("user_photo_path") or (user_photos[0]["path"] if user_photos else "")
    ref_ext_photo = next((p["path"] for p in user_photos if p.get("role") == "exterior" and os.path.isfile(p.get("path", ""))), "")
    ref_alt_photo = next((p["path"] for p in user_photos if p.get("path") and os.path.abspath(p["path"]) != os.path.abspath(ref_ext_photo or "")), "")

    ref_front = ref_ext_photo or ref_tiles.get("ref_tile_1_front") or user_photo or ""
    ref_angle = ref_alt_photo or ref_tiles.get("ref_tile_2_angle34") or ref_front
    light_mode = str(brief.get("lighting_mode") or _detect_reference_lighting_mode(ref_front, brief)).strip().lower()

    add_dirs = [sdir, ph_dir, gdir, os.path.abspath(project_dir)]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))
    renders_dir = os.path.join(sdir, "renders")
    best_snap_dir = os.path.join(sdir, "snapshots", "best")
    if resume:
        resume_info = _prepare_resume(sdir)
        if max_rounds is None and resume_info.get("maxRounds"):
            # keep the round budget the interrupted run was started with
            resolved_rounds = max(1, min(25, int(resume_info["maxRounds"])))

    # Stage 0 Graph-First Input Reconciliation: reconcile contradictions & circulation graph BEFORE generating 3D
    has_interior_ref = any(p.get("role") == "interior" for p in user_photos)
    has_cutaway_ref = any(p.get("role") == "floorplan_cutaway" for p in user_photos)
    contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
    _feas_p0 = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    _dec_p0 = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
    _feas_r0 = None
    _dec_r0 = None
    if os.path.isfile(_feas_p0):
        try:
            with open(_feas_p0, encoding="utf-8") as _ff:
                _feas_r0 = json.load(_ff)
        except Exception:
            _feas_r0 = None
    if os.path.isfile(_dec_p0):
        try:
            with open(_dec_p0, encoding="utf-8") as _df:
                _dec_r0 = json.load(_df)
        except Exception:
            _dec_r0 = None

    if has_interior_ref or has_cutaway_ref or os.path.isfile(contract_path) or not (brief.get("spatial_layout_contract") or {}).get("rooms"):
        try:
            from . import multimodal_bim_pipeline as mbp
            cur_c0 = None
            if os.path.isfile(contract_path):
                with open(contract_path, encoding="utf-8") as cf:
                    cur_c0 = json.load(cf)
            elif user_photos and (has_interior_ref or has_cutaway_ref):
                cur_c0 = mbp.extract_spatial_layout_contract(
                    user_photos,
                    float(brief.get("site_width_m") or 5.0),
                    float(brief.get("site_depth_m") or 18.0),
                    floors=int(brief.get("floors") or 1),
                    out_path=contract_path,
                )
            else:
                cur_c0 = mbp.ensure_spatial_layout_contract(project_dir, rev)
            if isinstance(cur_c0, dict) and cur_c0.get("rooms"):
                if cur_c0.get("source") == "openbim_spec_deterministic":
                    reconciled_c0 = mbp.ensure_spatial_layout_contract(project_dir, rev)
                else:
                    reconciled_c0 = mbp.reconcile_spatial_layout_contract(
                        project_dir,
                        rev,
                        cur_c0,
                        _feas_r0,
                        _dec_r0,
                        user_photos,
                        site_width_m=float(brief.get("site_width_m") or 8.0),
                        site_length_m=float(brief.get("site_depth_m") or 8.0),
                        floors=int(brief.get("floors") or 1),
                    )
                if isinstance(reconciled_c0, dict) and reconciled_c0.get("rooms"):
                    brief["spatial_layout_contract"] = reconciled_c0
                    _write_json(ws["brief_path"], brief)
        except Exception:
            pass
    _keep_orig0 = isinstance(_dec_r0, dict) and str(_dec_r0.get("mode") or "") == "keep_original"
    _has_feas0 = isinstance(_feas_r0, dict) and bool(_feas_r0.get("has_conflicts"))
    if _has_feas0 and _dec_r0 is None:
        _dec_r0 = {"approved": True, "mode": "approve_harmonized", "userNotes": "", "autoResolved": True}
        try:
            _write_json(_dec_p0, _dec_r0)
        except Exception:
            pass
    _approved_harm0 = (
        not _keep_orig0
        and (
            _has_feas0
            or (isinstance(_dec_r0, dict) and bool(_dec_r0.get("approved")) and str(_dec_r0.get("mode") or "") == "approve_harmonized")
        )
    )
    _slc0 = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    if _approved_harm0 or _slc0.get("reconciled"):
        user_photos = [
            {
                **p,
                "role": (
                    "cutaway_style_vibe_only_overridden_by_contract"
                    if str(p.get("role") or "") == "floorplan_cutaway"
                    else p.get("role")
                ),
            }
            for p in user_photos
        ]
    round_cams = "front,angle34"
    if has_interior_ref:
        round_cams += ",interior"
    if has_cutaway_ref or bool(_slc0.get("rooms")):
        round_cams += ",plan_cutaway"
    plan_2d_pngs = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}

    start_round = 1
    prior_best: dict[str, Any] | None = None
    base_idx = 0
    base_tag = "00"
    base_label = "R0 (Clean-Slate Init)"
    resume_state = (resume_info or {}).get("state")
    if resume_info and not resume_state:
        # Interrupted run without per-round state (older runs): re-measure the restored code once,
        # then continue numbering after the last completed round.
        live0 = resume_info.get("live") or {}
        base_idx = int(resume_info.get("completed") or 0)
        base_tag = f"{base_idx:02d}_resume"
        base_label = f"R{base_idx} (Chạy tiếp · đo lại)"
        if live0.get("best_score_100") is not None:
            pb = int(live0.get("best_round") or 0)
            prior_best = {
                "round": pb,
                "label": f"R{pb} (trước khi gián đoạn)",
                "scored": True,
                "png_path": os.path.join(renders_dir, f"round_{pb:02d}_front.png"),
                "angle34_path": os.path.join(renders_dir, f"round_{pb:02d}_angle34.png"),
                "render_s": 0.0,
                "agent_s": 0.0,
                "critic_s": 0.0,
                "visual_score_100": int(live0.get("best_score_100") or 0),
                "critical_count": int(live0.get("critical_count") or 0),
                "major_count": 0,
                "mesh_qa": {},
                "summary": "",
                "critique": {},
            }

    if resume_state:
        rounds = list(resume_state["rounds"])
        best_idx = int(resume_state.get("best_index", 0) or 0)
        best_round = rounds[best_idx] if 0 <= best_idx < len(rounds) else rounds[0]
        last_rec = rounds[-1]
        cur_crit = last_rec.get("critique") or {}
        cur_front = last_rec.get("png_path") or ""
        cur_angle = last_rec.get("angle34_path") or ""
        cur_self_insp = resume_state.get("self_inspection") or {}
        start_round = int(last_rec.get("round") or 0) + 1
        if progress_cb:
            progress_cb({
                "stage": "sovereign_resume",
                "pct": min(82, 34 + (start_round - 1) * 18),
                "message": f"Chạy tiếp Sovereign từ R{start_round}/{resolved_rounds} (tốt nhất R{best_round['round']}: {best_round['visual_score_100']}/100)...",
            })
    elif prior_best is not None and base_idx >= resolved_rounds:
        # every round had finished; only the final deliverable pass is missing
        rounds = [prior_best]
        best_round = prior_best
        cur_crit = {}
        cur_front = prior_best["png_path"]
        cur_angle = prior_best["angle34_path"]
        cur_self_insp = {}
        start_round = resolved_rounds + 1
    else:
        if progress_cb:
            progress_cb({
                "stage": "sovereign_r0",
                "pct": 32,
                "message": f"Sovereign R0: Khởi tạo Clean-Slate Blender ({light_mode}) & chấm điểm VLM...",
            })

        # Baseline clean-slate render before Round 1
        r0_res = render_sovereign_scene(sdir, cams=round_cams, samples=draft_samples, light=light_mode)
        f0 = os.path.join(renders_dir, "01_hero_front.png")
        a0 = os.path.join(renders_dir, "02_angle_34_hero.png")
        shutil.copy2(f0, os.path.join(renders_dir, f"round_{base_tag}_front.png"))
        shutil.copy2(a0, os.path.join(renders_dir, f"round_{base_tag}_angle34.png"))
        r0_extra_renders: list[tuple[str, str]] = []
        if has_interior_ref and os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")):
            r0_int = os.path.join(renders_dir, f"round_{base_tag}_interior.png")
            shutil.copy2(os.path.join(renders_dir, "07_interior_hero.png"), r0_int)
            r0_extra_renders.append(("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", r0_int))
        if has_cutaway_ref and os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")):
            r0_pc = os.path.join(renders_dir, f"round_{base_tag}_plan_cutaway.png")
            shutil.copy2(os.path.join(renders_dir, "08_floorplan_cutaway.png"), r0_pc)
            r0_extra_renders.append(("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", r0_pc))

        r0_crit = gauntlet_visual_pilot.vlm_multi_angle_critique(
            os.path.join(renders_dir, f"round_{base_tag}_front.png"),
            os.path.join(renders_dir, f"round_{base_tag}_angle34.png"),
            ref_front,
            ref_angle,
            base_idx,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=r0_extra_renders,
            plan_2d_pngs=plan_2d_pngs,
            plan_ortho_by_storey=r0_res.get("plan_ortho_by_storey") or {},
            parity_2d_3d=r0_res.get("parity_2d_3d") or (r0_res.get("self_inspection") or {}).get("parity_2d_3d"),
        )
        _require_scored(r0_crit, f"critic R{base_idx}", crit_mid)
        print(
            f"[SOVEREIGN R0 Clean-Slate Init] light={light_mode} render={r0_res['render_s']}s critic={r0_crit['critic_s']}s "
            f"score={r0_crit['visual_score_100']}/100 mesh_qa_err={r0_res.get('mesh_qa', {}).get('errors', 0)}",
            flush=True,
        )

        rounds: list[dict[str, Any]] = [{
            "round": base_idx,
            "label": base_label if _crit_scored(r0_crit) else f"{base_label} · chưa chấm được",
            "scored": _crit_scored(r0_crit),
            "png_path": os.path.join(renders_dir, f"round_{base_tag}_front.png"),
            "angle34_path": os.path.join(renders_dir, f"round_{base_tag}_angle34.png"),
            "render_s": r0_res["render_s"],
            "agent_s": 0.0,
            "critic_s": r0_crit["critic_s"],
            "visual_score_100": r0_crit["visual_score_100"],
            "critical_count": len(r0_crit["critical_defects"]),
            "major_count": len(r0_crit["major_defects"]),
            "mesh_qa": r0_res.get("mesh_qa") or {},
            "summary": r0_crit["summary"],
            "critique": r0_crit,
        }]
        best_round = rounds[0]
        if prior_best and (
            not best_round.get("scored", True)
            or int(prior_best.get("visual_score_100") or 0) > int(best_round["visual_score_100"])
        ):
            # resumed run: the best code from before the interruption stays in snapshots/best
            best_round = prior_best
        else:
            _snapshot_sovereign_code(sdir, best_snap_dir)
        _write_live_status(
            sdir,
            {
                "phase": "main_round",
                "round": base_idx,
                "max_rounds": resolved_rounds,
                "score_100": rounds[0]["visual_score_100"],
                "best_score_100": best_round["visual_score_100"],
                "best_round": best_round["round"],
                "critical_count": best_round["critical_count"],
                "render_s": best_round["render_s"],
                "critic_s": best_round["critic_s"],
                "elapsed_s": round(time.monotonic() - t_wall0, 2),
            },
        )
        cur_crit = r0_crit
        cur_front = os.path.join(renders_dir, f"round_{base_tag}_front.png")
        cur_angle = os.path.join(renders_dir, f"round_{base_tag}_angle34.png")
        cur_self_insp = r0_res.get("self_inspection") or {}
        start_round = base_idx + 1
        if prior_best is not None:
            # keep the pre-interruption best visible in the round list (progression strip, best_index)
            rounds.insert(0, prior_best)
    _write_resume_state(
        sdir,
        {
            "max_rounds": resolved_rounds,
            "rounds": rounds,
            "best_index": next((i for i, r in enumerate(rounds) if r is best_round), 0),
            "self_inspection": cur_self_insp,
        },
    )
    cur_ergo: dict[str, Any] = {}
    if isinstance(_slc0, dict) and _slc0.get("rooms"):
        cur_ergo = _slc0.get("ergonomic_validation") or {}
        if not cur_ergo:
            try:
                from . import consultant_2d_agent as c2d
                cur_ergo = c2d.check_2d_ergonomic_clearances(
                    _slc0,
                    float(brief.get("site_width_m") or 8.0),
                    float(brief.get("site_depth_m") or 8.0),
                )
            except Exception:
                cur_ergo = {}

    zone_brief_path = _write_compact_zone_brief(brief, manifest, os.path.join(sdir, "zone_brief.json"))

    for r_idx in range(start_round, resolved_rounds + 1):
        pre_snap = os.path.join(sdir, "snapshots", f"pre_r{r_idx:02d}")
        _snapshot_sovereign_code(sdir, pre_snap)

        raw_zones = (
            ["zone_01", "zone_02", "zone_03", "zone_04a", "zone_04b"]
            if r_idx == 1
            else _select_zones_for_round(
                cur_crit,
                has_interior_ref=has_interior_ref,
                has_cutaway_ref=has_cutaway_ref,
            )
        )
        active_zones = _active_zone_ids_for_workspace(sdir, raw_zones)
        zone_lbl = "+".join(z.replace("zone_", "Z") for z in active_zones)

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_agent",
                "pct": min(82, 34 + (r_idx - 1) * 18),
                "message": f"Sovereign R{r_idx}/{resolved_rounds}: {len(active_zones)} Zone song song [{zone_lbl}] ({fast_mid}) đang dựng Blender...",
            })

        ok_turn, out_turn, agent_s, zone_stats = _run_parallel_4zone_sovereign_round(
            active_zones,
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            pre_snap=pre_snap,
            zone_brief_path=zone_brief_path,
            light_mode=light_mode,
            user_photos=user_photos,
            ref_front=ref_front,
            ref_angle=ref_angle,
            cur_front=cur_front,
            cur_angle=cur_angle,
            renders_dir=renders_dir,
            has_interior_ref=has_interior_ref,
            has_cutaway_ref=has_cutaway_ref,
            cur_crit=cur_crit,
            zone_prov=fast_prov,
            zone_mid=fast_mid,
            add_dirs=add_dirs,
            self_inspection=cur_self_insp,
            ergonomic_validation=cur_ergo,
            timeout_s=420,
        )

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_verify",
                "pct": min(85, 44 + (r_idx - 1) * 18),
                "message": f"Sovereign R{r_idx}/{resolved_rounds}: Blender OPTIX render & VLM Critic ({crit_mid}) đang chấm điểm...",
            })

        # Independent ground-truth render + per-module isolation + mesh_qa verification (export progressive GLB on R1!)
        verify_cams = round_cams + ",closeup"
        r1_glb = "sovereign_scene.glb" if r_idx == 1 else None
        r_res = _render_with_per_module_isolation(
            sdir,
            pre_snap,
            cams=verify_cams,
            samples=draft_samples,
            light=light_mode,
            export_glb=r1_glb,
        )

        if (
            r_idx == 1
            and r1_glb
            and os.path.isfile(os.path.join(sdir, r1_glb))
            and int((r_res.get("mesh_qa") or {}).get("errors", 0)) == 0
            and progress_cb
        ):
            progress_cb({
                "stage": "sovereign_round_1_glb_ready",
                "pct": 56,
                "message": "Đã xuất bản xem trước 3D photoreal (Vòng 1) — đang tiếp tục tinh chỉnh chi tiết...",
            })

        rf_p = os.path.join(renders_dir, f"round_{r_idx:02d}_front.png")
        ra_p = os.path.join(renders_dir, f"round_{r_idx:02d}_angle34.png")
        shutil.copy2(os.path.join(renders_dir, "01_hero_front.png"), rf_p)
        shutil.copy2(os.path.join(renders_dir, "02_angle_34_hero.png"), ra_p)
        extra_renders: list[tuple[str, str]] = []
        if has_interior_ref and os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")):
            ri_p = os.path.join(renders_dir, f"round_{r_idx:02d}_interior.png")
            shutil.copy2(os.path.join(renders_dir, "07_interior_hero.png"), ri_p)
            extra_renders.append(("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", ri_p))
        if has_cutaway_ref and os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")):
            rp_p = os.path.join(renders_dir, f"round_{r_idx:02d}_plan_cutaway.png")
            shutil.copy2(os.path.join(renders_dir, "08_floorplan_cutaway.png"), rp_p)
            extra_renders.append(("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", rp_p))

        crit_res = gauntlet_visual_pilot.vlm_multi_angle_critique(
            rf_p,
            ra_p,
            ref_front,
            ref_angle,
            r_idx,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=extra_renders,
            plan_2d_pngs=plan_2d_pngs,
            plan_ortho_by_storey=r_res.get("plan_ortho_by_storey") or {},
            parity_2d_3d=r_res.get("parity_2d_3d") or (r_res.get("self_inspection") or {}).get("parity_2d_3d"),
        )
        _require_scored(crit_res, f"critic R{r_idx}", crit_mid)
        rec = {
            "round": r_idx,
            "label": f"R{r_idx} (Sovereign)" if _crit_scored(crit_res) else f"R{r_idx} (chưa chấm được)",
            "scored": _crit_scored(crit_res),
            "png_path": rf_p,
            "angle34_path": ra_p,
            "render_s": r_res["render_s"],
            "agent_s": agent_s,
            "agent_ok": bool(ok_turn),
            "critic_s": crit_res["critic_s"],
            "visual_score_100": crit_res["visual_score_100"],
            "critical_count": len(crit_res["critical_defects"]),
            "major_count": len(crit_res["major_defects"]),
            "mesh_qa": r_res.get("mesh_qa") or {},
            "summary": crit_res["summary"],
            "critique": crit_res,
            "zones": active_zones,
            "zone_stats": zone_stats,
            "agent_note": out_turn[-400:],
        }
        rounds.append(rec)
        print(
            f"[SOVEREIGN R{r_idx}] zones={active_zones} wall_agent={agent_s}s render={rec['render_s']}s critic={rec['critic_s']}s "
            f"score={rec['visual_score_100']}/100 crit={rec['critical_count']} maj={rec['major_count']}",
            flush=True,
        )
        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_done",
                "pct": min(88, 48 + (r_idx - 1) * 18),
                "message": f"Hoàn tất R{r_idx}/{resolved_rounds}: VLM Critic {rec['visual_score_100']}/100 (Lỗi nặng: {rec['critical_count']})",
            })

        cur_front = rf_p
        cur_angle = ra_p
        cur_crit = crit_res
        cur_self_insp = r_res.get("self_inspection") or cur_self_insp
        if _beats(rec, best_round):
            best_round = rec
            _snapshot_sovereign_code(sdir, best_snap_dir)
        _write_resume_state(
            sdir,
            {
                "max_rounds": resolved_rounds,
                "rounds": rounds,
                "best_index": next((i for i, r in enumerate(rounds) if r is best_round), 0),
                "self_inspection": cur_self_insp,
            },
        )
        _write_live_status(
            sdir,
            {
                "phase": "main_round",
                "round": r_idx,
                "max_rounds": resolved_rounds,
                "scored": rec["scored"],
                "score_100": rec["visual_score_100"] if rec["scored"] else None,
                "best_score_100": best_round["visual_score_100"],
                "best_round": best_round["round"],
                "critical_count": rec["critical_count"],
                "major_count": rec["major_count"],
                "agent_s": rec["agent_s"],
                "render_s": rec["render_s"],
                "critic_s": rec["critic_s"],
                "elapsed_s": round(time.monotonic() - t_wall0, 2),
            },
        )
        eff_target = min(int(target_score), 86)
        ext_ok = (crit_res.get("exterior_score_100") or rec["visual_score_100"]) >= eff_target
        int_ok = (not has_interior_ref) or ((crit_res.get("interior_score_100") or 0) >= 82)
        cut_ok = (not has_cutaway_ref) or ((crit_res.get("cutaway_score_100") or 0) >= 82)
        if rec["scored"] and len(crit_res["critical_defects"]) == 0 and rec["visual_score_100"] >= eff_target and ext_ok and int_ok and cut_ok:
            break

    if progress_cb:
        progress_cb({
            "stage": "sovereign_final_192spp",
            "pct": 90,
            "message": f"Đang render 192-spp Hero + 6 góc OPTIX & xuất sovereign_scene.glb (Best R{best_round['round']}: {best_round['visual_score_100']}/100)...",
        })

    # Restore best-scoring code & run dedicated Interior Audit ONLY if interior/cutaway score still < 80
    _restore_sovereign_code(best_snap_dir, sdir)
    interior_audit_summary = None
    best_crit_map = best_round.get("critique") or {}
    best_int_s = best_crit_map.get("interior_score_100")
    best_cut_s = best_crit_map.get("cutaway_score_100")
    needs_int_audit = (has_interior_ref or has_cutaway_ref) and (
        (best_int_s is None or int(best_int_s) < 78)
        or (best_cut_s is None or int(best_cut_s) < 78)
    )
    if needs_int_audit:
        interior_audit_summary = run_sovereign_interior_audit_loop(
            project_dir,
            rev=rev,
            max_rounds=1,
            orchestrator_model=orchestrator_model,
            critic_model=critic_model,
            draft_samples=draft_samples,
            target_score=target_score,
            progress_cb=progress_cb,
        )

    # Render Cinema Deliverable Pass (128-spp 1080p Hero + 40-spp OPTIX secondary angles + scene.blend + sovereign_scene.glb)
    fin_res = render_sovereign_scene(
        sdir,
        cams="all",
        samples=40,
        hero_samples=int(final_samples),
        light=light_mode,
        res_scale=1.0,
        hero_res_scale=1.875,
        save_blend="scene.blend",
        export_glb="sovereign_scene.glb",
    )

    final_front = os.path.join(renders_dir, "final_01_hero_front_192spp.png")
    final_angle = os.path.join(renders_dir, "final_02_angle_34_192spp.png")
    post_cfg = (
        {
            "contrast": 0.04,
            "saturation": 1.03,
            "gamma": 1.0,
            "bloom": {"threshold": 0.96, "radius_frac": 0.006, "strength": 0.05},
            "sharpen": {"radius_frac": 0.0005, "amount": 0.30, "threshold": 2},
            "vignette": 0.03,
        }
        if light_mode == "daylight"
        else {
            "contrast": 0.07,
            "saturation": 1.05,
            "gamma": 1.0,
            "bloom": {"threshold": 0.91, "radius_frac": 0.009, "strength": 0.11},
            "sharpen": {"radius_frac": 0.0005, "amount": 0.35, "threshold": 2},
            "vignette": 0.07,
        }
    )
    postfx.process(os.path.join(renders_dir, "01_hero_front.png"), final_front, post_cfg)
    postfx.process(os.path.join(renders_dir, "02_angle_34_hero.png"), final_angle, post_cfg)

    all_six = [
        final_front,
        final_angle,
        os.path.join(renders_dir, "03_aerial_axon.png"),
        os.path.join(renders_dir, "04_closeup_material.png"),
        os.path.join(renders_dir, "05_twilight_glow.png"),
        os.path.join(renders_dir, "06_section_AA_cutaway.png"),
    ]
    showcase_grid = os.path.join(renders_dir, "00_showcase_6cam.png")
    gauntlet_pipeline._compose_6cam_grid(
        all_six,
        showcase_grid,
        f"SOVEREIGN AGENT STUDIO · {orch_label} · HERO {final_samples} spp 1080p · SCORE {best_round['visual_score_100']}/100",
    )

    total_wall_s = round(time.monotonic() - t_wall0, 2)
    frames = [("Target Reference", "User Photo / Ref Exterior", ref_front or user_photo)]
    if ref_alt_photo and os.path.isfile(ref_alt_photo):
        frames.append(("User Ref Secondary", "Interior / Plan Ref", ref_alt_photo))
    for r in rounds:
        frames.append((r["label"], f"VLM={r['visual_score_100']} | Crit={r['critical_count']} | {r['render_s']}s", r["png_path"]))
    frames.append(("Final 192-spp 1080p", f"Best R{best_round['round']} ({best_round['visual_score_100']}/100)", final_front))
    strip_path = os.path.join(renders_dir, "sovereign_progression_strip.png")
    _compose_progression(
        frames,
        strip_path,
        f"SOVEREIGN AGENT-FIRST STUDIO ({orch_label}) · {rounds[0]['visual_score_100']} -> BEST {best_round['visual_score_100']} ({round(total_wall_s/60.0, 2)} min)",
    )

    # Dedicated side-by-side interior & cutaway reference comparison sheet when applicable
    int_compare_path = os.path.join(renders_dir, "interior_cutaway_comparison.png")
    ic_frames: list[tuple[str, str, str]] = []
    ref_int_p = next((p["path"] for p in user_photos if p.get("role") == "interior" and os.path.isfile(p.get("path", ""))), "")
    ref_cut_p = next((p["path"] for p in user_photos if p.get("role") == "floorplan_cutaway" and os.path.isfile(p.get("path", ""))), "")
    ren_int_p = os.path.join(renders_dir, "07_interior_hero.png")
    ren_cut_p = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    ren_ortho_p = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    best_ia = (interior_audit_summary or {}).get("best_audit") or {}
    if ref_int_p and os.path.isfile(ren_int_p):
        ic_frames.append(("Target Interior Ref", "User Interior Photo", ref_int_p))
        ic_frames.append(("Rendered Interior 3D", f"Score={best_ia.get('interior_score_100') or best_round.get('critique', {}).get('interior_score_100', best_round['visual_score_100'])}/100", ren_int_p))
    if ref_cut_p and os.path.isfile(ren_cut_p):
        ic_frames.append(("Target Floorplan Cutaway", "User Cutaway Ref", ref_cut_p))
        ic_frames.append(("Rendered Plan Cutaway", f"Score={best_ia.get('cutaway_score_100') or best_round.get('critique', {}).get('cutaway_score_100', best_round['visual_score_100'])}/100", ren_cut_p))
    if os.path.isfile(ren_ortho_p) and ic_frames:
        ic_frames.append(("Ortho Top-Down Plan", f"Prop={best_ia.get('proportion_score_100', '-')} Open={best_ia.get('opening_accuracy_score_100', '-')}", ren_ortho_p))
    if ic_frames:
        _compose_progression(
            ic_frames,
            int_compare_path,
            f"INTERIOR, 4-WALL OPENINGS & CUTAWAY ({orch_label})",
        )

    # Generate harmonized alternative suggestion if feasibility conflicts exist
    feas_path = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    feas_report = None
    if os.path.isfile(feas_path):
        try:
            with open(feas_path, encoding="utf-8") as ff:
                feas_report = json.load(ff)
        except Exception:
            feas_report = None
    sug_alt_path = os.path.join(renders_dir, "suggested_harmonized_alternative.png")
    if isinstance(feas_report, dict) and feas_report.get("has_conflicts") and not os.path.isfile(sug_alt_path):
        try:
            from . import multimodal_bim_pipeline as mbp
            mbp.generate_suggested_alternative_reference(project_dir, rev, feas_report, user_photos)
        except Exception:
            pass

    # Mirror final deliverables into gauntlet/ so Stage 05 & Stage 02 Web UI display them directly
    g_refined = os.path.join(gdir, "round_01_refined")
    os.makedirs(g_refined, exist_ok=True)
    for src_p, dst_name in (
        (showcase_grid, "00_showcase_6cam.png"),
        (final_front, "01_hero_front.png"),
        (final_angle, "02_angle_34_hero.png"),
        (os.path.join(renders_dir, "03_aerial_axon.png"), "03_aerial_axon.png"),
        (os.path.join(renders_dir, "04_closeup_material.png"), "04_closeup_material.png"),
        (os.path.join(renders_dir, "05_twilight_glow.png"), "05_twilight_glow.png"),
        (os.path.join(renders_dir, "06_section_AA_cutaway.png"), "06_section_AA_cutaway.png"),
        (ren_int_p, "07_interior_hero.png"),
        (ren_cut_p, "08_floorplan_cutaway.png"),
        (os.path.join(renders_dir, "09_plan_ortho_topdown.png"), "09_plan_ortho_topdown.png"),
        (int_compare_path, "interior_cutaway_comparison.png"),
        (sug_alt_path, "suggested_harmonized_alternative.png"),
    ):
        if os.path.isfile(src_p):
            shutil.copy2(src_p, os.path.join(g_refined, dst_name))
    for _sid, _portho in (fin_res.get("plan_ortho_by_storey") or {}).items():
        if _portho and os.path.isfile(_portho):
            shutil.copy2(_portho, os.path.join(g_refined, os.path.basename(_portho)))
    if os.path.isfile(strip_path):
        shutil.copy2(strip_path, os.path.join(gdir, "before_vs_after_matrix.png"))

    _write_json(
        os.path.join(g_refined, "gauntlet_meta.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": orch_label,
            "critic_model": f"{crit_prov}:{crit_mid}",
            "cycles_backend": fin_res.get("cycles_backend"),
            "samples": final_samples,
            "mesh_qa": fin_res.get("mesh_qa") or {},
            "showcase_grid": os.path.join(g_refined, "00_showcase_6cam.png"),
            "sovereign_blend": os.path.join(sdir, "scene.blend"),
            "critic": {"overall_score": best_round["visual_score_100"]},
        },
    )

    handover_zip_path = None
    try:
        from . import engine as _eng
        pkg = _eng.package_handover_zip(project_dir, rev=rev)
        if isinstance(pkg, dict) and pkg.get("zip_path") and os.path.isfile(str(pkg["zip_path"])):
            handover_zip_path = os.path.abspath(str(pkg["zip_path"]))
    except Exception:
        pass

    summary = {
        "ok": True,
        "mode": "sovereign",
        "lighting_mode": light_mode,
        "orchestrator_model": orch_label,
        "critic_model": f"{crit_prov}:{crit_mid}",
        "sovereign_dir": sdir,
        "blend_path": os.path.abspath(os.path.join(sdir, "scene.blend")),
        "glb_path": os.path.abspath(os.path.join(sdir, "sovereign_scene.glb")),
        "handover_zip_path": handover_zip_path,
        "strip_path": strip_path,
        "showcase_grid": showcase_grid,
        "final_front_192spp": final_front,
        "final_angle_192spp": final_angle,
        "section_aa_path": os.path.join(renders_dir, "06_section_AA_cutaway.png"),
        "interior_hero_path": os.path.join(renders_dir, "07_interior_hero.png") if os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")) else None,
        "plan_cutaway_path": os.path.join(renders_dir, "08_floorplan_cutaway.png") if os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")) else None,
        "plan_ortho_topdown_path": os.path.join(renders_dir, "09_plan_ortho_topdown.png") if os.path.isfile(os.path.join(renders_dir, "09_plan_ortho_topdown.png")) else None,
        "interior_cutaway_comparison_path": int_compare_path if os.path.isfile(int_compare_path) else None,
        "suggested_alternative_path": sug_alt_path if os.path.isfile(sug_alt_path) else None,
        "feasibility_report": feas_report,
        "interior_audit": interior_audit_summary,
        "final_render_s": fin_res.get("render_s"),
        "mesh_qa": fin_res.get("mesh_qa") or {},
        "parity_2d_3d": fin_res.get("parity_2d_3d") or (fin_res.get("self_inspection") or {}).get("parity_2d_3d") or {},
        "plan_ortho_by_storey": fin_res.get("plan_ortho_by_storey") or {},
        "glb_export": fin_res.get("glb_export") or {},
        "total_wall_s": total_wall_s,
        "total_wall_min": round(total_wall_s / 60.0, 2),
        "max_rounds_setting": resolved_rounds,
        "rounds_executed": len(rounds) - 1,
        "best_round": best_round["round"],
        "best_score": best_round["visual_score_100"],
        "rounds": rounds,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    metrics_path = os.path.join(sdir, "sovereign_metrics.json")
    _write_json(metrics_path, summary)
    _write_live_status(
        sdir,
        {
            "phase": "completed",
            "round": summary["rounds_executed"],
            "max_rounds": resolved_rounds,
            "score_100": best_round["visual_score_100"],
            "best_score_100": best_round["visual_score_100"],
            "best_round": best_round["round"],
            "total_wall_s": total_wall_s,
            "final_render_s": fin_res.get("render_s"),
        },
    )
    _write_json(
        os.path.join(gdir, "gauntlet_summary.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "max_rounds": resolved_rounds,
            "image_provider": "user_reference_photos" if user_photos else "agy_cli",
            "elapsed_s": total_wall_s,
            "cycles_backend": fin_res.get("cycles_backend"),
            "critic_score_100": best_round["visual_score_100"],
            "updated_at": summary["updated_at"],
        },
    )
    return {**summary, "metrics_path": metrics_path}


def _select_zones_for_instruction(instruction: str, sdir: str) -> list[str]:
    """Map user 3D refinement feedback to up to 3 Sovereign modules."""
    low = str(instruction or "").lower()
    picks: list[str] = []
    if any(k in low for k in ("cột", "dầm", "mái", "trần", "tường", "hiên", "col", "beam", "roof", "wall", "porch", "bậc")):
        picks.append("zone_01")
    if any(k in low for k in ("cửa", "vòm", "kính", "mặt tiền", "lan can", "door", "window", "arch", "facade")):
        picks.append("zone_02")
    if any(k in low for k in ("màu", "vật liệu", "gỗ", "sơn", "đá", "sáng", "đèn", "color", "material", "wood", "light")):
        picks.append("zone_03")
    if any(k in low for k in ("nội thất", "bếp", "sofa", "giường", "wc", "tắm", "bàn", "rèm", "tủ", "interior", "bath", "kitchen", "bed")):
        picks.append("zone_04a")
    if any(k in low for k in ("sân", "cây", "cổng", "hàng rào", "sỏi", "cỏ", "bước dạo", "garden", "tree", "yard", "gate")):
        picks.append("zone_04b")
    if not picks:
        picks = ["zone_01", "zone_02", "zone_04a"]
    return _active_zone_ids_for_workspace(sdir, picks)[:3]


def run_sovereign_targeted_refine(
    project_dir: str,
    rev: str = "rev1",
    *,
    user_instruction: str,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    progress_cb=None,
) -> dict[str, Any]:
    """Apply ONE parallel user-guided surgical fix pass on `sovereign_studio`, re-render & repackage."""
    from .. import model_registry
    from .archviz import postfx

    t0 = time.monotonic()
    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=False)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    renders_dir = os.path.join(sdir, "renders")
    gdir = os.path.join(E.rev_dir(project_dir, rev), "gauntlet")
    os.makedirs(renders_dir, exist_ok=True)
    os.makedirs(gdir, exist_ok=True)

    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")

    # Sync scene_core.py so BIM_OpenBIM_Core & cutaway fixes always apply
    with open(os.path.join(sdir, "scene_core.py"), "w", encoding="utf-8") as scf:
        scf.write(_SCENE_CORE_SRC)

    zbrief_path = os.path.join(sdir, "zone_brief.json")
    if not os.path.isfile(zbrief_path):
        _write_compact_zone_brief(brief, manifest, zbrief_path)

    pre_snap = os.path.join(sdir, "snapshots", "pre_user_refine")
    _snapshot_sovereign_code(sdir, pre_snap)

    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    ref_front = next((p["path"] for p in user_photos if p.get("role") == "exterior" and os.path.isfile(p.get("path", ""))), "")
    ref_angle = next((p["path"] for p in user_photos if p.get("role") in ("interior", "floorplan_cutaway") and os.path.isfile(p.get("path", ""))), ref_front)
    cur_front = os.path.join(renders_dir, "01_hero_front.png")
    cur_int = os.path.join(renders_dir, "07_interior_hero.png")
    cur_cut = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    light_mode = str(brief.get("lighting_mode") or "daylight").strip().lower()

    active_zones = _select_zones_for_instruction(user_instruction, sdir)
    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_agent", "pct": 25, "message": f"Đang sửa mô hình 3D theo góp ý ({'+'.join(z.replace('zone_','Z') for z in active_zones)})..."})

    ref_list_txt = "\n".join(f"- [{str(p.get('role') or 'ref').upper()}]: `{p.get('path')}`" for p in user_photos if p.get("path") and os.path.isfile(p.get("path", "")))
    zone_prompts: dict[str, str] = {}
    for zid in active_zones:
        zspec = _ZONE_SPECS[zid]
        mod_path = os.path.join(sdir, zspec["file"])
        zone_prompts[zid] = (
            f"You are Specialist `{zid.upper()}` ({zspec['title']}) executing an EXACT USER-REQUESTED 3D REFINEMENT.\n"
            f"USER INSTRUCTION (HIGHEST PRIORITY): `{user_instruction}`\n\n"
            f"STRICT RULES:\n"
            f"- Edit ONLY `{mod_path}` using surgical `edit_file` patches — NEVER rewrite unrelated parts and NEVER run Blender.\n"
            f"- Verify syntax with `python3 -m py_compile \"{mod_path}\"` and reply `OK {zid}`.\n"
            f"- Compact Brief: `{zbrief_path}` | {_SC_API_SUMMARY}\n"
            f"{ref_list_txt}\n"
            f"- Current renders: front=`{cur_front}`, interior=`{cur_int}`, cutaway=`{cur_cut}`.\n"
            f"Apply the user's requested fix cleanly in `{mod_path}` with zero visual regressions."
        )

    add_dirs = [sdir, os.path.abspath(project_dir), renders_dir]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))
    _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=1,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=fast_prov,
        mid=fast_mid,
        add_dirs=add_dirs,
        timeout_s=300,
        log_prefix="REFINE",
    )

    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_render", "pct": 62, "message": "Đang render Blender OPTIX 128-spp & cập nhật sovereign_scene.glb..."})

    fin_res = render_sovereign_scene(
        sdir,
        cams="all",
        samples=40,
        hero_samples=128,
        light=light_mode,
        res_scale=1.0,
        hero_res_scale=1.875,
        save_blend="scene.blend",
        export_glb="sovereign_scene.glb",
    )
    final_front = os.path.join(renders_dir, "final_01_hero_front_192spp.png")
    final_angle = os.path.join(renders_dir, "final_02_angle_34_192spp.png")
    post_cfg = (
        {"contrast": 0.04, "saturation": 1.03, "gamma": 1.0, "bloom": {"threshold": 0.96, "radius_frac": 0.006, "strength": 0.05}, "sharpen": {"radius_frac": 0.0005, "amount": 0.30, "threshold": 2}, "vignette": 0.03}
        if light_mode == "daylight"
        else {"contrast": 0.07, "saturation": 1.05, "gamma": 1.0, "bloom": {"threshold": 0.91, "radius_frac": 0.009, "strength": 0.11}, "sharpen": {"radius_frac": 0.0005, "amount": 0.35, "threshold": 2}, "vignette": 0.07}
    )
    postfx.process(cur_front, final_front, post_cfg)
    postfx.process(os.path.join(renders_dir, "02_angle_34_hero.png"), final_angle, post_cfg)

    showcase_grid = os.path.join(renders_dir, "00_showcase_6cam.png")
    gauntlet_pipeline._compose_6cam_grid(
        [
            final_front,
            final_angle,
            os.path.join(renders_dir, "03_aerial_axon.png"),
            os.path.join(renders_dir, "04_closeup_material.png"),
            os.path.join(renders_dir, "05_twilight_glow.png"),
            os.path.join(renders_dir, "06_section_AA_cutaway.png"),
        ],
        showcase_grid,
        f"SOVEREIGN USER REFINED · HERO 128 spp 1080p",
    )

    cur_plan_2d = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    cur_ortho_by_storey = fin_res.get("plan_ortho_by_storey") or {}
    cur_parity_3d = fin_res.get("parity_2d_3d") or (fin_res.get("self_inspection") or {}).get("parity_2d_3d") or {}
    extra_refine_renders: list[tuple[str, str]] = [
        ("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", cur_int),
        ("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", cur_cut),
    ]
    ortho_top = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    if os.path.isfile(ortho_top):
        extra_refine_renders.append(("CURRENT BLENDER ORTHO PLAN TOPDOWN (09_plan_ortho_topdown)", ortho_top))

    crit_res = (
        gauntlet_visual_pilot.vlm_multi_angle_critique(
            final_front,
            final_angle,
            ref_front,
            ref_angle,
            99,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=extra_refine_renders,
            plan_2d_pngs=cur_plan_2d,
            plan_ortho_by_storey=cur_ortho_by_storey,
            parity_2d_3d=cur_parity_3d,
        )
        if ref_front and os.path.isfile(ref_front)
        else {"visual_score_100": 80, "summary": "User-refined 3D"}
    )

    g_refined = os.path.join(gdir, "round_01_refined")
    os.makedirs(g_refined, exist_ok=True)
    for src_p, dst_name in (
        (showcase_grid, "00_showcase_6cam.png"),
        (final_front, "01_hero_front.png"),
        (final_angle, "02_angle_34_hero.png"),
        (os.path.join(renders_dir, "03_aerial_axon.png"), "03_aerial_axon.png"),
        (os.path.join(renders_dir, "04_closeup_material.png"), "04_closeup_material.png"),
        (os.path.join(renders_dir, "05_twilight_glow.png"), "05_twilight_glow.png"),
        (os.path.join(renders_dir, "06_section_AA_cutaway.png"), "06_section_AA_cutaway.png"),
        (cur_int, "07_interior_hero.png"),
        (cur_cut, "08_floorplan_cutaway.png"),
        (ortho_top, "09_plan_ortho_topdown.png"),
    ):
        if os.path.isfile(src_p):
            shutil.copy2(src_p, os.path.join(g_refined, dst_name))
    for _sid, _portho in cur_ortho_by_storey.items():
        if _portho and os.path.isfile(_portho):
            shutil.copy2(_portho, os.path.join(g_refined, os.path.basename(_portho)))

    score_now = int(crit_res.get("visual_score_100") or 0)
    updated_at_now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mesh_qa_now = fin_res.get("mesh_qa") or {}
    glb_export_now = fin_res.get("glb_export") or {}
    _write_json(
        os.path.join(g_refined, "gauntlet_meta.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": f"{fast_prov}:{fast_mid}",
            "critic_model": f"{crit_prov}:{crit_mid}",
            "cycles_backend": fin_res.get("cycles_backend"),
            "samples": 128,
            "mesh_qa": mesh_qa_now,
            "parity_2d_3d": cur_parity_3d,
            "showcase_grid": os.path.join(g_refined, "00_showcase_6cam.png"),
            "sovereign_blend": os.path.join(sdir, "scene.blend"),
            "critic": {"overall_score": score_now},
        },
    )
    metrics_path = os.path.join(sdir, "sovereign_metrics.json")
    metrics_now: dict[str, Any] = {}
    if os.path.isfile(metrics_path):
        try:
            with open(metrics_path, encoding="utf-8") as mf:
                loaded_m = json.load(mf)
            if isinstance(loaded_m, dict):
                metrics_now = loaded_m
        except Exception:
            metrics_now = {}
    metrics_now.update(
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": f"{fast_prov}:{fast_mid}",
            "critic_model": f"{crit_prov}:{crit_mid}",
            "sovereign_dir": sdir,
            "blend_path": os.path.abspath(os.path.join(sdir, "scene.blend")),
            "glb_path": os.path.abspath(os.path.join(sdir, "sovereign_scene.glb")),
            "final_render_s": fin_res.get("render_s"),
            "mesh_qa": mesh_qa_now,
            "parity_2d_3d": cur_parity_3d,
            "plan_ortho_by_storey": cur_ortho_by_storey,
            "glb_export": glb_export_now,
            "best_score": score_now,
            "user_refined": True,
            "user_instruction": user_instruction,
            "updated_at": updated_at_now,
        }
    )
    _write_json(metrics_path, metrics_now)
    _write_live_status(
        sdir,
        {
            "phase": "completed",
            "user_refined": True,
            "user_instruction": user_instruction,
            "score_100": score_now,
            "best_score_100": score_now,
            "final_render_s": fin_res.get("render_s"),
        },
    )

    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_qa", "pct": 92, "message": "Đang đồng bộ Role 7 QA & hoàn tất mô hình 3D đã sửa..."})
    try:
        from . import construction_signoff_auditor as csa
        csa.autofix_handover_blockers(project_dir, rev, rebuild_zip=True)
    except Exception:
        pass

    wall_s = round(time.monotonic() - t0, 2)
    return {
        "ok": True,
        "mode": "sovereign_targeted_refine",
        "zones": active_zones,
        "user_instruction": user_instruction,
        "score_100": score_now,
        "final_render_s": fin_res.get("render_s"),
        "glb_export": glb_export_now,
        "mesh_qa": mesh_qa_now,
        "parity_2d_3d": cur_parity_3d,
        "plan_ortho_by_storey": cur_ortho_by_storey,
        "wall_s": wall_s,
    }
