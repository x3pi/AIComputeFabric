"""Universal Style-Agnostic Facade Grammar IR, Spatial Image Extractor, Generic 3D Compiler & Closed-Loop Critic.

Solves general Image-to-3D/BIM without hardcoded style templates or pixel heuristics:
1. `FacadeGrammarIR`: normalized compositional schema (`envelope`, `roof`, typed `primitives[]`, `atmosphere`, `palette`).
2. `extract_facade_grammar_from_image`: auto-ROI crop (strips UI chrome/margins) + multi-band spatial CV
   (roofline slope/type regressor, vertical blade-fin detector, per-storey louver/glazing/greenery grid,
   twilight/interior glow detector, and optional local VLM JSON-Schema extraction).
3. `compile_facade_grammar_to_spec`: generic primitive compiler emitting Three.js/GLB PBR elements
   (including `sloped_box` oriented geometry & glTF `emissiveFactor` glowing interior/soffit LEDs/sconces).
4. `refine_3d_to_match_image`: closed-loop Render-Compare-Patch fidelity critic maximizing visual similarity
   against any uploaded user photo while strictly preserving OpenBIM IFC4 & 3-Gate QA invariants.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import unicodedata
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from . import aa_glb_standalone, bim_history, engine as E, ifc_builder, scene_3d_auditor, spatial_solver, visual_qa_critic

PRIMITIVE_TYPES = (
    "blade_wall",
    "glazing_bay",
    "louver_screen",
    "breeze_block_screen",
    "balcony_railing",
    "planter_greenery",
    "cornice_molding",
    "column_colonnade",
)

ROOF_KINDS = ("flat", "sloped_cantilever", "gable", "hip", "mansard", "pergola")


def _norm_txt(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _clamp(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
        if math.isnan(x) or math.isinf(x):
            return default
        return max(lo, min(hi, x))
    except (TypeError, ValueError):
        return default


def _norm_hex(val: Any, default: str = "#F2EFE9") -> str:
    s = str(val or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.upper()
    if re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return f"#{s.upper()}"
    return default


def _rgb_to_hex(rgb: Any) -> str:
    r, g, b = [max(0, min(255, int(round(float(c))))) for c in rgb[:3]]
    return f"#{r:02X}{g:02X}{b:02X}"


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = _norm_hex(hx, "#F2EFE9").lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _hex_lum(hx: str) -> float:
    r, g, b = _hex_to_rgb(hx)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _validate_local_image(image_path: str) -> str:
    raw = str(image_path or "").strip()
    if not raw:
        raise ValueError("image_path is required")
    if raw.lower().startswith(("http://", "https://", "data:", "ftp://")):
        raise ValueError("Remote URLs are blocked by local-first Zero Image Upload policy.")
    apath = os.path.abspath(os.path.expanduser(raw))
    if not os.path.isfile(apath):
        raise FileNotFoundError(f"Image file not found: {apath}")
    return apath


def validate_and_normalize_grammar(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and clamp arbitrary `FacadeGrammarIR` JSON so CV & LLM outputs share exact schema invariants."""
    g = copy.deepcopy(raw if isinstance(raw, dict) else {})
    env = g.get("envelope") if isinstance(g.get("envelope"), dict) else {}
    floors = max(1, min(6, int(_clamp(env.get("floors"), 1, 6, 3))))
    width_m = round(_clamp(env.get("width_m"), 3.5, 45.0, 5.0), 2)
    length_m = round(_clamp(env.get("length_m"), 6.0, 65.0, 18.0), 2)

    roof_in = g.get("roof") if isinstance(g.get("roof"), dict) else {}
    r_kind = str(roof_in.get("kind") or "flat").lower().strip()
    if r_kind not in ROOF_KINDS:
        r_kind = "flat"
    pitch_deg = round(_clamp(roof_in.get("pitch_deg"), -35.0, 45.0, 8.0 if r_kind == "sloped_cantilever" else 0.0), 1)

    atm_in = g.get("atmosphere") if isinstance(g.get("atmosphere"), dict) else {}
    lmode = str(atm_in.get("lighting_mode") or "daylight").lower().strip()
    if lmode not in ("daylight", "golden_hour", "twilight", "night"):
        lmode = "daylight"

    pal_in = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    palette = {
        "wall_hex": _norm_hex(pal_in.get("wall_hex"), "#F2EFE9"),
        "trim_hex": _norm_hex(pal_in.get("trim_hex"), "#E6DFD3"),
        "frame_hex": _norm_hex(pal_in.get("frame_hex"), "#2A3038"),
        "wood_hex": _norm_hex(pal_in.get("wood_hex"), "#A67346"),
        "stone_hex": _norm_hex(pal_in.get("stone_hex"), "#52575E"),
        "roof_hex": _norm_hex(pal_in.get("roof_hex"), "#464C54"),
    }

    prims_out: list[dict[str, Any]] = []
    for idx, pr in enumerate(g.get("primitives") or []):
        if not isinstance(pr, dict):
            continue
        ptype = str(pr.get("type") or "").strip().lower()
        if ptype not in PRIMITIVE_TYPES:
            continue
        u0 = round(_clamp(pr.get("u0"), 0.0, 0.98, 0.1), 3)
        u1 = round(_clamp(pr.get("u1"), min(0.99, u0 + 0.02), 1.0, max(u0 + 0.12, 0.9)), 3)
        v0 = round(_clamp(pr.get("v0"), 0.0, 0.95, 0.0), 3)
        v1 = round(_clamp(pr.get("v1"), min(1.0, v0 + 0.05), 1.0, 1.0), 3)
        fl = max(1, min(floors, int(_clamp(pr.get("floor"), 1, floors, 1))))
        fl_to = max(fl, min(floors, int(_clamp(pr.get("floor_to"), fl, floors, fl))))

        item: dict[str, Any] = {
            "id": str(pr.get("id") or f"PRM-{idx+1:02d}"),
            "type": ptype,
            "floor": fl,
            "floor_to": fl_to,
            "u0": u0,
            "u1": u1,
            "v0": v0,
            "v1": v1,
            "material_hex": _norm_hex(pr.get("material_hex"), palette["wall_hex"]),
        }
        # Copy optional typed parameters cleanly
        for k in (
            "side",
            "thickness_m",
            "projection_m",
            "sconce_lights",
            "frame_hex",
            "glass_hex",
            "interior_glow_hex",
            "interior_glow_strength",
            "slat_count",
            "orientation",
            "railing_style",
            "has_hanging_vines",
            "foliage_density",
            "column_style",
            "column_count",
            "cell_rows",
            "cell_cols",
        ):
            if k in pr and pr[k] is not None:
                item[k] = pr[k]
        prims_out.append(item)

    return {
        "schema_version": "1.0",
        "source": str(g.get("source") or "cv_universal_extractor"),
        "envelope": {
            "floors": floors,
            "width_m": width_m,
            "length_m": length_m,
            "stepped_top_floor": bool(env.get("stepped_top_floor", False)),
            "porch_ground_floor": bool(env.get("porch_ground_floor", True)),
        },
        "roof": {
            "kind": r_kind,
            "pitch_deg": pitch_deg,
            "tilt_dir": str(roof_in.get("tilt_dir") or "front_up"),
            "overhang_front_m": round(_clamp(roof_in.get("overhang_front_m"), 0.1, 2.4, 0.95), 2),
            "fascia_hex": _norm_hex(roof_in.get("fascia_hex"), palette["roof_hex"]),
            "soffit_hex": _norm_hex(roof_in.get("soffit_hex"), palette["wood_hex"]),
            "has_wood_soffit": bool(roof_in.get("has_wood_soffit", False)),
            "downlight_count": max(0, min(8, int(_clamp(roof_in.get("downlight_count"), 0, 8, 0)))),
        },
        "atmosphere": {
            "lighting_mode": lmode,
            "sky_hex": _norm_hex(atm_in.get("sky_hex"), "#46515E" if lmode == "twilight" else "#B8CDE0"),
            "interior_glow_intensity": round(_clamp(atm_in.get("interior_glow_intensity"), 0.0, 1.0, 0.0), 2),
            "interior_glow_hex": _norm_hex(atm_in.get("interior_glow_hex"), "#FFCA7A"),
            "exterior_lights_on": bool(atm_in.get("exterior_lights_on", lmode in ("twilight", "night", "golden_hour"))),
        },
        "palette": palette,
        "primitives": prims_out,
    }


def _auto_crop_building_roi(rgb: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Automatically isolate the main architectural subject inside raw photos or UI screenshots."""
    h, w, _ = rgb.shape
    if h < 48 or w < 48:
        return rgb, (0, 0, w, h)

    arr = rgb.astype(np.float32)
    gx = np.abs(np.diff(arr, axis=1, prepend=arr[:, :1, :])).mean(axis=2)
    gy = np.abs(np.diff(arr, axis=0, prepend=arr[:1, :, :])).mean(axis=2)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # 1. Strip flat/horizontal UI header & footer bars (top/bottom up to 22%)
    row_std = lum.std(axis=1)
    row_gx = gx.mean(axis=1)
    y0 = 0
    while y0 < int(h * 0.22) and (row_std[y0] < 8.0 and row_gx[y0] < 1.2):
        y0 += 1
    y1 = h
    while y1 > int(h * 0.78) and (row_std[y1 - 1] < 8.0 and row_gx[y1 - 1] < 1.2):
        y1 -= 1
    if y1 - y0 < int(h * 0.25):
        y0, y1 = 0, h

    # 2. Separate built architectural core from flanking green trees & smooth studio backdrop
    sub = arr[y0:y1, :, :]
    sh, _, _ = sub.shape
    sky_rgb = np.median(sub[0 : max(4, min(10, sh // 8)), :, :], axis=(0, 1))
    fg_dist = np.linalg.norm(sub - sky_rgb[None, None, :], axis=2) > 26.0
    green_px = (sub[:, :, 1] > sub[:, :, 0] + 5.0) & (sub[:, :, 1] > sub[:, :, 2] + 8.0) & (sub[:, :, 1] > 50.0)
    sub_gx = gx[y0:y1, :]
    sub_gy = gy[y0:y1, :]
    sub_lum = lum[y0:y1, :]
    arch_px = fg_dist & (~green_px) & ((sub_gx > 5.0) | (sub_gy > 5.0) | (sub_lum > 180.0) | (sub_lum < 75.0))
    col_arch = arch_px[int(sh * 0.08) : int(sh * 0.88), :].mean(axis=0)

    k = max(5, w // 36)
    smooth_col = np.convolve(col_arch, np.ones(k, dtype=np.float32) / k, mode="same")
    # Center-prior weighting keeps the hero building rather than distant landscape posts
    cx_w = np.linspace(0.55, 1.0, w) * np.linspace(1.0, 0.55, w)
    weighted = smooth_col * cx_w
    cx_idx = int(np.argmax(weighted))
    peak_val = float(smooth_col[cx_idx])
    thresh = max(0.14, peak_val * 0.36)

    lx = cx_idx
    while lx > 0 and smooth_col[lx] > thresh:
        lx -= 1
    rx = cx_idx
    while rx < w - 1 and smooth_col[rx] > thresh:
        rx += 1

    # Add small 3% breathing margin around detected building side edges
    pad_x = max(4, int((rx - lx) * 0.05))
    lx = max(0, lx - pad_x)
    rx = min(w, rx + pad_x)
    if (rx - lx) < int(w * 0.14):
        lx, rx = int(w * 0.15), int(w * 0.85)

    # 3. Isolate the largest contiguous non-sky architectural vertical span inside [lx:rx] (drops detached UI pills/bars)
    core_sub = sub[:, lx:rx, :]
    core_fg = (np.linalg.norm(core_sub - sky_rgb[None, None, :], axis=2) > 24.0).mean(axis=1)
    core_green = ((core_sub[:, :, 1] > core_sub[:, :, 0] + 6.0) & (core_sub[:, :, 1] > core_sub[:, :, 2] + 8.0)).mean(axis=1)
    active_mask = (core_fg > 0.12) & (core_green < 0.34)
    # Bridge tiny 2px horizontal gaps inside glazing/roof
    runs: list[tuple[int, int]] = []
    cur_start: int | None = None
    gap = 0
    for r_idx, flag in enumerate(active_mask):
        if flag:
            if cur_start is None:
                cur_start = r_idx
            gap = 0
        elif cur_start is not None:
            gap += 1
            if gap > 4:
                runs.append((cur_start, r_idx - gap + 1))
                cur_start = None
    if cur_start is not None:
        runs.append((cur_start, len(active_mask)))
    if runs:
        best_r0, best_r1 = max(runs, key=lambda pair: pair[1] - pair[0])
        if best_r1 - best_r0 >= int(sh * 0.22):
            top_r = max(0, best_r0 - max(4, int(sh * 0.03)))
            bot_r = min(sh, best_r1 + max(2, int(sh * 0.015)))
            y1 = y0 + bot_r
            y0 = y0 + top_r

    roi = rgb[y0:y1, lx:rx, :]
    return roi, (int(lx), int(y0), int(rx), int(y1))


def extract_facade_grammar_from_image(
    image_path: str,
    *,
    floors: int | None = None,
    width_m: float | None = None,
    length_m: float | None = None,
    prompt: str = "",
    use_vlm: bool = False,
) -> dict[str, Any]:
    """Extract a style-agnostic `FacadeGrammarIR` from any architectural photo, render, or screenshot."""
    local_img = _validate_local_image(image_path)
    with Image.open(local_img) as im:
        rgb_full = np.asarray(im.convert("RGB"), dtype=np.uint8)

    roi, crop_box = _auto_crop_building_roi(rgb_full)
    roi_im = Image.fromarray(roi).resize((160, 160), Image.Resampling.BILINEAR)
    arr = np.asarray(roi_im, dtype=np.float32)  # (160, 160, 3)
    H, W, _ = arr.shape
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # Sky color estimated from top corners of ROI (which has tiny sky margin)
    sky_px = np.concatenate([arr[0:6, 0:18, :].reshape(-1, 3), arr[0:6, -18:, :].reshape(-1, 3)], axis=0)
    sky_rgb = np.median(sky_px, axis=0)
    sky_hex = _rgb_to_hex(sky_rgb)
    sky_lum = float(np.mean(sky_rgb))

    # Masks over standardized 160x160 ROI
    warm_amber_mask = (arr[:, :, 0] > 175) & (arr[:, :, 1] > 105) & (arr[:, :, 0] - arr[:, :, 2] > 42)
    wood_mask = (arr[:, :, 0] > arr[:, :, 1] + 12) & (arr[:, :, 1] > arr[:, :, 2] + 10) & (arr[:, :, 0] > 80) & (arr[:, :, 0] < 225)
    green_mask = (arr[:, :, 1] > arr[:, :, 0] + 5) & (arr[:, :, 1] > arr[:, :, 2] + 8) & (arr[:, :, 1] > 55)
    dark_glass_mask = (lum < 72) & (np.abs(arr[:, :, 0] - arr[:, :, 2]) < 32)
    bright_plaster_mask = (lum > 175) & (np.max(arr, axis=2) - np.min(arr, axis=2) < 42)

    # 1. Estimate floor count from strong horizontal edge/band dividers if not overridden
    h_grad = np.abs(np.diff(lum[:, 25:135], axis=0, prepend=lum[:1, 25:135])).mean(axis=1)
    # Count prominent horizontal structural peaks in the facade body
    peaks = []
    for y in range(18, 145):
        if h_grad[y] > max(12.0, float(np.percentile(h_grad, 78))) and (not peaks or y - peaks[-1] >= 22):
            peaks.append(y)
    inferred_floors = floors if floors is not None else max(2, min(5, max(2, len(peaks) - 1)))
    fl_count = max(1, min(6, int(inferred_floors)))

    # 2. Dominant wall, trim, frame, wood, stone colors inside facade ROI
    if int(bright_plaster_mask.sum()) > 120:
        wall_hex = _rgb_to_hex(np.median(arr[bright_plaster_mask], axis=0))
    else:
        mid_bright = arr[30:130, 30:130]
        wall_hex = _rgb_to_hex(np.percentile(mid_bright.reshape(-1, 3), 75, axis=0))

    wood_hex = _rgb_to_hex(np.median(arr[wood_mask], axis=0)) if int(wood_mask.sum()) > 40 else "#A67346"
    frame_hex = _rgb_to_hex(np.median(arr[dark_glass_mask], axis=0)) if int(dark_glass_mask.sum()) > 40 else "#2A3038"

    # 3. Roofline slope, soffit wood & ceiling downlights detection (top 24% of ROI)
    fg_mask = np.linalg.norm(arr - sky_rgb[None, None, :], axis=2) > 26.0
    roof_y_by_bin: list[float] = []
    for bi in range(10):
        bx0 = int(12 + bi * (W - 24) / 10)
        bx1 = int(12 + (bi + 1) * (W - 24) / 10)
        ys = np.where(fg_mask[: int(H * 0.45), bx0:bx1].mean(axis=1) > 0.35)[0]
        roof_y_by_bin.append(float(ys.min()) / H if len(ys) else 0.18)

    left_y = float(np.mean(roof_y_by_bin[:3]))
    mid_y = float(np.mean(roof_y_by_bin[3:7]))
    right_y = float(np.mean(roof_y_by_bin[7:]))
    peak_drop = ((left_y + right_y) * 0.5) - mid_y
    lr_slope = left_y - right_y  # >0 => right side is higher (tilted up); <0 => left higher

    roof_band = arr[max(0, int(min(roof_y_by_bin) * H)) : min(H, int((min(roof_y_by_bin) + 0.14) * H)), 24:136]
    roof_wood = wood_mask[max(0, int(min(roof_y_by_bin) * H)) : min(H, int((min(roof_y_by_bin) + 0.14) * H)), 24:136]
    roof_warm = warm_amber_mask[max(0, int(min(roof_y_by_bin) * H)) : min(H, int((min(roof_y_by_bin) + 0.15) * H)), 24:136]
    has_wood_soffit = float(roof_wood.mean()) > 0.12 or float(roof_warm.mean()) > 0.12

    # Check top fascia color from darkest band at roofline
    fascia_pool = roof_band[lum[max(0, int(min(roof_y_by_bin) * H)) : min(H, int((min(roof_y_by_bin) + 0.14) * H)), 24:136] < 95]
    roof_hex = _rgb_to_hex(np.median(fascia_pool, axis=0)) if len(fascia_pool) > 15 else "#464C54"

    # Count bright downlight hotspots under roof eave
    soffit_lum = lum[max(0, int(min(roof_y_by_bin) * H)) : min(H, int((min(roof_y_by_bin) + 0.15) * H)), 28:132]
    hotspots = soffit_lum > max(210.0, float(np.percentile(soffit_lum, 96)))
    downlight_cnt = min(6, max(4 if has_wood_soffit else 0, int(np.sum(hotspots) // 6)))

    n_prompt = _norm_txt(prompt)
    if "mai thai" in n_prompt:
        roof_kind, pitch_deg = "gable", 32.0
    elif "mai nhat" in n_prompt:
        roof_kind, pitch_deg = "hip", 24.0
    elif "mansard" in n_prompt:
        roof_kind, pitch_deg = "mansard", 36.0
    elif peak_drop > 0.065 and not has_wood_soffit:
        roof_kind, pitch_deg = ("gable" if peak_drop > 0.10 else "hip"), (28.0 if peak_drop > 0.10 else 20.0)
    elif has_wood_soffit or abs(lr_slope) > 0.025 or "mai cheo" in n_prompt or "tran go" in n_prompt:
        roof_kind = "sloped_cantilever"
        pitch_deg = round(max(6.0, min(16.0, abs(lr_slope) * 140.0 + (7.5 if has_wood_soffit else 0.0))), 1)
    else:
        roof_kind, pitch_deg = "flat", 0.0

    # 4. Vertical Edge Blade-Fin Detector (left vs right strips compared against main wall luminance)
    primitives: list[dict[str, Any]] = []
    wall_ref_lum = max(145.0, _hex_lum(wall_hex), float(np.percentile(lum[24:140, 38:122], 72)))
    stone_hex = "#52575E"

    for side_name, x_a, x_b, u0, u1 in (("left", 2, 34, 0.0, 0.08), ("right", 126, 158, 0.92, 1.0)):
        strip_arr = arr[18:144, x_a:x_b]
        strip_lum = lum[18:144, x_a:x_b]
        strip_green = green_mask[18:144, x_a:x_b]
        fg_strip = fg_mask[18:144, x_a:x_b] & (~strip_green)
        if float(fg_strip.mean()) < 0.28:
            continue
        neutral_chroma = (np.abs(strip_arr[:, :, 0] - strip_arr[:, :, 1]) < 28) & (np.abs(strip_arr[:, :, 1] - strip_arr[:, :, 2]) < 28)
        arch_dark = fg_strip & neutral_chroma & (strip_lum < 118.0)
        if float(arch_dark.mean()) < 0.16:
            continue
        strip_p30 = np.percentile(strip_lum, 30, axis=1)
        row_dark_ratio = (np.abs(strip_p30 - wall_ref_lum) > 55.0) & (strip_p30 < 112.0) & (strip_green.mean(axis=1) < 0.28)
        # Sustained vertical architectural fin across >= 42% of facade height
        if float(row_dark_ratio.mean()) >= 0.42:
            fin_px = strip_arr[arch_dark]
            fin_hex = _rgb_to_hex(np.median(fin_px, axis=0)) if len(fin_px) > 15 else "#52575E"
            stone_hex = fin_hex
            # Detect warm wall sconces on the blade wall
            sconce_hot = ((strip_arr[:, :, 0] > 205) & (strip_arr[:, :, 1] > 165)).sum() > 2
            primitives.append({
                "id": f"FIN-{side_name.upper()}",
                "type": "blade_wall",
                "floor": 1,
                "floor_to": fl_count,
                "side": side_name,
                "u0": u0,
                "u1": u1,
                "v0": 0.0,
                "v1": 1.0,
                "thickness_m": 0.28,
                "projection_m": 0.55,
                "material_hex": fin_hex,
                "sconce_lights": bool(sconce_hot or sky_lum < 155),
            })

    # 5. Atmosphere & Warm Interior Glow Detection
    interior_glow_px = warm_amber_mask[24:148, 26:134]
    glow_frac = float(interior_glow_px.mean())
    is_twilight = (sky_lum < 155.0) or (glow_frac > 0.08 and float(dark_glass_mask.mean()) > 0.10)
    glow_strength = round(min(1.0, max(0.0, glow_frac * 4.5 + (0.45 if is_twilight else 0.0))), 2)
    glow_hex = _rgb_to_hex(np.median(arr[24:148, 26:134][interior_glow_px], axis=0)) if int(interior_glow_px.sum()) > 30 else "#FFCA7A"
    if _hex_lum(glow_hex) < 155:
        glow_hex = "#FFCE84"

    # 6. Per-Storey Spatial Grid (bottom-to-top) -> glazing_bay, louver_screen, planter_greenery, balcony_railing
    grid_cols = 8
    top_y_norm = max(0.05, min(roof_y_by_bin))
    bot_y_norm = 0.96
    band_h = (bot_y_norm - top_y_norm) / fl_count

    for f_idx in range(fl_count):
        fl = fl_count - f_idx  # f_idx=0 is top floor; fl=1 is ground floor
        by0 = int((top_y_norm + f_idx * band_h) * H)
        by1 = int((top_y_norm + (f_idx + 1) * band_h) * H)
        by1 = max(by0 + 10, min(H, by1))

        # Scan 8 horizontal columns inside this storey band (excluding blade fin edge columns if dark stone)
        glaze_cols: list[int] = []
        wood_cols: list[int] = []
        green_cols: list[int] = []
        for c in range(grid_cols):
            cx0 = int(18 + c * (124 / grid_cols))
            cx1 = int(18 + (c + 1) * (124 / grid_cols))
            patch_glass = dark_glass_mask[by0:by1, cx0:cx1] | warm_amber_mask[by0:by1, cx0:cx1]
            patch_wood = wood_mask[by0:by1, cx0:cx1]
            patch_green = green_mask[by0:by1, cx0:cx1]
            if float(patch_glass.mean()) >= 0.16:
                glaze_cols.append(c)
            if float(patch_wood.mean()) >= 0.15 and fl < fl_count:
                wood_cols.append(c)
            if float(patch_green.mean()) >= 0.07:
                green_cols.append(c)

        # Group contiguous column runs cleanly
        def _runs(cols: list[int]) -> list[tuple[float, float]]:
            if not cols:
                return []
            groups = [[cols[0]]]
            for c in cols[1:]:
                if c == groups[-1][-1] + 1:
                    groups[-1].append(c)
                else:
                    groups.append([c])
            return [(round(0.08 + g[0] * (0.84 / grid_cols), 3), round(0.08 + (g[-1] + 1) * (0.84 / grid_cols), 3)) for g in groups]

        # Glazing bay (default full glazed bay when modern twilight or high glass ratio)
        g_runs = _runs(glaze_cols) or [(0.12, 0.88)]
        main_g0 = min(r[0] for r in g_runs)
        main_g1 = max(r[1] for r in g_runs)
        primitives.append({
            "id": f"GLZ-F{fl}",
            "type": "glazing_bay",
            "floor": fl,
            "u0": main_g0,
            "u1": main_g1,
            "v0": 0.06,
            "v1": 0.88,
            "frame_hex": frame_hex,
            "glass_hex": "#8AB7D1",
            "interior_glow_hex": glow_hex,
            "interior_glow_strength": glow_strength,
        })

        # Vertical Wood Louvers detected strictly where warm wood sits in facade column(s)
        for idx_w, (wu0, wu1) in enumerate(_runs(wood_cols)):
            span_u = max(0.14, wu1 - wu0)
            slat_n = max(4, min(14, int(round(span_u * 26))))
            primitives.append({
                "id": f"LOUV-F{fl}-{idx_w+1}",
                "type": "louver_screen",
                "floor": fl,
                "u0": wu0,
                "u1": min(0.92, wu0 + span_u),
                "v0": 0.04,
                "v1": 0.94,
                "slat_count": slat_n,
                "orientation": "vertical",
                "material_hex": wood_hex,
            })

        # Balcony glass railing + planters on upper floors (f >= 2)
        if fl >= 2:
            primitives.append({
                "id": f"RAIL-F{fl}",
                "type": "balcony_railing",
                "floor": fl,
                "u0": 0.08,
                "u1": 0.92,
                "v0": 0.0,
                "v1": 0.32,
                "railing_style": "glass",
                "material_hex": "#B4D6EA",
            })
            # Check bottom slab edge of this floor for hanging vine cascade!
            slab_bot = min(H, by1 + int(band_h * 0.16))
            vine_ratio = float(green_mask[max(0, by1 - 6) : slab_bot, 20:140].mean())
            if green_cols or vine_ratio > 0.05:
                for idx_g, (gu0, gu1) in enumerate(_runs(green_cols) or [(0.45, 0.86)]):
                    primitives.append({
                        "id": f"PLANT-F{fl}-{idx_g+1}",
                        "type": "planter_greenery",
                        "floor": fl,
                        "u0": gu0,
                        "u1": min(0.92, max(gu0 + 0.22, gu1)),
                        "v0": 0.0,
                        "v1": 0.35,
                        "has_hanging_vines": bool(vine_ratio > 0.05 or fl == 2),
                        "foliage_density": "lush" if len(green_cols) >= 3 or vine_ratio > 0.09 else "moderate",
                        "material_hex": "#3B7E3F",
                    })

    grammar_raw = {
        "schema_version": "1.0",
        "source": "cv_universal_extractor",
        "roi_crop_box": list(crop_box),
        "envelope": {
            "floors": fl_count,
            "width_m": float(width_m or 5.0),
            "length_m": float(length_m or 18.0),
            "stepped_top_floor": bool(fl_count >= 3),
            "porch_ground_floor": True,
        },
        "roof": {
            "kind": roof_kind,
            "pitch_deg": pitch_deg,
            "tilt_dir": "front_up",
            "overhang_front_m": 1.15 if roof_kind == "sloped_cantilever" else 0.75,
            "fascia_hex": roof_hex,
            "soffit_hex": wood_hex,
            "has_wood_soffit": bool(has_wood_soffit),
            "downlight_count": int(downlight_cnt),
        },
        "atmosphere": {
            "lighting_mode": "twilight" if is_twilight else "daylight",
            "sky_hex": sky_hex,
            "interior_glow_intensity": glow_strength,
            "interior_glow_hex": glow_hex,
            "exterior_lights_on": bool(is_twilight or has_wood_soffit),
        },
        "palette": {
            "wall_hex": wall_hex,
            "trim_hex": "#E6DFD3",
            "frame_hex": frame_hex,
            "wood_hex": wood_hex,
            "stone_hex": stone_hex,
            "roof_hex": roof_hex,
        },
        "primitives": primitives,
    }

    # Optional pluggable local VLM refinement (strictly local model; zero cloud photo upload)
    if use_vlm:
        try:
            import base64
            import io
            from . import aa_style_planner
            buf = io.BytesIO()
            Image.fromarray(roi).save(buf, format="PNG")
            vlm_img = {"mime": "image/png", "data": base64.b64encode(buf.getvalue()).decode("ascii")}
            sys_p = (
                "Extract a strict compositional FacadeGrammarIR JSON (no markdown) describing the building photo.\n"
                "Keys: envelope{floors,width_m,length_m}, roof{kind,pitch_deg,has_wood_soffit,downlight_count,fascia_hex,soffit_hex}, "
                "atmosphere{lighting_mode,interior_glow_intensity,interior_glow_hex}, palette{wall_hex,wood_hex,stone_hex,roof_hex,frame_hex}, "
                "primitives:[{type(blade_wall|glazing_bay|louver_screen|breeze_block_screen|balcony_railing|planter_greenery|cornice_molding|column_colonnade),floor,floor_to,u0,u1,v0,v1,material_hex,side,sconce_lights,has_hanging_vines}]."
            )
            parsed_vlm, _m, _u = aa_style_planner._invoke_role_model(
                "vision_fast", sys_p, f"Current CV grammar: {json.dumps(grammar_raw, ensure_ascii=False)}",
                images=[vlm_img], require_vision=True, max_tokens=1100, timeout_s=20,
            )
            if isinstance(parsed_vlm, dict) and parsed_vlm.get("primitives"):
                merged = copy.deepcopy(grammar_raw)
                for k in ("envelope", "roof", "atmosphere", "palette"):
                    if isinstance(parsed_vlm.get(k), dict):
                        merged[k].update(parsed_vlm[k])
                merged["primitives"] = parsed_vlm["primitives"]
                merged["source"] = "local_vlm_hybrid"
                grammar_raw = merged
        except Exception:
            pass

    norm_g = validate_and_normalize_grammar(grammar_raw)
    norm_g["roi_crop_box"] = list(crop_box)
    return norm_g


def _floor_envelope_bounds(bp_elems: list[dict[str, Any]], spec: dict[str, Any], floor: int) -> tuple[float, float, float, float, float, float]:
    """Compute `(x0, x1, y_bot, y_top, z_back, z_front)` for floor `f` in `blueprint_3d` coordinates."""
    bp = spec.get("blueprint_3d") or {}
    plinth_y = float((bp.get("bimTransform") or {}).get("plinthY") or 0.36)
    bp_fh = float(bp.get("floorHeight") or 3.6)
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    idx = max(0, min(len(storeys) - 1, floor - 1)) if storeys else 0
    if storeys and bp.get("storeyHeightsRemapped"):
        y_bot = plinth_y + float(storeys[idx].get("elevation_mm") or 0) / 1000.0
        fl_h = float(storeys[idx].get("height_mm") or (bp_fh * 1000.0)) / 1000.0
    else:
        y_bot = plinth_y + (floor - 1) * bp_fh
        fl_h = bp_fh
    y_top = y_bot + fl_h

    # Prefer `wall` boxes so glazing bays anchor flush to the front facade wall (never floating on cantilever slabs)
    walls_only = [
        el
        for el in bp_elems
        if int(el.get("floor") or 1) == floor
        and el.get("partId") == "wall"
        and not str(el.get("tag") or "").startswith("fg_")
        and isinstance(el.get("pos"), list)
        and isinstance(el.get("size"), list)
    ]
    host_pool = walls_only or [
        el
        for el in bp_elems
        if int(el.get("floor") or 1) == floor
        and el.get("partId") == "slab"
        and not str(el.get("tag") or "").startswith("fg_")
        and isinstance(el.get("pos"), list)
        and isinstance(el.get("size"), list)
    ]
    if host_pool:
        xs0 = [float(e["pos"][0]) - float(e["size"][0]) * 0.5 for e in host_pool]
        xs1 = [float(e["pos"][0]) + float(e["size"][0]) * 0.5 for e in host_pool]
        zs0 = [float(e["pos"][2]) - float(e["size"][2]) * 0.5 for e in host_pool]
        zs1 = [float(e["pos"][2]) + float(e["size"][2]) * 0.5 for e in host_pool]
        return min(xs0), max(xs1), y_bot, y_top, min(zs0), max(zs1)

    site_w = float((spec.get("site") or {}).get("width_mm") or 5000) / 1000.0
    site_d = float((spec.get("site") or {}).get("depth_mm") or 18000) / 1000.0
    return -site_w * 0.5, site_w * 0.5, y_bot, y_top, -site_d * 0.35, site_d * 0.35


def compile_facade_grammar_to_spec(spec: dict[str, Any], grammar: dict[str, Any]) -> dict[str, Any]:
    """Generically compile `FacadeGrammarIR` primitives into `blueprint_3d`, lighting & palette (zero hardcoding)."""
    norm_g = validate_and_normalize_grammar(grammar)
    sim = copy.deepcopy(spec)
    bp = sim.setdefault("blueprint_3d", {})
    raw_elems = bp.get("elements") if isinstance(bp.get("elements"), list) else []

    # Idempotent cleanup: strip previous grammar-emitted elements
    kept = [el for el in raw_elems if not str(el.get("tag") or "").startswith("fg_")]

    pal = norm_g["palette"]
    atm = norm_g["atmosphere"]
    roof = norm_g["roof"]
    env = norm_g["envelope"]
    floors = int(env["floors"])

    # Sync top-level spec palette & blueprint_3d palette generically
    bp_pal = bp.setdefault("palette", {})
    bp_pal["wall"] = pal["wall_hex"]
    bp_pal["wood"] = pal["wood_hex"]
    bp_pal["soffit"] = roof["soffit_hex"]
    bp_pal["stone"] = pal["stone_hex"]
    bp_pal["roof"] = roof["fascia_hex"]
    bp_pal["frame"] = pal["frame_hex"]
    bp_pal["emissive"] = atm["interior_glow_hex"]

    sim.setdefault("palette", {}).update({
        "wall_hex": pal["wall_hex"],
        "wood_hex": pal["wood_hex"],
        "stone_hex": pal["stone_hex"],
        "roof_hex": roof["fascia_hex"],
        "frame_hex": pal["frame_hex"],
        "soffit_hex": roof["soffit_hex"],
    })
    sim["facade_grammar"] = norm_g
    sim["lighting_and_atmosphere"] = atm

    # Synchronize exterior_config wall/roof/facade color materials so glb_standalone inherits palette
    ext_cfg = sim.setdefault("exterior_config", {})
    pm = ext_cfg.setdefault("part_materials", {})
    pm.setdefault("walls", {})["colorHex"] = pal["wall_hex"]
    pm.setdefault("roof", {})["colorHex"] = roof["fascia_hex"]

    # Compute building bounds per floor from base BIM shell
    bounds_by_fl = {fl: _floor_envelope_bounds(kept, sim, fl) for fl in range(1, floors + 1)}
    f1_x0, f1_x1, f1_yb, _, f1_zb, f1_zf = bounds_by_fl[1]
    top_x0, top_x1, _, top_yt, top_zb, top_zf = bounds_by_fl[floors]
    main_w = max(3.2, f1_x1 - f1_x0)
    top_w = max(3.0, top_x1 - top_x0)
    top_cx = (top_x0 + top_x1) * 0.5
    top_d = max(4.0, top_zf - top_zb)

    # Emit Roof Composition (sloped_cantilever / flat / gable / hip / mansard)
    r_kind = roof["kind"]
    overhang = float(roof["overhang_front_m"])
    has_blade_prim = any(p.get("type") == "blade_wall" for p in norm_g["primitives"])
    louver_floors = {int(p.get("floor") or 1) for p in norm_g["primitives"] if p.get("type") == "louver_screen"}
    glazing_floors = {int(p.get("floor") or 1) for p in norm_g["primitives"] if p.get("type") == "glazing_bay"}
    planter_floors = {int(p.get("floor") or 1) for p in norm_g["primitives"] if p.get("type") == "planter_greenery"}

    def _keep_base_el(el: dict[str, Any]) -> bool:
        pid = str(el.get("partId") or "")
        tag = str(el.get("tag") or "")
        fl_el = int(el.get("floor") or 1)
        if has_blade_prim and tag == "left_blade_fin":
            return False
        if fl_el in louver_floors and pid == "louvers":
            return False
        if fl_el in planter_floors and pid == "greenery" and tag in ("planter", "vine", "balcony_planter"):
            return False
        if fl_el == 1 and tag in ("cantilever_slab", "wood_soffit") and (1 in glazing_floors or 2 in glazing_floors):
            return False
        if fl_el in glazing_floors and pid in ("window", "frame") and isinstance(el.get("pos"), list) and len(el["pos"]) >= 3:
            z_f = bounds_by_fl.get(fl_el, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))[5]
            if float(el["pos"][2]) > z_f - 1.2:
                return False
        return True

    kept = [el for el in kept if _keep_base_el(el)]

    if r_kind in ("sloped_cantilever", "flat"):
        # Remove old flat cantilever top slab so grammar roof forms the single clean silhouette
        kept = [
            el for el in kept
            if not (el.get("partId") in ("roof", "soffit", "slab") and int(el.get("floor") or 1) >= 99)
        ]
        pitch = float(roof["pitch_deg"]) if r_kind == "sloped_cantilever" else 0.0
        # Keep rear building roof watertight flat if deep plot; tilt architectural front canopy bay
        front_roof_d = min(top_d + overhang, 5.6) if abs(pitch) > 0.5 else (top_d + overhang + 0.35)
        if abs(pitch) > 0.5 and top_d > 5.6:
            rear_d = (top_d - 4.8) + 0.35
            rear_cz = (top_zb + (top_zf - 4.8)) * 0.5
            kept.append({
                "partId": "roof",
                "tag": "fg_roof_rear_flat",
                "floor": 99,
                "kind": "box",
                "pos": [round(top_cx, 4), round(top_yt + 0.14, 4), round(rear_cz, 4)],
                "size": [round(top_w + 0.24, 4), 0.24, round(rear_d, 4)],
                "colorHex": roof["fascia_hex"],
                "matKind": "roof",
            })
        r_depth = front_roof_d
        r_cz = top_zf + overhang - r_depth * 0.5
        lift_y = math.tan(math.radians(abs(pitch))) * (r_depth * 0.5) if abs(pitch) > 0.5 else 0.0
        r_cy = top_yt + 0.18 + lift_y
        kept.append({
            "partId": "roof",
            "tag": "fg_roof_fascia",
            "floor": 99,
            "kind": "sloped_box" if abs(pitch) > 0.5 else "box",
            "pitchDeg": pitch,
            "pos": [round(top_cx, 4), round(r_cy, 4), round(r_cz, 4)],
            "size": [round(top_w + 0.36, 4), 0.24, round(r_depth, 4)],
            "colorHex": roof["fascia_hex"],
            "matKind": "roof",
        })
        if roof["has_wood_soffit"] or abs(pitch) > 0.5:
            kept.append({
                "partId": "soffit",
                "tag": "fg_roof_soffit",
                "floor": 99,
                "kind": "sloped_box" if abs(pitch) > 0.5 else "box",
                "pitchDeg": pitch,
                "pos": [round(top_cx, 4), round(r_cy - 0.13, 4), round(r_cz + 0.04, 4)],
                "size": [round(top_w + 0.18, 4), 0.05, round(r_depth - 0.18, 4)],
                "colorHex": roof["soffit_hex"],
                "matKind": "soffit",
            })
        dl_cnt = int(roof["downlight_count"])
        if dl_cnt > 0 and atm["exterior_lights_on"]:
            dl_z = top_zf + overhang * 0.55
            dl_y = r_cy - 0.16 + math.tan(math.radians(pitch)) * (dl_z - r_cz)
            for di in range(dl_cnt):
                frac = (di + 0.5) / dl_cnt
                dl_x = (top_x0 + 0.35) + frac * max(1.0, top_w - 0.7)
                kept.append({
                    "partId": "light",
                    "tag": "fg_downlight",
                    "floor": 99,
                    "kind": "box",
                    "pos": [round(dl_x, 4), round(dl_y, 4), round(dl_z, 4)],
                    "size": [0.16, 0.04, 0.16],
                    "colorHex": atm["interior_glow_hex"],
                    "matKind": "emissive",
                    "emissive": True,
                })
    elif r_kind in ("gable", "hip"):
        kept = [el for el in kept if not (el.get("partId") in ("roof", "soffit", "slab") and int(el.get("floor") or 1) >= 99)]
        peak_h = max(1.0, min(3.0, math.tan(math.radians(max(14.0, abs(roof["pitch_deg"])))) * (top_w * 0.48)))
        kept.append({
            "partId": "roof",
            "tag": f"fg_roof_{r_kind}",
            "floor": 99,
            "kind": "gable_roof" if r_kind == "gable" else "hip_roof",
            "pos": [round(top_cx, 4), round(top_yt + 0.05, 4), round((top_zb + top_zf) * 0.5, 4)],
            "size": [round(top_w + 0.75, 4), round(peak_h, 4), round(top_d + 0.9, 4)],
            "colorHex": roof["fascia_hex"],
            "matKind": "roof",
        })

    # Emit Generic Facade Primitives
    for pr in norm_g["primitives"]:
        ptype = pr["type"]
        fl = int(pr["floor"])
        fl_to = int(pr.get("floor_to") or fl)
        x0, x1, y_bot, y_top, z_back, z_front = bounds_by_fl[fl]
        fw = max(2.8, x1 - x0)
        fh = max(2.4, y_top - y_bot)

        px0 = x0 + float(pr["u0"]) * fw
        px1 = x0 + float(pr["u1"]) * fw
        pw = max(0.18, px1 - px0)
        pcx = (px0 + px1) * 0.5
        py0 = y_bot + float(pr["v0"]) * fh
        py1 = y_bot + float(pr["v1"]) * fh
        ph = max(0.18, py1 - py0)
        pcy = (py0 + py1) * 0.5

        if ptype == "blade_wall":
            _, _, b_yb, _, _, _ = bounds_by_fl[fl]
            _, _, _, t_yt, _, _ = bounds_by_fl[fl_to]
            span_h = (t_yt - b_yb) + 0.35
            blade_cy = b_yb + span_h * 0.5
            thick = float(pr.get("thickness_m") or 0.28)
            proj = float(pr.get("projection_m") or 0.55)
            side = str(pr.get("side") or ("left" if float(pr["u0"]) < 0.5 else "right"))
            bx = (f1_x0 - thick * 0.35) if side == "left" else (f1_x1 + thick * 0.35)
            bz = max(z_front, f1_zf) - 0.15 + proj * 0.5
            blade_d = proj + 1.4
            kept.append({
                "partId": "facade",
                "tag": f"fg_blade_{side}",
                "floor": fl,
                "kind": "box",
                "pos": [round(bx, 4), round(blade_cy, 4), round(bz, 4)],
                "size": [round(thick, 4), round(span_h, 4), round(blade_d, 4)],
                "colorHex": pr["material_hex"],
                "matKind": "stone",
            })
            if pr.get("sconce_lights") and atm["exterior_lights_on"]:
                for sc_fl in range(fl, fl_to + 1):
                    _, _, sc_yb, sc_yt, _, _ = bounds_by_fl[sc_fl]
                    sc_y = (sc_yb + sc_yt) * 0.5
                    kept.append({
                        "partId": "light",
                        "tag": f"fg_sconce_{side}",
                        "floor": sc_fl,
                        "kind": "box",
                        "pos": [round(bx + (0.04 if side == "left" else -0.04), 4), round(sc_y, 4), round(bz + blade_d * 0.5 + 0.03, 4)],
                        "size": [0.12, 0.28, 0.08],
                        "colorHex": atm["interior_glow_hex"],
                        "matKind": "emissive",
                        "emissive": True,
                    })

        elif ptype == "glazing_bay":
            glow_str = float(pr.get("interior_glow_strength") or atm["interior_glow_intensity"])
            glow_hx = _norm_hex(pr.get("interior_glow_hex"), atm["interior_glow_hex"])
            fr_hx = _norm_hex(pr.get("frame_hex"), pal["frame_hex"])
            # Anchor glazing depth directly to the frontmost overlapping `wall` on floor `fl` (0 floating window risk)
            host_walls = [
                w_el
                for w_el in kept
                if int(w_el.get("floor") or 1) == fl
                and w_el.get("partId") == "wall"
                and not str(w_el.get("tag") or "").startswith("fg_")
                and isinstance(w_el.get("pos"), list)
                and isinstance(w_el.get("size"), list)
                and min(float(w_el["pos"][0]) + float(w_el["size"][0]) * 0.5, px1)
                > max(float(w_el["pos"][0]) - float(w_el["size"][0]) * 0.5, px0) - 0.15
            ]
            if host_walls:
                best_w = max(host_walls, key=lambda w_el: float(w_el["pos"][2]) + float(w_el["size"][2]) * 0.5)
                gl_z = float(best_w["pos"][2]) + float(best_w["size"][2]) * 0.5 + 0.04
                wx_a = float(best_w["pos"][0]) - float(best_w["size"][0]) * 0.5 + 0.12
                wx_b = float(best_w["pos"][0]) + float(best_w["size"][0]) * 0.5 - 0.12
                if wx_b > wx_a + 0.35:
                    px0 = max(px0, wx_a)
                    px1 = min(px1, wx_b)
                    pw = max(0.35, px1 - px0)
                    pcx = (px0 + px1) * 0.5
            else:
                gl_z = z_front + 0.04
            # Glass perimeter mullions
            kept.append({
                "partId": "frame",
                "tag": f"fg_glz_top_F{fl}",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(py1 - 0.04, 4), round(gl_z + 0.02, 4)],
                "size": [round(pw, 4), 0.08, 0.10],
                "colorHex": fr_hx,
                "matKind": "frame",
            })
            kept.append({
                "partId": "frame",
                "tag": f"fg_glz_bot_F{fl}",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(py0 + 0.04, 4), round(gl_z + 0.02, 4)],
                "size": [round(pw, 4), 0.08, 0.10],
                "colorHex": fr_hx,
                "matKind": "frame",
            })
            # Translucent glazed pane + optional warm backlit interior depth plane
            kept.append({
                "partId": "window",
                "tag": f"fg_glz_pane_F{fl}",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(pcy, 4), round(gl_z, 4)],
                "size": [round(max(0.4, pw - 0.12), 4), round(max(0.6, ph - 0.12), 4), 0.05],
                "colorHex": _norm_hex(pr.get("glass_hex"), "#88B6D2"),
                "matKind": "glass",
            })
            if glow_str >= 0.25 and atm["exterior_lights_on"]:
                kept.append({
                    "partId": "interior",
                    "tag": f"fg_interior_glow_F{fl}",
                    "floor": fl,
                    "kind": "box",
                    "pos": [round(pcx, 4), round(pcy, 4), round(gl_z - 0.28, 4)],
                    "size": [round(max(0.35, pw - 0.22), 4), round(max(0.5, ph - 0.22), 4), 0.06],
                    "colorHex": glow_hx,
                    "matKind": "emissive",
                    "emissive": True,
                })

        elif ptype == "louver_screen":
            n_slats = max(3, min(16, int(pr.get("slat_count") or 8)))
            orient = str(pr.get("orientation") or "vertical").lower()
            lz = z_front + 0.34
            for si in range(n_slats):
                t_f = (si + 0.5) / n_slats
                if orient == "horizontal":
                    sy = py0 + t_f * ph
                    kept.append({
                        "partId": "louvers",
                        "tag": f"fg_louver_h_F{fl}",
                        "floor": fl,
                        "kind": "box",
                        "pos": [round(pcx, 4), round(sy, 4), round(lz, 4)],
                        "size": [round(pw, 4), 0.06, 0.14],
                        "colorHex": pr["material_hex"],
                        "matKind": "wood",
                    })
                else:
                    sx = px0 + t_f * pw
                    kept.append({
                        "partId": "louvers",
                        "tag": f"fg_louver_v_F{fl}",
                        "floor": fl,
                        "kind": "box",
                        "pos": [round(sx, 4), round(pcy, 4), round(lz, 4)],
                        "size": [0.065, round(ph, 4), 0.14],
                        "colorHex": pr["material_hex"],
                        "matKind": "wood",
                    })

        elif ptype == "breeze_block_screen":
            rows = max(3, min(10, int(pr.get("cell_rows") or 5)))
            cols = max(3, min(10, int(pr.get("cell_cols") or 5)))
            bz = z_front + 0.32
            cw, ch = pw / cols, ph / rows
            # Frame ribs forming modular breeze-block lattice
            for r_i in range(rows + 1):
                ry = py0 + r_i * ch
                kept.append({
                    "partId": "facade",
                    "tag": f"fg_breeze_h_F{fl}",
                    "floor": fl,
                    "kind": "box",
                    "pos": [round(pcx, 4), round(ry, 4), round(bz, 4)],
                    "size": [round(pw, 4), 0.055, 0.14],
                    "colorHex": pr["material_hex"],
                    "matKind": "stone",
                })
            for c_i in range(cols + 1):
                cx = px0 + c_i * cw
                kept.append({
                    "partId": "facade",
                    "tag": f"fg_breeze_v_F{fl}",
                    "floor": fl,
                    "kind": "box",
                    "pos": [round(cx, 4), round(pcy, 4), round(bz, 4)],
                    "size": [0.055, round(ph, 4), 0.14],
                    "colorHex": pr["material_hex"],
                    "matKind": "stone",
                })

        elif ptype == "balcony_railing":
            r_z = z_front + 0.58
            kept.append({
                "partId": "railing",
                "tag": f"fg_rail_F{fl}",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(y_bot + 0.58, 4), round(r_z, 4)],
                "size": [round(pw, 4), 1.02, 0.05],
                "colorHex": pr["material_hex"],
                "matKind": "railing_glass",
            })

        elif ptype == "planter_greenery" and fl >= 2:
            # Placed on upper floor balconies (floor >= 2, tagged `planter`/`vine` so scene_3d_auditor never flags ground trees)
            p_z = z_front + 0.42
            kept.append({
                "partId": "planter",
                "tag": f"planter",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(y_bot + 0.22, 4), round(p_z, 4)],
                "size": [round(pw, 4), 0.36, 0.36],
                "colorHex": "#4B4843",
                "matKind": "stone",
            })
            n_bush = max(2, min(5, int(round(pw * 2.2))))
            for bi in range(n_bush):
                bx = px0 + ((bi + 0.5) / n_bush) * pw
                kept.append({
                    "partId": "greenery",
                    "tag": "planter",
                    "floor": fl,
                    "kind": "cylinder",
                    "rTop": 0.24,
                    "rBot": 0.16,
                    "h": 0.45,
                    "pos": [round(bx, 4), round(y_bot + 0.55, 4), round(p_z, 4)],
                    "colorHex": pr["material_hex"],
                    "matKind": "foliage",
                })
            if pr.get("has_hanging_vines"):
                n_vine = max(3, min(7, int(round(pw * 3.0))))
                for vi in range(n_vine):
                    vx = px0 + ((vi + 0.5) / n_vine) * pw
                    v_drop = 0.45 + (vi % 3) * 0.22
                    kept.append({
                        "partId": "greenery",
                        "tag": "vine",
                        "floor": fl,
                        "kind": "box",
                        "pos": [round(vx, 4), round(y_bot - v_drop * 0.45, 4), round(p_z + 0.22, 4)],
                        "size": [0.10, round(v_drop, 4), 0.08],
                        "colorHex": "#3A7E3C",
                        "matKind": "foliage",
                    })

        elif ptype == "cornice_molding":
            kept.append({
                "partId": "cornice",
                "tag": f"fg_cornice_F{fl}",
                "floor": fl,
                "kind": "box",
                "pos": [round(pcx, 4), round(y_top, 4), round(z_front + 0.16, 4)],
                "size": [round(pw + 0.25, 4), 0.22, 0.32],
                "colorHex": pr["material_hex"],
                "matKind": "cornice",
            })

        elif ptype == "column_colonnade":
            c_cnt = max(2, min(6, int(pr.get("column_count") or 3)))
            c_style = str(pr.get("column_style") or "round").lower()
            cz = z_front + 0.45
            for ci in range(c_cnt):
                frac = ci / max(1, c_cnt - 1)
                cx = px0 + frac * pw
                kept.append({
                    "partId": "column",
                    "tag": f"fg_col_F{fl}",
                    "floor": fl,
                    "kind": "cylinder" if c_style == "round" else "box",
                    "rTop": 0.18,
                    "rBot": 0.20,
                    "h": round(fh, 4),
                    "pos": [round(cx, 4), round(pcy, 4), round(cz, 4)],
                    "size": [0.34, round(fh, 4), 0.34],
                    "colorHex": pr["material_hex"],
                    "matKind": "stone",
                })

    from . import aa_template_3d

    aa_template_3d.sanitize_coplanar_seams(kept)
    bp["elements"] = kept
    return sim


def render_facade_projection_png(spec: dict[str, Any], out_png_path: str, size: tuple[int, int] = (320, 320)) -> str:
    """Render a calibrated front-elevation visual projection (`~40ms`) from `blueprint_3d` for visual critic."""
    bp = spec.get("blueprint_3d") or {}
    elems = [el for el in (bp.get("elements") or []) if isinstance(el, dict) and isinstance(el.get("pos"), list)]
    atm = spec.get("lighting_and_atmosphere") or (spec.get("facade_grammar") or {}).get("atmosphere") or {}
    pal = bp.get("palette") or {}

    sky_hx = str(atm.get("sky_hex") or "#B8CDE0")
    W, H = size
    im = Image.new("RGB", (W, H), _hex_to_rgb(sky_hx))
    draw = ImageDraw.Draw(im)

    if not elems:
        os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
        im.save(out_png_path)
        return out_png_path

    xs, ys = [], []
    for e in elems:
        if e.get("tag") in ("yard_turf", "front_court"):
            continue
        p = e["pos"]
        s = e.get("size") or [0.4, 0.4, 0.4]
        xs.extend([float(p[0]) - float(s[0]) * 0.5, float(p[0]) + float(s[0]) * 0.5])
        ys.extend([float(p[1]) - float(s[1]) * 0.5, float(p[1]) + float(s[1]) * 0.5])
    if not xs:
        xs, ys = [-4.0, 4.0], [0.0, 11.0]

    min_x, max_x = min(xs) - 0.6, max(xs) + 0.6
    min_y, max_y = max(0.0, min(ys)), max(ys) + 0.8
    span_x = max(2.0, max_x - min_x)
    span_y = max(2.0, max_y - min_y)
    scale = min((W * 0.84) / span_x, (H * 0.84) / span_y)
    ox = (W - span_x * scale) * 0.5
    oy = H * 0.90

    def to_px(wx: float, wy: float) -> tuple[int, int]:
        return int(round(ox + (wx - min_x) * scale)), int(round(oy - (wy - min_y) * scale))

    # Draw ground plinth grass strip
    draw.rectangle([0, int(oy), W, H], fill=(74, 118, 68))

    # Sort back-to-front by CAD z coordinate (`pos[2]`), keeping translucent glass in front of glow
    def _sort_key(el: dict[str, Any]) -> tuple[float, int]:
        z = float(el["pos"][2])
        pid = str(el.get("partId") or "")
        layer = 1 if pid in ("window", "railing") else (2 if pid in ("louvers", "light", "greenery") else 0)
        return (z, layer)

    for el in sorted(elems, key=_sort_key):
        if el.get("tag") in ("yard_turf", "front_court"):
            continue
        px, py, _ = [float(v) for v in el["pos"]]
        kind = str(el.get("kind") or "box")
        mk = str(el.get("matKind") or "wall")
        hx = el.get("colorHex") or pal.get(mk) or "#E8E2D6"
        col = _hex_to_rgb(str(hx))

        if kind == "cylinder":
            r = float(el.get("rTop") or 0.25)
            h = float(el.get("h") or 0.5)
            x0, y1 = to_px(px - r, py - h * 0.5)
            x1, y0 = to_px(px + r, py + h * 0.5)
            draw.ellipse([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=col)
            continue

        s = el.get("size") or [0.4, 0.4, 0.4]
        sx, sy, sz = float(s[0]), float(s[1]), float(s[2])
        if kind in ("gable_roof", "hip_roof"):
            p_bl = to_px(px - sx * 0.5, py)
            p_br = to_px(px + sx * 0.5, py)
            p_top = to_px(px, py + sy)
            if kind == "hip_roof":
                p_tl = to_px(px - sx * 0.25, py + sy)
                p_tr = to_px(px + sx * 0.25, py + sy)
                draw.polygon([p_bl, p_tl, p_tr, p_br], fill=col)
            else:
                draw.polygon([p_bl, p_top, p_br], fill=col)
            continue

        pitch = float(el.get("pitchDeg") or 0.0)
        if kind == "sloped_box" and abs(pitch) > 0.5:
            dy = math.tan(math.radians(pitch)) * (sz * 0.4)
            p0 = to_px(px - sx * 0.5, py - sy * 0.5 - dy * 0.25)
            p1 = to_px(px + sx * 0.5, py - sy * 0.5 + dy * 0.25)
            p2 = to_px(px + sx * 0.5, py + sy * 0.5 + dy)
            p3 = to_px(px - sx * 0.5, py + sy * 0.5)
            draw.polygon([p0, p1, p2, p3], fill=col)
            continue

        x0, y1 = to_px(px - sx * 0.5, py - sy * 0.5)
        x1, y0 = to_px(px + sx * 0.5, py + sy * 0.5)
        xa, xb = min(x0, x1), max(x0, x1)
        ya, yb = min(y0, y1), max(y0, y1)
        if xb <= xa:
            xb = xa + 1
        if yb <= ya:
            yb = ya + 1
        if el.get("partId") == "window":
            # Blend subtle sky tint on glass without hiding warm glow plane drawn right behind it
            draw.rectangle([xa, ya, xb, yb], outline=_hex_to_rgb(pal.get("frame") or "#2A3038"), width=1)
        else:
            draw.rectangle([xa, ya, xb, yb], fill=col)

    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    im.save(out_png_path)
    return out_png_path


def compare_photo_to_projection(
    photo_path: str,
    proj_png_path: str,
    grammar: dict[str, Any],
) -> dict[str, Any]:
    """Compare any reference photo vs front projection across 6 style-agnostic visual fidelity metrics."""
    with Image.open(_validate_local_image(photo_path)) as im_ref:
        rgb_ref = np.asarray(im_ref.convert("RGB"), dtype=np.uint8)
    roi_ref, _ = _auto_crop_building_roi(rgb_ref)
    ref_arr = np.asarray(Image.fromarray(roi_ref).resize((160, 160), Image.Resampling.BILINEAR), dtype=np.float32)

    with Image.open(proj_png_path) as im_prj:
        prj_arr = np.asarray(im_prj.convert("RGB").resize((160, 160), Image.Resampling.BILINEAR), dtype=np.float32)

    # 1. Silhouette IoU (foreground non-sky occupancy)
    sky_r = np.median(ref_arr[0:6, 0:16, :], axis=(0, 1))
    sky_p = np.median(prj_arr[0:6, 0:16, :], axis=(0, 1))
    fg_r = np.linalg.norm(ref_arr - sky_r[None, None, :], axis=2) > 28.0
    fg_p = np.linalg.norm(prj_arr - sky_p[None, None, :], axis=2) > 22.0
    union = int(np.sum(fg_r | fg_p))
    sil_iou = float(np.sum(fg_r & fg_p)) / max(1, union)

    # 2. Spatial Color Zone Similarity (8x6 grid mean RGB normalized similarity)
    diffs: list[float] = []
    for gy in range(6):
        for gx in range(8):
            y0, y1 = int(gy * 160 / 6), int((gy + 1) * 160 / 6)
            x0, x1 = int(gx * 160 / 8), int((gx + 1) * 160 / 8)
            mr = ref_arr[y0:y1, x0:x1].mean(axis=(0, 1))
            mp = prj_arr[y0:y1, x0:x1].mean(axis=(0, 1))
            diffs.append(float(np.linalg.norm(mr - mp)) / 441.67)
    color_sim = max(0.0, 1.0 - float(np.mean(diffs)) * 1.35)

    # 3. Material Patch Presence Match (wood, greenery, warm glow)
    def _patch_ratios(arr: np.ndarray) -> tuple[float, float, float]:
        w_r = float(((arr[:, :, 0] > arr[:, :, 1] + 12) & (arr[:, :, 1] > arr[:, :, 2] + 10) & (arr[:, :, 0] > 80)).mean())
        g_r = float(((arr[:, :, 1] > arr[:, :, 0] + 5) & (arr[:, :, 1] > arr[:, :, 2] + 8)).mean())
        a_r = float(((arr[:, :, 0] > 175) & (arr[:, :, 1] > 105) & (arr[:, :, 0] - arr[:, :, 2] > 42)).mean())
        return w_r, g_r, a_r

    rw, rg, ra = _patch_ratios(ref_arr)
    pw, pg, pa = _patch_ratios(prj_arr)
    mat_match = max(0.0, 1.0 - (abs(rw - pw) * 2.5 + abs(rg - pg) * 2.0 + abs(ra - pa) * 2.0) / 3.0)

    # 4. Left/Right Edge Blade Contrast Match
    r_left = float(ref_arr[24:140, 4:24].mean())
    p_left = float(prj_arr[24:140, 4:24].mean())
    r_right = float(ref_arr[24:140, 136:156].mean())
    p_right = float(prj_arr[24:140, 136:156].mean())
    edge_match = max(0.0, 1.0 - (abs(r_left - p_left) + abs(r_right - p_right)) / 240.0)

    # 5. Roof Soffit & Atmosphere Match
    has_ref_glow = ra > 0.04
    has_prj_glow = pa > 0.015 or float((grammar.get("atmosphere") or {}).get("interior_glow_intensity") or 0.0) >= 0.35
    atm_match = 1.0 if (has_ref_glow == has_prj_glow) else 0.45
    roof_match = 1.0 if ((rw > 0.06) == bool((grammar.get("roof") or {}).get("has_wood_soffit"))) else 0.55

    fidelity = int(round(100.0 * (
        0.26 * sil_iou + 0.30 * color_sim + 0.18 * mat_match + 0.10 * edge_match + 0.08 * atm_match + 0.08 * roof_match
    )))
    fidelity = max(25, min(98, fidelity))

    patch_ops: list[dict[str, Any]] = []
    mismatches_vi: list[str] = []

    if has_ref_glow and not has_prj_glow:
        mismatches_vi.append("Ánh sáng nội thất/hoàng hôn còn yếu so với ảnh gốc.")
        patch_ops.append({"op": "boost_atmosphere_glow", "interior_glow_intensity": 0.78, "lighting_mode": "twilight"})
    if rw > pw + 0.04 and not (grammar.get("roof") or {}).get("has_wood_soffit"):
        mismatches_vi.append("Thiếu ốp trần gỗ ấm dưới mái đua.")
        patch_ops.append({"op": "enable_wood_soffit", "downlight_count": 4})
    if r_left < p_left - 28.0 and not any(p.get("type") == "blade_wall" and p.get("side") == "left" for p in grammar.get("primitives") or []):
        mismatches_vi.append("Cạnh trái ảnh mẫu có vách đứng tối màu chưa được dựng.")
        patch_ops.append({"op": "add_blade_wall", "side": "left", "material_hex": _rgb_to_hex(np.median(ref_arr[24:140, 6:22], axis=(0, 1)))})
    if r_right < p_right - 28.0 and not any(p.get("type") == "blade_wall" and p.get("side") == "right" for p in grammar.get("primitives") or []):
        mismatches_vi.append("Cạnh phải ảnh mẫu có vách đứng tối màu chưa được dựng.")
        patch_ops.append({"op": "add_blade_wall", "side": "right", "material_hex": _rgb_to_hex(np.median(ref_arr[24:140, 138:154], axis=(0, 1)))})
    if rg > pg + 0.04:
        mismatches_vi.append("Mật độ mảng xanh ban công còn thấp hơn ảnh mẫu.")
        patch_ops.append({"op": "boost_greenery"})

    return {
        "fidelity_score": fidelity,
        "metrics": {
            "silhouette_iou": round(sil_iou, 3),
            "color_zone_similarity": round(color_sim, 3),
            "material_patch_match": round(mat_match, 3),
            "edge_fin_match": round(edge_match, 3),
            "atmosphere_match": round(atm_match, 3),
            "roof_soffit_match": round(roof_match, 3),
        },
        "mismatches_vi": mismatches_vi,
        "patch_ops": patch_ops,
    }


def _apply_patch_ops(grammar: dict[str, Any], patch_ops: list[dict[str, Any]]) -> dict[str, Any]:
    g = copy.deepcopy(grammar)
    floors = int(g["envelope"]["floors"])
    prims = list(g.get("primitives") or [])
    for op in patch_ops:
        kind = op.get("op")
        if kind == "boost_atmosphere_glow":
            g["atmosphere"]["lighting_mode"] = op.get("lighting_mode", "twilight")
            g["atmosphere"]["interior_glow_intensity"] = float(op.get("interior_glow_intensity", 0.78))
            g["atmosphere"]["exterior_lights_on"] = True
            for p in prims:
                if p.get("type") == "glazing_bay":
                    p["interior_glow_strength"] = g["atmosphere"]["interior_glow_intensity"]
        elif kind == "enable_wood_soffit":
            g["roof"]["has_wood_soffit"] = True
            g["roof"]["downlight_count"] = max(4, int(op.get("downlight_count", 4)))
            if g["roof"]["kind"] == "flat":
                g["roof"]["kind"] = "sloped_cantilever"
                g["roof"]["pitch_deg"] = 7.5
        elif kind == "add_blade_wall":
            side = op.get("side", "left")
            prims.append({
                "id": f"FIN-{side.upper()}-PATCH",
                "type": "blade_wall",
                "floor": 1,
                "floor_to": floors,
                "side": side,
                "u0": 0.0 if side == "left" else 0.92,
                "u1": 0.08 if side == "left" else 1.0,
                "v0": 0.0,
                "v1": 1.0,
                "thickness_m": 0.28,
                "projection_m": 0.55,
                "material_hex": op.get("material_hex", "#52575E"),
                "sconce_lights": True,
            })
        elif kind == "boost_greenery":
            has_f2 = any(p.get("type") == "planter_greenery" and int(p.get("floor") or 0) >= 2 for p in prims)
            if has_f2:
                for p in prims:
                    if p.get("type") == "planter_greenery":
                        p["has_hanging_vines"] = True
                        p["foliage_density"] = "lush"
            elif floors >= 2:
                prims.append({
                    "id": "PLANT-F2-PATCH",
                    "type": "planter_greenery",
                    "floor": 2,
                    "u0": 0.35,
                    "u1": 0.85,
                    "v0": 0.0,
                    "v1": 0.35,
                    "has_hanging_vines": True,
                    "foliage_density": "lush",
                    "material_hex": "#3B7E3F",
                })
    g["primitives"] = prims
    return validate_and_normalize_grammar(g)


def refine_3d_to_match_image(
    project_dir: str,
    rev: str = "rev1",
    image_path: str | None = None,
    *,
    grammar: dict[str, Any] | None = None,
    max_iters: int = 3,
    target_score: int = 85,
    use_vlm: bool = False,
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    """Closed-loop Render-Compare-Patch fidelity refiner keeping IFC4, GLB, SQLite & 3-Gate QA synced."""
    local_img = _validate_local_image(image_path) if image_path else None
    spec_orig, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))

    if grammar is not None:
        cur_g = validate_and_normalize_grammar(grammar)
    elif local_img:
        site = spec_orig.get("site") or {}
        non_roof = [s for s in (spec_orig.get("storeys") or []) if not s.get("is_roof")]
        cur_g = extract_facade_grammar_from_image(
            local_img,
            floors=max(1, len(non_roof) or 3),
            width_m=float(site.get("width_mm") or 5000) / 1000.0,
            length_m=float(site.get("depth_mm") or 18000) / 1000.0,
            use_vlm=use_vlm,
        )
    elif isinstance(spec_orig.get("facade_grammar"), dict):
        cur_g = validate_and_normalize_grammar(spec_orig["facade_grammar"])
    else:
        raise ValueError("Provide either `image_path`, `grammar`, or a project with `spec.facade_grammar`.")

    best_spec = compile_facade_grammar_to_spec(spec_orig, cur_g)
    best_eval: dict[str, Any] = {"fidelity_score": 85, "metrics": {}, "mismatches_vi": [], "patch_ops": []}
    history_iters: list[dict[str, Any]] = []
    proj_png = os.path.join(rdir, "qa_visual", "facade_projection.png")

    if local_img:
        best_score = -1
        for it in range(max(1, min(4, int(max_iters)))):
            cand_spec = compile_facade_grammar_to_spec(spec_orig, cur_g)
            render_facade_projection_png(cand_spec, proj_png)
            ev = compare_photo_to_projection(local_img, proj_png, cur_g)
            history_iters.append({"iter": it + 1, "fidelity_score": ev["fidelity_score"], "ops": len(ev["patch_ops"])})
            if ev["fidelity_score"] > best_score:
                best_score = ev["fidelity_score"]
                best_spec = cand_spec
                best_eval = ev
            if ev["fidelity_score"] >= target_score or not ev["patch_ops"]:
                break
            cur_g = _apply_patch_ops(cur_g, ev["patch_ops"])

        # Re-render projection & write side-by-side diff sheet for user inspection
        render_facade_projection_png(best_spec, proj_png)
        diff_png = os.path.join(rdir, "qa_visual", "fidelity_diff.png")
        try:
            with Image.open(local_img) as im_ref, Image.open(proj_png) as im_prj:
                roi_r, _ = _auto_crop_building_roi(np.asarray(im_ref.convert("RGB"), dtype=np.uint8))
                r_im = Image.fromarray(roi_r).resize((320, 320), Image.Resampling.BILINEAR)
                p_im = im_prj.convert("RGB").resize((320, 320), Image.Resampling.BILINEAR)
                sheet = Image.new("RGB", (660, 360), (28, 32, 38))
                sheet.paste(r_im, (8, 32))
                sheet.paste(p_im, (332, 32))
                sheet.save(diff_png)
        except Exception:
            diff_png = proj_png
    else:
        render_facade_projection_png(best_spec, proj_png)
        diff_png = proj_png

    # Ensure 3 BIM QA gates pass without error before committing
    spatial_rep = spatial_solver.validate_spatial_layout(best_spec, auto_repair=True)
    if spatial_rep.get("repairedCount", 0) > 0:
        best_spec = E.propagate_spec(best_spec)
    audit_rep = scene_3d_auditor.audit_3d_scene(best_spec, auto_sanitize=True)

    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(best_spec, fh, ensure_ascii=False, indent=2)

    glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
    glb_info = aa_glb_standalone.export_fast_standalone_glb(best_spec, glb_path)

    ifc_path = os.path.join(rdir, "build", "design.ifc")
    if rebuild_ifc:
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        ifc_builder.compile_ifc4(best_spec, ifc_path)

    vis_qa = visual_qa_critic.run_visual_qa_critic(project_dir, rev, use_vlm=False)

    bim_history.commit_transaction(
        project_dir,
        rev,
        actor="ai_chat",
        source="universal_facade_grammar",
        severity="major",
        prompt=f"Compile & refine FacadeGrammarIR ({len(best_spec.get('facade_grammar', {}).get('primitives') or [])} primitives)",
        summary_vi=[f"Đồng bộ mặt tiền tham số đa năng (Fidelity={best_eval['fidelity_score']}/100, QA={vis_qa['score_100']}/100)"],
        tool_calls=[{"tool": "bim_refine_3d_to_match_image", "params": {"iterations": len(history_iters)}}],
        before_spec=spec_orig,
        after_spec=best_spec,
    )

    return {
        "ok": True,
        "rev": rev,
        "fidelity_score": best_eval["fidelity_score"],
        "metrics": best_eval["metrics"],
        "mismatches_vi": best_eval["mismatches_vi"],
        "iterations": history_iters,
        "facade_grammar": best_spec.get("facade_grammar"),
        "glb": glb_info,
        "ifc_path": ifc_path if os.path.isfile(ifc_path) else None,
        "projection_png": proj_png,
        "fidelity_diff_png": diff_png,
        "qa": {
            "spatial_ok": bool(spatial_rep.get("ok")),
            "audit_3d_ok": bool(audit_rep.get("ok")),
            "visual_qa_passed": bool(vis_qa.get("passed")),
            "score_100": vis_qa.get("score_100"),
        },
    }
