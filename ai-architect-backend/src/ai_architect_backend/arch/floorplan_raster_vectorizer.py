"""Local-first Floorplan Raster-to-Vector Extractor (Adaptive Threshold + EDT + Tesseract OCR).

Strictly local (`Zero Image Upload`):
  - Uses `PIL` + `numpy` + `scipy.ndimage` + `shapely` + `/usr/bin/tesseract`
  - Optional `onnxruntime` segmentation hook via `AI_ARCHITECT_FLOORPLAN_ONNX_MODEL`
"""
from __future__ import annotations

import csv
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage
from shapely.geometry import Point, box

from . import spatial_solver

_DIM_TOKEN_RE = re.compile(r"^(\d{3,5})(?:mm)?$", re.IGNORECASE)
_DIM_M_RE = re.compile(r"^(\d+(?:[.,]\d{1,2})?)m$", re.IGNORECASE)

_ROOM_KEYWORDS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("khach", "living", "lounge", "pk"), "living", "Phòng khách"),
    (("bep", "an", "kitchen", "dining", "k&d"), "kitchen_dining", "Bếp & Phòng ăn"),
    (("wc", "ve sinh", "tam", "toilet", "bath"), "wc", "Phòng vệ sinh"),
    (("thang", "stair"), "stair_hall", "Sảnh thang"),
    (("ban cong", "balcony", "loggia", "bc"), "balcony", "Ban công"),
    (("gara", "garage", "san truoc", "porch", "san"), "garage", "Gara / Sân trước"),
    (("hanh lang", "corridor", "sanh"), "corridor", "Hành lang"),
    (("tho", "worship"), "worship", "Phòng thờ"),
    (("lam viec", "office", "study"), "office", "Phòng làm việc"),
    (("master", "ngu", "bedroom", "pn"), "bedroom", "Phòng ngủ"),
)


def _norm_txt(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _match_room_label(text: str) -> tuple[str, str] | None:
    n = _norm_txt(text)
    if not n:
        return None
    # Match exact short tokens or substring keywords
    tokens = set(re.findall(r"[a-z0-9]+", n))
    for kws, kind, default_name in _ROOM_KEYWORDS:
        for kw in kws:
            if len(kw) <= 3:
                if kw in tokens or re.match(rf"^{re.escape(kw)}\d+$", n):
                    return kind, default_name
            elif kw in n:
                return kind, default_name
    return None


def _run_local_tesseract_tsv(image_path: str) -> list[dict[str, Any]]:
    """Run local `/usr/bin/tesseract` in TSV mode without external network calls."""
    tess = shutil.which("tesseract")
    if not tess:
        return []
    try:
        with Image.open(image_path) as im:
            w, h = im.size
            up = max(1.0, 900.0 / max(1, min(w, h)))
            scale = min(2.5, up)
            if scale > 1.05:
                gray = im.convert("L").resize((int(w * scale), int(h * scale)), Image.Resampling.BICUBIC)
            else:
                gray = im.convert("L")
                scale = 1.0
            # Adaptive binarization removes uneven lighting/shadows before Tesseract OCR
            g_arr = np.asarray(gray, dtype=np.float32)
            mu = ndimage.uniform_filter(g_arr, size=45)
            bin_arr = np.where((g_arr < (mu - 14.0)) | (g_arr < 65.0), 0, 255).astype(np.uint8)
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tmp_png = tf.name
            Image.fromarray(bin_arr).save(tmp_png)
        try:
            proc = subprocess.run(
                [tess, tmp_png, "stdout", "--psm", "11", "-l", "eng", "tsv"],
                capture_output=True,
                text=True,
                timeout=8,
            )
        finally:
            if os.path.exists(tmp_png):
                os.unlink(tmp_png)
        if proc.returncode != 0 or not proc.stdout:
            return []
        tokens: list[dict[str, Any]] = []
        reader = csv.DictReader(io.StringIO(proc.stdout), delimiter="\t")
        for row in reader:
            txt = str(row.get("text") or "").strip()
            if not txt:
                continue
            try:
                conf = float(row.get("conf") or -1)
                if conf < 20:
                    continue
                x = float(row["left"]) / scale
                y = float(row["top"]) / scale
                bw = float(row["width"]) / scale
                bh = float(row["height"]) / scale
            except (KeyError, ValueError, TypeError):
                continue
            tokens.append({
                "text": txt,
                "cx_px": x + bw * 0.5,
                "cy_px": y + bh * 0.5,
                "line_num": row.get("line_num"),
                "block_num": row.get("block_num"),
                "conf": conf,
            })
        return tokens
    except Exception:
        return []


def _adaptive_wall_mask(arr: np.ndarray) -> tuple[np.ndarray, str]:
    """Separate thick structural walls from uneven shadows and thin furniture/dimension lines."""
    f = arr.astype(np.float32)
    mu = ndimage.uniform_filter(f, size=35)
    mu2 = ndimage.uniform_filter(f * f, size=35)
    sigma = np.sqrt(np.maximum(0.0, mu2 - mu * mu))

    # Combined adaptive local contrast + absolute dark ink core (handles both shadows & thick fills)
    dark = (f < (mu - np.maximum(14.0, 0.45 * sigma))) | (f < 80.0)

    # Distance transform to isolate thick structural walls (>= ~4px wide) vs thin 1-2px text/furniture
    edt = ndimage.distance_transform_edt(dark)
    thick_cores = edt >= 1.8
    if int(np.sum(thick_cores)) >= max(40, int(0.004 * arr.size)):
        # Grow cores back inside `dark` to reconstruct wall thickness without re-attaching 1px furniture/text
        reconstructed = ndimage.binary_dilation(thick_cores, structure=np.ones((5, 5), dtype=bool)) & dark
        # Also preserve >=3px straight H/V walls (`edt >= 1.2`) while rejecting 1px dimension/furniture lines
        thick_hv_seed = edt >= 1.2
        hv = ndimage.binary_opening(thick_hv_seed, structure=np.ones((1, 13), dtype=bool)) | ndimage.binary_opening(
            thick_hv_seed, structure=np.ones((13, 1), dtype=bool)
        )
        mask = reconstructed | hv
        method = "adaptive_edt_ocr_v2"
    else:
        # Thin-line CAD raster fallback: directional H/V opening suppresses curved text & furniture
        hv = ndimage.binary_opening(dark, structure=np.ones((1, 11), dtype=bool)) | ndimage.binary_opening(
            dark, structure=np.ones((11, 1), dtype=bool)
        )
        mask = hv if int(np.sum(hv)) >= 30 else dark
        method = "adaptive_directional_ocr_v2"

    # Close tiny 2-3px compression/door-arc gaps
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3), dtype=bool))
    return mask, method


def _optional_onnx_wall_mask(image_path: str) -> np.ndarray | None:
    """Optional ONNX semantic segmentation hook when `AI_ARCHITECT_FLOORPLAN_ONNX_MODEL` is set."""
    model_path = os.environ.get("AI_ARCHITECT_FLOORPLAN_ONNX_MODEL", "").strip()
    if not model_path or not os.path.isfile(model_path):
        return None
    try:
        import onnxruntime as ort  # type: ignore

        with Image.open(image_path) as im:
            rgb = im.convert("RGB").resize((512, 512), Image.Resampling.BILINEAR)
            inp = (np.asarray(rgb, dtype=np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
        sess = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        out = sess.run(None, {sess.get_inputs()[0].name: inp})[0]
        # Expect logits [1, C, H, W] where class 1 (or last) represents walls
        wall_prob = out[0, 1] if out.ndim == 4 and out.shape[1] > 1 else out[0, 0]
        return wall_prob > 0.5
    except Exception:
        return None


def _cluster_grid(vals: list[int], min_gap: int = 350) -> list[int]:
    if not vals:
        return []
    clustered = [vals[0]]
    for v in vals[1:]:
        if v - clustered[-1] >= min_gap:
            clustered.append(v)
    return clustered


def vectorize_floorplan_image(
    image_path: str,
    site_w_mm: int,
    site_d_mm: int,
    room_hints: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Vectorize local 2D floorplan image into wall grids, walls, room polygons, and OCR labels."""
    t0 = time.perf_counter()

    with Image.open(image_path) as im:
        orig_w, orig_h = im.size
        gray = im.convert("L")
        scale = min(1.0, 640.0 / max(1, max(orig_w, orig_h)))
        if scale < 1.0:
            gray = gray.resize((max(32, int(orig_w * scale)), max(32, int(orig_h * scale))), Image.Resampling.BILINEAR)
        arr = np.asarray(gray, dtype=np.uint8)

    ocr_tokens = _run_local_tesseract_tsv(image_path)
    # Merge adjacent tokens on same block/line into multi-word labels too
    merged_labels: list[dict[str, Any]] = []
    by_line: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for tok in ocr_tokens:
        by_line.setdefault((tok.get("block_num"), tok.get("line_num")), []).append(tok)
    for line_toks in by_line.values():
        line_toks.sort(key=lambda t: t["cx_px"])
        phrase = " ".join(t["text"] for t in line_toks)
        cx_avg = sum(t["cx_px"] for t in line_toks) / len(line_toks)
        cy_avg = sum(t["cy_px"] for t in line_toks) / len(line_toks)
        merged_labels.append({"text": phrase, "cx_px": cx_avg * scale, "cy_px": cy_avg * scale})
    for tok in ocr_tokens:
        merged_labels.append({"text": tok["text"], "cx_px": tok["cx_px"] * scale, "cy_px": tok["cy_px"] * scale})

    onnx_mask = _optional_onnx_wall_mask(image_path)
    if onnx_mask is not None:
        wall_full = np.asarray(
            Image.fromarray((onnx_mask.astype(np.uint8) * 255)).resize((arr.shape[1], arr.shape[0])),
            dtype=np.uint8,
        ) > 127
        method = "onnx_segmentation"
    else:
        wall_full, method = _adaptive_wall_mask(arr)

    ys, xs = np.where(wall_full)
    if len(xs) < 25:
        return {
            "wall_grid_x_mm": [200, site_w_mm - 200],
            "wall_grid_y_mm": [200, site_d_mm - 200],
            "walls_mm": [],
            "rooms_polygons_mm": [],
            "rooms_program": [
                {"id": "SP-IMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
                {"id": "SP-IMG-2", "name": "Bếp & Phòng ăn", "kind": "kitchen_dining", "zone_pref": "rear"},
                {"id": "SP-IMG-3", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "rear"},
                {"id": "SP-IMG-4", "name": "Phòng vệ sinh", "kind": "wc", "zone_pref": "mid"},
            ],
            "ocr_labels": [],
            "ocr_dims_mm": [],
            "ocr_scale_mm_per_px": None,
            "detected_rooms_count": 0,
            "extraction_confidence": "fallback",
            "extraction_method": method,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    crop_wall = wall_full[r0:r1, c0:c1]
    fh, fw = crop_wall.shape
    if fh < 20 or fw < 20:
        return {
            "wall_grid_x_mm": [200, site_w_mm - 200],
            "wall_grid_y_mm": [200, site_d_mm - 200],
            "walls_mm": [],
            "rooms_polygons_mm": [],
            "rooms_program": [
                {"id": "SP-IMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
                {"id": "SP-IMG-2", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "rear"},
            ],
            "ocr_labels": [],
            "ocr_dims_mm": [],
            "ocr_scale_mm_per_px": None,
            "detected_rooms_count": 0,
            "extraction_confidence": "fallback",
            "extraction_method": method,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    # Parse OCR dimensions & room labels in cropped mm coordinates
    ocr_dims_mm: list[int] = []
    ocr_room_labels: list[dict[str, Any]] = []
    seen_label_keys: set[tuple[str, int, int]] = set()
    for lbl in merged_labels:
        txt = lbl["text"].strip()
        m_mm = _DIM_TOKEN_RE.match(txt)
        if m_mm:
            val = int(m_mm.group(1))
            if 500 <= val <= 60000:
                ocr_dims_mm.append(val)
            continue
        m_m = _DIM_M_RE.match(txt)
        if m_m:
            val = int(round(float(m_m.group(1).replace(",", ".")) * 1000.0))
            if 500 <= val <= 60000:
                ocr_dims_mm.append(val)
            continue
        matched = _match_room_label(txt)
        if matched:
            kind, nice_name = matched
            x_mm = int(round(((lbl["cx_px"] - c0) / max(1, fw)) * site_w_mm))
            y_mm = int(round(((lbl["cy_px"] - r0) / max(1, fh)) * site_d_mm))
            bkey = (kind, x_mm // 400, y_mm // 400)
            if bkey not in seen_label_keys:
                seen_label_keys.add(bkey)
                ocr_room_labels.append({
                    "raw_text": txt,
                    "kind": kind,
                    "name": nice_name,
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                })

    ocr_dims_mm = sorted(set(ocr_dims_mm))
    ocr_scale = None
    if ocr_dims_mm:
        max_dim = max(ocr_dims_mm)
        if 2500 <= max_dim <= 60000:
            ocr_scale = round(float(max_dim) / float(max(fw, fh)) * scale, 3)

    # Flood-fill exterior margin so exterior space never merges with interior rooms
    interior = ~crop_wall
    interior[0, :] = False
    interior[-1, :] = False
    interior[:, 0] = False
    interior[:, -1] = False

    labeled, n_comp = ndimage.label(interior)
    slices = ndimage.find_objects(labeled) if n_comp > 0 else []
    total_px = float(fh * fw)
    raw_regions: list[dict[str, Any]] = []

    for cid in range(1, n_comp + 1):
        sl = slices[cid - 1] if cid - 1 < len(slices) else None
        if sl is None:
            continue
        ry0, ry1 = sl[0].start, sl[0].stop
        cx0, cx1 = sl[1].start, sl[1].stop
        sub = labeled[ry0:ry1, cx0:cx1] == cid
        area_px = int(np.sum(sub))
        frac = area_px / max(1.0, total_px)
        if frac < 0.008 or frac > 0.85:
            continue
        rx_mm = int(round((cx0 / fw) * site_w_mm))
        ry_mm = int(round((ry0 / fh) * site_d_mm))
        rw_mm = int(round(((cx1 - cx0) / fw) * site_w_mm))
        rd_mm = int(round(((ry1 - ry0) / fh) * site_d_mm))
        if rw_mm < 850 or rd_mm < 850:
            continue
        poly = box(rx_mm, ry_mm, rx_mm + rw_mm, ry_mm + rd_mm)
        matched_lbl = None
        for ol in ocr_room_labels:
            if poly.buffer(250.0).contains(Point(ol["x_mm"], ol["y_mm"])):
                matched_lbl = ol
                break
        raw_regions.append({
            "rect_mm": [rx_mm, ry_mm, rw_mm, rd_mm],
            "polygon_mm": [
                [rx_mm, ry_mm],
                [rx_mm + rw_mm, ry_mm],
                [rx_mm + rw_mm, ry_mm + rd_mm],
                [rx_mm, ry_mm + rd_mm],
            ],
            "area_m2": round((rw_mm * rd_mm) / 1e6, 2),
            "yc_frac": (ry0 + ry1) * 0.5 / fh,
            "ocr_label": matched_lbl,
        })

    raw_regions.sort(key=lambda r: (r["rect_mm"][1], r["rect_mm"][0]))
    if len(raw_regions) > 16:
        raw_regions = sorted(raw_regions, key=lambda r: r["area_m2"], reverse=True)[:16]
        raw_regions.sort(key=lambda r: (r["rect_mm"][1], r["rect_mm"][0]))

    col_dens = np.mean(crop_wall, axis=0)
    row_dens = np.mean(crop_wall, axis=1)
    gx = [int(round((idx / fw) * site_w_mm)) for idx, d in enumerate(col_dens) if d > 0.42]
    gy = [int(round((idx / fh) * site_d_mm)) for idx, d in enumerate(row_dens) if d > 0.42]
    grid_x = _cluster_grid(gx) or [200, site_w_mm - 200]
    grid_y = _cluster_grid(gy) or [200, site_d_mm - 200]

    # Build deduplicated wall segments from detected room boundaries + exterior envelope
    walls_mm: list[dict[str, Any]] = []
    seen_segs: set[tuple[int, int, int, int]] = set()
    for seg in (
        (0, 0, site_w_mm, 0, True),
        (site_w_mm, 0, site_w_mm, site_d_mm, True),
        (0, site_d_mm, site_w_mm, site_d_mm, True),
        (0, 0, 0, site_d_mm, True),
    ):
        seen_segs.add(seg[:4])
        walls_mm.append({
            "start_mm": [seg[0], seg[1]],
            "end_mm": [seg[2], seg[3]],
            "thickness_mm": 220,
            "is_exterior": True,
        })
    for reg in raw_regions:
        rx, ry, rw, rd = reg["rect_mm"]
        for ax, ay, bx, by in (
            (rx, ry, rx + rw, ry),
            (rx + rw, ry, rx + rw, ry + rd),
            (rx, ry + rd, rx + rw, ry + rd),
            (rx, ry, rx, ry + rd),
        ):
            p1 = (ax, ay) if (ax, ay) <= (bx, by) else (bx, by)
            p2 = (bx, by) if (ax, ay) <= (bx, by) else (ax, ay)
            key = (p1[0], p1[1], p2[0], p2[1])
            if key not in seen_segs:
                seen_segs.add(key)
                walls_mm.append({
                    "start_mm": [p1[0], p1[1]],
                    "end_mm": [p2[0], p2[1]],
                    "thickness_mm": 110,
                    "is_exterior": False,
                })

    hints = list(room_hints or [])
    rooms_program: list[dict[str, Any]] = []
    if len(raw_regions) >= 2:
        min_area_idx = min(range(len(raw_regions)), key=lambda i: raw_regions[i]["area_m2"])
        for idx, reg in enumerate(raw_regions):
            rw, rd = reg["rect_mm"][2], reg["rect_mm"][3]
            if idx < len(hints) and isinstance(hints[idx], dict):
                kind = str(hints[idx].get("kind") or "bedroom")
                name = str(hints[idx].get("name") or f"Phòng {idx+1}")
            elif reg.get("ocr_label"):
                kind = reg["ocr_label"]["kind"]
                name = reg["ocr_label"]["name"]
            elif idx == min_area_idx and reg["area_m2"] <= 7.5:
                kind, name = "wc", "Phòng vệ sinh"
            elif idx == 0 and reg["yc_frac"] < 0.48:
                kind, name = "living", "Phòng khách"
            elif reg["yc_frac"] >= 0.55 and idx == len(raw_regions) - 1:
                kind, name = "kitchen_dining", "Bếp & Phòng ăn"
            else:
                kind, name = "bedroom", f"Phòng ngủ {idx}"

            zone_pref = "front" if reg["yc_frac"] < 0.4 else ("rear" if reg["yc_frac"] > 0.6 else "mid")
            rules = spatial_solver.ROOM_RULES_MM.get(kind, spatial_solver.ROOM_RULES_MM["bedroom"])
            avail_inner_w = max(1400, site_w_mm - 500)
            req_min_w = min(avail_inner_w, max(rules["min_w"], min(rw, avail_inner_w)))
            req_min_d = max(rules["min_d"], min(rd, max(rules["min_d"], site_d_mm // max(2, len(raw_regions) + 1))))
            rooms_program.append({
                "id": f"SP-FPIMG-{idx+1}",
                "name": name,
                "kind": kind,
                "min_w_mm": int(req_min_w),
                "min_d_mm": int(req_min_d),
                "zone_pref": zone_pref,
                "detected_rect_mm": reg["rect_mm"],
                "polygon_mm": reg["polygon_mm"],
            })
        confidence = "high"
    else:
        rooms_program = [
            {"id": "SP-FPIMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
            {"id": "SP-FPIMG-2", "name": "Bếp & Phòng ăn", "kind": "kitchen_dining", "zone_pref": "rear"},
            {"id": "SP-FPIMG-3", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "mid"},
            {"id": "SP-FPIMG-4", "name": "Phòng vệ sinh", "kind": "wc", "zone_pref": "mid"},
        ]
        confidence = "fallback"

    return {
        "wall_grid_x_mm": grid_x,
        "wall_grid_y_mm": grid_y,
        "walls_mm": walls_mm,
        "rooms_polygons_mm": [r["polygon_mm"] for r in raw_regions],
        "rooms_program": rooms_program,
        "ocr_labels": ocr_room_labels,
        "ocr_dims_mm": ocr_dims_mm,
        "ocr_scale_mm_per_px": ocr_scale,
        "detected_rooms_count": len(raw_regions),
        "extraction_confidence": confidence,
        "extraction_method": method,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
