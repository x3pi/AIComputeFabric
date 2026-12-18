"""Multi-volume 2D-template-to-3D architectural blueprint compiler for AI Architect.

Compiles curated built-in 2D reference templates (`/assets/houses/*.png`,
`/assets/aistudio/*.png`), optional Pillow CV color/silhouette extraction,
and optional VLM architectural JSON synthesis into a deterministic multi-volume
`blueprint_3d` payload consumed 1-to-1 by both:
1. Web `House3DEngine._buildFromBackendBlueprint` (Three.js studio)
2. Standalone glTF exporter `aa_glb_standalone.export_fast_standalone_glb`

Privacy rule (AGENTS.md Rule 1): Only resolve built-in local catalog images
inside `<repo>/ai-architect/public/assets/`. Never read or transmit user
`data:` or `blob:` URLs to external servers.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
import os
from typing import Any

try:
    from PIL import Image
except Exception:  # pragma: no cover - optional in minimal test envs
    Image = None


def _resolve_web_public_assets_dir() -> str:
    env_dir = str(os.environ.get("AI_ARCHITECT_PUBLIC_ASSETS_DIR") or "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(7):
        cand = os.path.join(cur, "ai-architect", "public", "assets")
        if os.path.isdir(cand):
            return os.path.abspath(cand)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.abspath(
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..",
            "..",
            "..",
            "..",
            "ai-architect",
            "public",
            "assets",
        )
    )


_WEB_PUBLIC_ASSETS_DIR = _resolve_web_public_assets_dir()

_TEMPLATE_ARCHETYPE_MAP: dict[str, str] = {
    "tp-biet-thu-mai-nhat": "villa_multi_hip_portico",
    "biet_thu_mai_nhat": "villa_multi_hip_portico",
    "tp-biet-thu-ho-boi": "villa_pool_l_cantilever",
    "biet_thu": "villa_pool_l_cantilever",
    "tp-nha-pho-phan-loai": "townhouse_left_fin",
    "nha_pho": "townhouse_left_fin",
    "tp-bo-cong-lam-go": "townhouse_curved_c_louver",
    "tp-4tang-khoi-ziczac": "townhouse_zigzag_c",
    "tp-san-rong-lam-go": "townhouse_stepped_forecourt",
    "tp-gara-hong-san-vuon": "townhouse_side_carport",
    "tp-cong-san-vuon": "townhouse_symmetric_gate",
    "tp-vuon-thuong-xanh": "townhouse_planter_vine",
    "tp-4tang-pergola-go": "townhouse_framed_pergola",
    "tp-3tang-tran-go-am": "townhouse_warm_soffit",
    "tp-mai-hien-lan-can-sat": "townhouse_awning_practical",
    "tp-nha-cap-4-mai-ngoi": "bungalow_transverse_gable_veranda",
    "nha_cap_4": "bungalow_transverse_gable_veranda",
    "tp-nha-cap-4-hien-dai": "bungalow_modular_flat",
    "tp-nha-vuon-xanh-mat": "garden_flat_pavilion_pond",
    "nha_vuon": "garden_flat_pavilion_pond",
    "tp-nha-vuon-mai-thoang": "garden_pitched_veranda",
    "tp-shophouse-thuong-mai": "shophouse_3bay_awnings",
    "shophouse": "shophouse_3bay_awnings",
    "tp-shophouse-kinh-doanh": "shophouse_urban_single",
    "tp-nha-pho-lien-ke-dong-bo": "rowhouse_terraced_4bay",
    "tp-nha-pho-lien-ke-row": "rowhouse_terraced_4bay",
    "nha_pho_lien_ke": "rowhouse_terraced_4bay",
    "tp-nha-tien-che-khung-thep": "prefab_front_gable_patio",
    "nha_tien_che": "prefab_front_gable_patio",
    "tp-nha-tien-che-chu-a": "prefab_gable_portico_clerestory",
    "tp-nha-container-modular": "container_corrugated_deck",
    "nha_container": "container_corrugated_deck",
    "tp-nha-tro-cho-thue": "boarding_corridor_5bay_tank",
    "tp-nha-tro-2-tang": "boarding_corridor_5bay_tank",
    "nha_tro": "boarding_corridor_5bay_tank",
    "tp-can-ho-dich-vu-ban-cong": "apartment_3bay_canopy",
    "tp-can-ho-dich-vu-5-tang": "apartment_3bay_canopy",
    "can_ho_dich_vu": "apartment_3bay_canopy",
}

_IMAGE_ARCHETYPE_HINTS: tuple[tuple[str, str], ...] = (
    ("glowing_modern_villa", "villa_multi_hip_portico"),
    ("biet_thu.png", "villa_pool_l_cantilever"),
    ("nha_pho.png", "townhouse_left_fin"),
    ("modern_four-story_townhouse_facade", "townhouse_curved_c_louver"),
    ("lush_terraces", "townhouse_zigzag_c"),
    ("lush_landscaping", "townhouse_stepped_forecourt"),
    ("rooftop_pergola", "townhouse_side_carport"),
    ("shophouse_facade", "shophouse_urban_single"),
    ("shophouse.png", "shophouse_3bay_awnings"),
    ("holographic_modern_gable", "prefab_gable_portico_clerestory"),
    ("nha_cap_4.png", "bungalow_transverse_gable_veranda"),
    ("nha_vuon.png", "garden_flat_pavilion_pond"),
    ("nha_pho_lien_ke.png", "rowhouse_terraced_4bay"),
    ("nha_tien_che.png", "prefab_front_gable_patio"),
    ("nha_container.png", "container_corrugated_deck"),
    ("nha_tro.png", "boarding_corridor_5bay_tank"),
    ("can_ho_dich_vu.png", "apartment_3bay_canopy"),
)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _safe_float(v: Any, default: float) -> float:
    try:
        n = float(v)
        return n if math.isfinite(n) else default
    except Exception:
        return default


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(round(float(v)))
    except Exception:
        return default


def _norm_hex(value: Any, fallback: str) -> str:
    s = str(value or "").strip()
    if s.startswith("#") and len(s) in (4, 7):
        return s.upper()
    return fallback.upper()


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, int(r))):02X}{max(0, min(255, int(g))):02X}{max(0, min(255, int(b))):02X}"


def resolve_builtin_web_asset_path(image_url: str | None) -> str | None:
    """Resolve a relative `/assets/...` built-in template image safely on disk.

    Rejects `data:`, `blob:`, `http://`, `https://`, or any path escaping
    `ai-architect/public/assets/`.
    """
    raw = str(image_url or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if low.startswith(("data:", "blob:", "http:", "https:", "file:")):
        return None
    if "?" in raw:
        raw = raw.split("?", 1)[0]
    if "#" in raw:
        raw = raw.split("#", 1)[0]
    raw = raw.replace("\\", "/")
    if not raw.startswith("/assets/"):
        return None
    rel = raw[len("/assets/"):].lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None
    assets_root = os.path.abspath(_WEB_PUBLIC_ASSETS_DIR)
    candidate = os.path.abspath(os.path.join(assets_root, rel))
    if not candidate.startswith(assets_root + os.sep):
        return None
    if os.path.isfile(candidate):
        return candidate
    return None


def analyze_reference_image_cv(image_path: str | None) -> dict[str, Any]:
    """Extract lightweight color, symmetry, roof profile, and component metrics from a local built-in image."""
    if not image_path or not os.path.isfile(image_path) or Image is None:
        return {}
    try:
        with Image.open(image_path) as im:
            im = im.convert("RGB")
            w, h = im.size
            thumb = im.resize((96, max(48, int(96 * h / max(1, w)))))
            tw, th = thumb.size
            pixels = list(thumb.get_flattened_data()) if hasattr(thumb, "get_flattened_data") else list(thumb.getdata())
            if not pixels:
                return {}
            # Top strip (sky / roof) vs middle strip (facade) vs bottom strip (plinth/yard)
            mid_pixels = pixels[int(len(pixels) * 0.30): int(len(pixels) * 0.70)]
            top_pixels = pixels[: int(len(pixels) * 0.25)]
            bot_pixels = pixels[int(len(pixels) * 0.75):]

            def _avg_warm_bright(pxs: list[tuple[int, int, int]]) -> tuple[str, float, float]:
                light_pxs = [p for p in pxs if (p[0] + p[1] + p[2]) / 3.0 > 135]
                dark_pxs = [p for p in pxs if (p[0] + p[1] + p[2]) / 3.0 < 95]
                pool = light_pxs if len(light_pxs) >= max(8, len(pxs) // 5) else pxs
                r = sum(p[0] for p in pool) / len(pool)
                g = sum(p[1] for p in pool) / len(pool)
                b = sum(p[2] for p in pool) / len(pool)
                dark_ratio = len(dark_pxs) / max(1, len(pxs))
                warmth = (r - b) / 255.0
                return _rgb_to_hex(int(r), int(g), int(b)), round(dark_ratio, 3), round(warmth, 3)

            facade_hex, mid_dark_ratio, warmth = _avg_warm_bright(mid_pixels)
            roof_pool = [p for p in top_pixels if (p[0] + p[1] + p[2]) / 3.0 < 120] or top_pixels
            rr = int(sum(p[0] for p in roof_pool) / len(roof_pool))
            rg = int(sum(p[1] for p in roof_pool) / len(roof_pool))
            rb = int(sum(p[2] for p in roof_pool) / len(roof_pool))
            roof_hex = _rgb_to_hex(rr, rg, rb)

            wood_pxs = [p for p in mid_pixels if p[0] > p[1] + 16 and p[1] > p[2] + 14 and 90 < p[0] < 230]
            stone_pxs = [p for p in bot_pixels if 55 <= (p[0] + p[1] + p[2]) / 3.0 <= 170 and abs(p[0] - p[2]) < 35]
            frame_pxs = [p for p in mid_pixels if (p[0] + p[1] + p[2]) / 3.0 < 72]

            def _avg_hex_or_none(pxs: list[tuple[int, int, int]]) -> str | None:
                if len(pxs) < 6:
                    return None
                n = len(pxs)
                return _rgb_to_hex(
                    int(sum(p[0] for p in pxs) / n),
                    int(sum(p[1] for p in pxs) / n),
                    int(sum(p[2] for p in pxs) / n),
                )

            # Sky color estimate for roof contour & silhouette symmetry
            sky_pts = [
                pixels[2],
                pixels[max(0, tw - 3)],
                pixels[max(0, tw // 2)],
            ]
            sky_r = sum(p[0] for p in sky_pts) / len(sky_pts)
            sky_g = sum(p[1] for p in sky_pts) / len(sky_pts)
            sky_b = sum(p[2] for p in sky_pts) / len(sky_pts)

            bins = 12
            bin_top_y = []
            for bi in range(bins):
                bx0 = int(((bi + 0.15) / bins) * tw)
                bx1 = int(((bi + 0.85) / bins) * tw)
                found_y = th * 0.45
                for y in range(int(th * 0.06), int(th * 0.55)):
                    fg = 0
                    for x in range(bx0, min(tw, bx1 + 1)):
                        p = pixels[y * tw + x]
                        if abs(p[0] - sky_r) + abs(p[1] - sky_g) + abs(p[2] - sky_b) > 46:
                            fg += 1
                    if fg >= max(2, int((bx1 - bx0 + 1) * 0.4)):
                        found_y = y
                        break
                bin_top_y.append(found_y / max(1, th))
            roof_drop_ratio = round(((bin_top_y[1] + bin_top_y[10]) * 0.5) - ((bin_top_y[5] + bin_top_y[6]) * 0.5), 3)

            # Mirror symmetry & dark left blade fin
            sym_diff = 0.0
            sym_cnt = 0
            dark_left = 0
            left_total = 0
            for y in range(int(th * 0.22), int(th * 0.78), 2):
                for x in range(int(tw * 0.15), int(tw * 0.48), 2):
                    pa = pixels[y * tw + x]
                    pb = pixels[y * tw + (tw - 1 - x)]
                    la = 0.299 * pa[0] + 0.587 * pa[1] + 0.114 * pa[2]
                    lb = 0.299 * pb[0] + 0.587 * pb[1] + 0.114 * pb[2]
                    sym_diff += abs(la - lb)
                    sym_cnt += 1
                for x in range(int(tw * 0.14), int(tw * 0.24)):
                    p = pixels[y * tw + x]
                    if (0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2]) < 85:
                        dark_left += 1
                    left_total += 1
            symmetry_score = round(max(0.0, 1.0 - (sym_diff / max(1, sym_cnt)) / 75.0), 3)
            has_left_fin_hint = (dark_left / max(1, left_total)) > 0.36

            # Horizontal floor slab / cornice band peaks
            row_e = [0.0] * th
            for y in range(max(1, int(th * 0.18)), min(th - 1, int(th * 0.84))):
                esum = 0.0
                for x in range(int(tw * 0.15), int(tw * 0.85), 2):
                    pa = pixels[(y + 1) * tw + x]
                    pb = pixels[(y - 1) * tw + x]
                    la = 0.299 * pa[0] + 0.587 * pa[1] + 0.114 * pa[2]
                    lb = 0.299 * pb[0] + 0.587 * pb[1] + 0.114 * pb[2]
                    esum += abs(la - lb)
                row_e[y] = esum
            mean_e = sum(row_e) / max(1, int(th * 0.66))
            bands = 0
            last_y = -99
            min_gap = max(4, int(th * 0.08))
            for y in range(int(th * 0.22), min(th - 1, int(th * 0.82))):
                if row_e[y] > mean_e * 1.4 and row_e[y] >= row_e[y - 1] and row_e[y] >= row_e[y + 1] and (y - last_y) >= min_gap:
                    bands += 1
                    last_y = y

            # Detect turquoise water pixels (pool / pond) or rich green foliage pixels
            pool_hits = sum(1 for (r, g, b) in bot_pixels if b > r + 25 and g > r + 15 and g > 110)
            green_hits = sum(1 for (r, g, b) in pixels if g > r + 15 and g > b + 12 and g > 70)
            wood_hits = len(wood_pxs)

            out: dict[str, Any] = {
                "width": w,
                "height": h,
                "aspect": round(w / max(1, h), 3),
                "thumb_size": [tw, th],
                "wall_hint_hex": facade_hex,
                "roof_hint_hex": roof_hex,
                "mid_dark_ratio": mid_dark_ratio,
                "warmth": warmth,
                "has_pool_hint": (pool_hits / max(1, len(bot_pixels))) > 0.04,
                "greenery_ratio": round(green_hits / max(1, len(pixels)), 3),
                "wood_ratio": round(wood_hits / max(1, len(mid_pixels)), 3),
                "roof_drop_ratio": roof_drop_ratio,
                "symmetry_score": symmetry_score,
                "horizontal_band_count": bands,
                "has_left_fin_hint": has_left_fin_hint,
            }
            wh = _avg_hex_or_none(wood_pxs)
            sh = _avg_hex_or_none(stone_pxs)
            fh = _avg_hex_or_none(frame_pxs)
            if wh:
                out["wood_hint_hex"] = wh
            if sh:
                out["stone_hint_hex"] = sh
            if fh:
                out["frame_hint_hex"] = fh
            return out
    except Exception:
        return {}


def load_reference_image_for_vlm(image_path: str | None, max_side: int = 640) -> dict[str, str] | None:
    """Return `{mime, data}` base64 dict for `advisors.chat_model(..., images=[...], vision=True)`."""
    if not image_path or not os.path.isfile(image_path):
        return None
    try:
        if Image is not None:
            with Image.open(image_path) as im:
                im = im.convert("RGB")
                w, h = im.size
                scale = min(1.0, float(max_side) / float(max(w, h, 1)))
                if scale < 0.99:
                    im = im.resize((max(64, int(w * scale)), max(64, int(h * scale))))
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=82, optimize=True)
                return {
                    "mime": "image/jpeg",
                    "data": base64.b64encode(buf.getvalue()).decode("ascii"),
                }
        with open(image_path, "rb") as f:
            raw = f.read()
        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        return {"mime": mime, "data": base64.b64encode(raw).decode("ascii")}
    except Exception:
        return None


def resolve_archetype_id(
    template_id: str | None,
    house_type_id: str | None,
    image_url: str | None = None,
    flat: dict[str, Any] | None = None,
    custom_facade_spec: dict[str, Any] | None = None,
) -> str:
    """Resolve the exact geometric archetype id from templateId, houseTypeId, or asset URL."""
    if isinstance(custom_facade_spec, dict) and custom_facade_spec:
        return "custom_uploaded_facade"
    tid = str(template_id or "").strip()
    if tid.startswith("custom-tpl-"):
        return "custom_uploaded_facade"
    if tid in _TEMPLATE_ARCHETYPE_MAP:
        return _TEMPLATE_ARCHETYPE_MAP[tid]
    tid_norm = tid.lower().replace("-", "_")
    if tid_norm in _TEMPLATE_ARCHETYPE_MAP:
        return _TEMPLATE_ARCHETYPE_MAP[tid_norm]
    hid = str(house_type_id or "").strip()
    hid_norm = hid.lower().replace("-", "_")
    if hid in _TEMPLATE_ARCHETYPE_MAP:
        return _TEMPLATE_ARCHETYPE_MAP[hid]
    if hid_norm in _TEMPLATE_ARCHETYPE_MAP:
        return _TEMPLATE_ARCHETYPE_MAP[hid_norm]
    img_low = str(image_url or "").strip().lower()
    for needle, arch_id in _IMAGE_ARCHETYPE_HINTS:
        if needle in img_low:
            return arch_id

    f = flat or {}
    roof_kind = str(f.get("roofKind") or "").lower()
    if hid_norm == "biet_thu" and roof_kind in ("japanese", "hip", "thai"):
        return "villa_multi_hip_portico"
    if hid_norm == "biet_thu":
        return "villa_pool_l_cantilever"
    if hid_norm == "nha_cap_4":
        return "bungalow_transverse_gable_veranda"
    if hid_norm == "nha_vuon":
        return "garden_flat_pavilion_pond"
    if hid_norm == "shophouse":
        return "shophouse_3bay_awnings"
    if hid_norm == "nha_pho_lien_ke":
        return "rowhouse_terraced_4bay"
    if hid_norm == "nha_tien_che":
        return "prefab_front_gable_patio"
    if hid_norm == "nha_container":
        return "container_corrugated_deck"
    if hid_norm == "nha_tro":
        return "boarding_corridor_5bay_tank"
    if hid_norm == "can_ho_dich_vu":
        return "apartment_3bay_canopy"
    return "townhouse_left_fin"


# ---------------------------------------------------------------------------
# Element emitters (1-to-1 coordinate convention: meters, Y-up, +Z = front)
# ---------------------------------------------------------------------------

def _box(
    part_id: str,
    mat_kind: str,
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    floor: int = 1,
    tag: str | None = None,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    wireframe: bool = False,
    intrinsic: bool = False,
    color_hex: str | None = None,
) -> dict[str, Any]:
    el: dict[str, Any] = {
        "kind": "box",
        "partId": part_id,
        "matKind": mat_kind,
        "pos": [round(cx, 4), round(y0 + sy * 0.5, 4), round(cz, 4)],
        "size": [round(max(0.02, sx), 4), round(max(0.02, sy), 4), round(max(0.02, sz), 4)],
        "floor": int(floor),
    }
    if tag:
        el["tag"] = tag
    if abs(rot_x) > 1e-4:
        el["rotX"] = round(rot_x, 5)
    if abs(rot_y) > 1e-4:
        el["rotY"] = round(rot_y, 5)
    if abs(rot_z) > 1e-4:
        el["rotZ"] = round(rot_z, 5)
    if wireframe:
        el["wireframe"] = True
    if intrinsic:
        el["intrinsic"] = True
    if color_hex:
        el["colorHex"] = color_hex
    return el


def _cyl(
    part_id: str,
    mat_kind: str,
    cx: float,
    y0: float,
    cz: float,
    r_top: float,
    r_bot: float,
    h: float,
    *,
    floor: int = 1,
    tag: str | None = None,
    radial: int = 12,
    rot_x: float = 0.0,
    rot_z: float = 0.0,
    intrinsic: bool = False,
    color_hex: str | None = None,
) -> dict[str, Any]:
    el: dict[str, Any] = {
        "kind": "cylinder",
        "partId": part_id,
        "matKind": mat_kind,
        "pos": [round(cx, 4), round(y0 + h * 0.5, 4), round(cz, 4)],
        "rTop": round(max(0.015, r_top), 4),
        "rBot": round(max(0.015, r_bot), 4),
        "h": round(max(0.02, h), 4),
        "radial": int(max(6, radial)),
        "floor": int(floor),
    }
    if tag:
        el["tag"] = tag
    if abs(rot_x) > 1e-4:
        el["rotX"] = round(rot_x, 5)
    if abs(rot_z) > 1e-4:
        el["rotZ"] = round(rot_z, 5)
    if intrinsic:
        el["intrinsic"] = True
    if color_hex:
        el["colorHex"] = color_hex
    return el


def _curved_slab(
    part_id: str,
    mat_kind: str,
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    floor: int = 1,
    corner_r: float = 0.85,
    right_front: bool = True,
    right_back: bool = True,
    left_front: bool = False,
    left_back: bool = False,
    tag: str | None = None,
    intrinsic: bool = False,
) -> dict[str, Any]:
    el: dict[str, Any] = {
        "kind": "curved_corner_slab",
        "partId": part_id,
        "matKind": mat_kind,
        "pos": [round(cx, 4), round(y0 + sy * 0.5, 4), round(cz, 4)],
        "size": [round(max(0.1, sx), 4), round(max(0.04, sy), 4), round(max(0.1, sz), 4)],
        "cornerR": round(_clamp(corner_r, 0.15, min(sx, sz) * 0.45), 4),
        "corners": {
            "rf": bool(right_front),
            "rb": bool(right_back),
            "lf": bool(left_front),
            "lb": bool(left_back),
        },
        "floor": int(floor),
    }
    if tag:
        el["tag"] = tag
    if intrinsic:
        el["intrinsic"] = True
    return el


def _hip_roof(
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
    ridge_h: float,
    *,
    overhang: float = 0.52,
    floor: int = 99,
    part_id: str = "roof",
    mat_kind: str = "roof",
    tag: str = "roof_hip",
    intrinsic: bool = False,
) -> dict[str, Any]:
    return {
        "kind": "hip_roof",
        "partId": part_id,
        "matKind": mat_kind,
        "pos": [round(cx, 4), round(y0, 4), round(cz, 4)],
        "size": [round(sx + overhang * 2.0, 4), round(max(0.35, ridge_h), 4), round(sz + overhang * 2.0, 4)],
        "baseSize": [round(sx, 4), round(sz, 4)],
        "overhang": round(overhang, 4),
        "floor": int(floor),
        "tag": tag,
        "intrinsic": bool(intrinsic),
    }


def _gable_roof(
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
    ridge_h: float,
    *,
    overhang: float = 0.45,
    ridge_axis: str = "x",
    floor: int = 99,
    part_id: str = "roof",
    mat_kind: str = "roof",
    tag: str = "roof_gable",
    intrinsic: bool = False,
) -> dict[str, Any]:
    return {
        "kind": "gable_roof",
        "partId": part_id,
        "matKind": mat_kind,
        "pos": [round(cx, 4), round(y0, 4), round(cz, 4)],
        "size": [round(sx + overhang * 2.0, 4), round(max(0.45, ridge_h), 4), round(sz + overhang * 2.0, 4)],
        "baseSize": [round(sx, 4), round(sz, 4)],
        "overhang": round(overhang, 4),
        "ridgeAxis": "z" if str(ridge_axis).lower() == "z" else "x",
        "floor": int(floor),
        "tag": tag,
        "intrinsic": bool(intrinsic),
    }


# ---------------------------------------------------------------------------
# Reusable sub-assemblies
# ---------------------------------------------------------------------------

def _add_plinth_yard(
    elems: list[dict[str, Any]],
    lot_w: float,
    lot_d: float,
    *,
    with_driveway: bool = True,
    driveway_side: str = "right",
    driveway_w: float = 2.6,
    paving_hex: str | None = None,
) -> None:
    elems.append(_box("plinth", "yard", 0.0, -0.14, 0.0, lot_w, 0.14, lot_d, floor=0, tag="yard_turf"))
    # Front stone walkway / courtyard pad
    elems.append(_box("plinth", "stone", 0.0, -0.02, lot_d * 0.24, lot_w * 0.92, 0.06, lot_d * 0.46, floor=0, tag="front_court", color_hex=paving_hex))
    if with_driveway:
        dx = (lot_w * 0.5 - driveway_w * 0.5 - 0.35) if driveway_side == "right" else (-lot_w * 0.5 + driveway_w * 0.5 + 0.35)
        elems.append(_box("plinth", "stone", dx, 0.00, 0.05 * lot_d, driveway_w, 0.05, lot_d * 0.78, floor=0, tag="driveway"))


def _add_louvers(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    span_w: float,
    h: float,
    *,
    floor: int = 1,
    slat_w: float = 0.07,
    slat_d: float = 0.12,
    spacing: float = 0.22,
    tag: str = "louver",
    intrinsic: bool = False,
) -> None:
    count = max(3, int(round(span_w / max(0.12, spacing))))
    step = span_w / max(1, count - 1) if count > 1 else 0.0
    x_start = cx - span_w * 0.5
    for i in range(count):
        elems.append(_box(
            "louvers",
            "wood",
            x_start + i * step,
            y0,
            cz,
            slat_w,
            h,
            slat_d,
            floor=floor,
            tag=tag,
            intrinsic=intrinsic,
        ))


def _add_planter_vines(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    span_w: float,
    *,
    floor: int = 1,
    hanging_vines: bool = True,
    shrub_count: int = 3,
    intrinsic: bool = False,
) -> None:
    elems.append(_box("planter", "concrete", cx, y0, cz, span_w, 0.34, 0.42, floor=floor, tag="planter_box", intrinsic=intrinsic))
    elems.append(_box("greenery", "soil", cx, y0 + 0.30, cz, max(0.2, span_w - 0.14), 0.06, 0.30, floor=floor, intrinsic=intrinsic))
    n = max(2, shrub_count)
    for i in range(n):
        frac = (i + 0.5) / n - 0.5
        px = cx + frac * max(0.4, span_w - 0.35)
        r = 0.20 + (i % 2) * 0.06
        elems.append(_cyl("greenery", "foliage", px, y0 + 0.32, cz, r * 0.72, r, 0.38, floor=floor, radial=8, intrinsic=intrinsic))
    if hanging_vines:
        vn = max(3, int(round(span_w / 0.55)))
        for j in range(vn):
            frac = (j + 0.5) / vn - 0.5
            vx = cx + frac * max(0.3, span_w - 0.25)
            vh = 0.42 + (j % 3) * 0.16
            elems.append(_box("greenery", "foliage", vx, y0 - vh + 0.22, cz + 0.19, 0.08, vh, 0.06, floor=floor, tag="vine", intrinsic=intrinsic))


def _add_pergola(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
    *,
    floor: int = 99,
    mat_kind: str = "wood",
    with_posts: bool = True,
    post_h: float = 2.6,
    rafters: int = 7,
    with_vines: bool = False,
    intrinsic: bool = False,
) -> None:
    if with_posts:
        for dx in (-sx * 0.46, sx * 0.46):
            for dz in (-sz * 0.44, sz * 0.44):
                elems.append(_box("pergola", mat_kind, cx + dx, y0, cz + dz, 0.14, post_h, 0.14, floor=floor, intrinsic=intrinsic))
        beam_y = y0 + post_h
    else:
        beam_y = y0
    # Perimeter frame beams
    elems.append(_box("pergola", mat_kind, cx, beam_y, cz + sz * 0.45, sx, 0.18, 0.14, floor=floor, intrinsic=intrinsic))
    elems.append(_box("pergola", mat_kind, cx, beam_y, cz - sz * 0.45, sx, 0.18, 0.14, floor=floor, intrinsic=intrinsic))
    elems.append(_box("pergola", mat_kind, cx - sx * 0.46, beam_y, cz, 0.14, 0.18, sz, floor=floor, intrinsic=intrinsic))
    elems.append(_box("pergola", mat_kind, cx + sx * 0.46, beam_y, cz, 0.14, 0.18, sz, floor=floor, intrinsic=intrinsic))
    # Cross slats
    cnt = max(4, rafters)
    for i in range(cnt):
        frac = (i + 0.5) / cnt - 0.5
        rx = cx + frac * (sx * 0.86)
        elems.append(_box("pergola", mat_kind, rx, beam_y + 0.04, cz, 0.07, 0.12, sz * 0.94, floor=floor, tag="pergola_slat", intrinsic=intrinsic))
    if with_vines:
        elems.append(_box("greenery", "foliage", cx, beam_y + 0.14, cz, sx * 0.84, 0.16, sz * 0.82, floor=floor, tag="pergola_canopy", intrinsic=intrinsic))


def _add_tree(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    *,
    scale: float = 1.0,
    bonsai: bool = False,
    floor: int = 0,
    tree_id: str | None = None,
) -> None:
    eff_floor = 0 if (int(floor) <= 1 and float(y0) < 1.0) else int(floor)
    tid = tree_id or f"ext_tree_{len(elems)}"
    tree_parts: list[dict[str, Any]] = []
    if bonsai:
        # Multi-tier sculpted bonsai pine + boulder
        tree_parts.append(_cyl("greenery", "stone", cx - 0.45 * scale, y0, cz + 0.25 * scale, 0.42 * scale, 0.55 * scale, 0.48 * scale, floor=eff_floor, tag="exterior_tree", radial=8))
        tree_parts.append(_cyl("greenery", "wood", cx, y0, cz, 0.11 * scale, 0.19 * scale, 1.55 * scale, floor=eff_floor, tag="exterior_tree", radial=8, rot_z=0.14))
        tree_parts.append(_cyl("greenery", "wood", cx + 0.28 * scale, y0 + 0.95 * scale, cz + 0.05 * scale, 0.06 * scale, 0.10 * scale, 0.95 * scale, floor=eff_floor, tag="exterior_tree", radial=8, rot_z=-0.52))
        tiers = [
            (cx - 0.25 * scale, y0 + 1.25 * scale, cz + 0.1 * scale, 0.65 * scale, 0.36 * scale),
            (cx + 0.48 * scale, y0 + 1.58 * scale, cz - 0.05 * scale, 0.58 * scale, 0.34 * scale),
            (cx + 0.05 * scale, y0 + 1.95 * scale, cz, 0.78 * scale, 0.42 * scale),
        ]
        for tx, ty, tz, rad, th in tiers:
            tree_parts.append(_cyl("greenery", "foliage", tx, ty, tz, rad * 0.82, rad, th, floor=eff_floor, tag="exterior_tree", radial=10))
    else:
        tree_parts.append(_cyl("greenery", "wood", cx, y0, cz, 0.09 * scale, 0.14 * scale, 1.9 * scale, floor=eff_floor, tag="exterior_tree", radial=8))
        tree_parts.append(_cyl("greenery", "foliage", cx, y0 + 1.65 * scale, cz, 0.55 * scale, 0.92 * scale, 1.45 * scale, floor=eff_floor, tag="exterior_tree", radial=10))
        tree_parts.append(_cyl("greenery", "foliage", cx + 0.25 * scale, y0 + 2.45 * scale, cz - 0.12 * scale, 0.38 * scale, 0.68 * scale, 1.05 * scale, floor=eff_floor, tag="exterior_tree", radial=10))
    for part in tree_parts:
        part["treeId"] = tid
        elems.append(part)


def _enforce_exterior_trees_outside_house(
    elems: list[dict[str, Any]],
    core_box: dict[str, float],
    width: float,
    depth: float,
) -> None:
    """Guarantee every exterior tree trunk and foliage canopy sits strictly outside ground-floor walls."""
    min_x = float(core_box["cx"]) - float(core_box["sx"]) * 0.5
    max_x = float(core_box["cx"]) + float(core_box["sx"]) * 0.5
    min_z = float(core_box["cz"]) - float(core_box["sz"]) * 0.5
    max_z = float(core_box["cz"]) + float(core_box["sz"]) * 0.5

    for el in elems:
        if int(el.get("floor") or 1) != 1:
            continue
        if el.get("partId") not in ("wall", "column", "interior", "stairs"):
            continue
        if el.get("tag") in ("party_wall", "front_wall"):
            continue
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        sz = el.get("size") or [0.0, 0.0, 0.0]
        if len(pos) >= 3 and len(sz) >= 3:
            min_x = min(min_x, float(pos[0]) - float(sz[0]) * 0.5)
            max_x = max(max_x, float(pos[0]) + float(sz[0]) * 0.5)
            min_z = min(min_z, float(pos[2]) - float(sz[2]) * 0.5)
            max_z = max(max_z, float(pos[2]) + float(sz[2]) * 0.5)

    # Also protect against zero-width degenerate box
    if max_x - min_x < 1.5:
        min_x, max_x = -float(width) * 0.5, float(width) * 0.5
    if max_z - min_z < 1.5:
        min_z, max_z = -float(depth) * 0.5, float(depth) * 0.5

    clusters: dict[str, list[dict[str, Any]]] = {}
    untagged_wood: list[dict[str, Any]] = []
    untagged_parts: list[dict[str, Any]] = []

    for el in elems:
        if el.get("partId") != "greenery":
            continue
        tag = str(el.get("tag") or "")
        if tag in ("pergola_canopy", "vine"):
            continue
        fl = int(el.get("floor") or 0)
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        if fl >= 2 or float(pos[1]) >= 3.2:
            continue
        tid = el.get("treeId")
        if tid:
            clusters.setdefault(str(tid), []).append(el)
        elif str(el.get("matKind") or "") == "wood":
            untagged_wood.append(el)
        else:
            untagged_parts.append(el)

    for idx, w_el in enumerate(untagged_wood):
        wx, wz = float(w_el["pos"][0]), float(w_el["pos"][2])
        grp = [w_el]
        remaining: list[dict[str, Any]] = []
        for p_el in untagged_parts:
            px, pz = float(p_el["pos"][0]), float(p_el["pos"][2])
            if math.hypot(px - wx, pz - wz) <= 1.45:
                grp.append(p_el)
            else:
                remaining.append(p_el)
        untagged_parts = remaining
        clusters[f"_untagged_{idx}"] = grp

    for grp in clusters.values():
        trunks = [e for e in grp if str(e.get("matKind") or "") == "wood"]
        anchor = trunks[0] if trunks else grp[0]
        tx, tz = float(anchor["pos"][0]), float(anchor["pos"][2])
        max_rad = max([float(e.get("rBot") or 0.45) for e in grp] + [0.75])
        clearance = max(1.05, max_rad + 0.22)

        in_x = (min_x - clearance) < tx < (max_x + clearance)
        in_z = (min_z - clearance) < tz < (max_z + clearance)
        if not (in_x and in_z):
            continue

        candidates = [
            (tx, max_z + clearance + 0.18, 0.85),  # Front yard (preferred)
            (max_x + clearance + 0.18, tz, 0.90),  # Right side yard
            (min_x - clearance - 0.18, tz, 0.90),  # Left side yard
            (tx, min_z - clearance - 0.18, 1.15),  # Back yard
        ]
        best_x, best_z, _ = min(
            candidates,
            key=lambda c: math.hypot(c[0] - tx, c[1] - tz) * c[2],
        )
        dx = best_x - tx
        dz = best_z - tz
        for e in grp:
            e["pos"] = [
                round(float(e["pos"][0]) + dx, 4),
                round(float(e["pos"][1]), 4),
                round(float(e["pos"][2]) + dz, 4),
            ]
            e["floor"] = 0


def _add_pool(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
) -> None:
    elems.append(_box("plinth", "stone", cx, y0, cz, sx + 0.45, 0.14, sz + 0.45, floor=0, tag="pool_coping", intrinsic=True))
    elems.append(_box("water", "water", cx, y0 + 0.08, cz, sx, 0.08, sz, floor=0, tag="infinity_pool", intrinsic=True))


def _add_facade_glazing_bay(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    w: float,
    h: float,
    *,
    floor: int = 1,
    door: bool = False,
    french_grid: bool = False,
    door_style: str = "glass-sliding",
    window_style: str = "modern-alu",
) -> None:
    part_id = "door" if door else "window"
    frame_t = 0.08
    elems.append(_box(part_id, "glass", cx, y0 + 0.04, cz, max(0.4, w - 0.12), max(0.5, h - 0.08), 0.08, floor=floor))
    # Outer aluminum frame
    elems.append(_box("frame", "frame", cx, y0 + h - frame_t * 0.5, cz + 0.02, w, frame_t, 0.11, floor=floor))
    elems.append(_box("frame", "frame", cx, y0 + frame_t * 0.5, cz + 0.02, w, frame_t, 0.11, floor=floor))
    elems.append(_box("frame", "frame", cx - w * 0.5 + frame_t * 0.5, y0, cz + 0.02, frame_t, h, 0.11, floor=floor))
    elems.append(_box("frame", "frame", cx + w * 0.5 - frame_t * 0.5, y0, cz + 0.02, frame_t, h, 0.11, floor=floor))
    # Projecting architectural drip-cap header lintel + raised window sill
    elems.append(_box("frame", "frame", cx, y0 + h + 0.01, cz + 0.05, w + 0.10, 0.05, 0.14, floor=floor, tag="window_drip_cap"))
    if not door and h < 2.25:
        elems.append(_box("cornice", "cornice", cx, y0 - 0.04, cz + 0.05, w + 0.14, 0.06, 0.16, floor=floor, tag="window_sill"))
    if door or french_grid or window_style == "grid-french" or door_style in ("glass-sliding", "french-double"):
        elems.append(_box("frame", "frame", cx, y0, cz + 0.03, 0.05, h, 0.10, floor=floor))
    if w >= 2.2:
        for side in (-1.0, 1.0):
            elems.append(_box("frame", "frame", cx + side * w * 0.18, y0, cz + 0.03, 0.045, h, 0.10, floor=floor))
    if french_grid or window_style == "grid-french":
        for frac in (0.33, 0.66):
            elems.append(_box("frame", "frame", cx, y0 + h * frac, cz + 0.03, w, 0.04, 0.10, floor=floor))


def _add_railing(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    span_w: float,
    *,
    floor: int = 2,
    style: str = "glass",
    rail_h: float = 0.95,
    include_sides: float = 0.0,
) -> None:
    if style == "balustrade":
        elems.append(_box("railing", "cornice", cx, y0, cz, span_w + 0.08, 0.12, 0.18, floor=floor, tag="balustrade_railing"))
        elems.append(_box("railing", "cornice", cx, y0 + rail_h - 0.13, cz, span_w + 0.06, 0.09, 0.16, floor=floor, tag="balustrade_railing"))
        elems.append(_box("railing", "cornice", cx, y0 + rail_h - 0.04, cz, span_w + 0.12, 0.05, 0.20, floor=floor, tag="balustrade_railing"))
        bal_cnt = max(4, min(14, int(round(span_w / 0.30))))
        for i in range(bal_cnt):
            frac = (i + 0.5) / bal_cnt - 0.5
            bx = cx + frac * max(0.3, span_w - 0.24)
            elems.append(_cyl("railing", "cornice", bx, y0 + rail_h * 0.5, cz, 0.055, 0.072, max(0.45, rail_h - 0.18), floor=floor, radial=8, tag="balustrade_railing"))
        for side in (-1.0, 1.0):
            px = cx + side * span_w * 0.5
            elems.append(_box("railing", "cornice", px, y0, cz, 0.18, rail_h + 0.04, 0.18, floor=floor, tag="balustrade_railing"))
            elems.append(_box("railing", "stone", px, y0 + rail_h + 0.04, cz, 0.22, 0.05, 0.22, floor=floor, tag="balustrade_railing"))
    elif style == "iron":
        elems.append(_box("railing", "frame", cx, y0 + 0.05, cz, span_w, 0.04, 0.05, floor=floor))
        elems.append(_box("railing", "frame", cx, y0 + rail_h - 0.05, cz, span_w + 0.04, 0.055, 0.065, floor=floor))
        for side in (-1.0, 1.0):
            elems.append(_box("railing", "frame", cx + side * span_w * 0.5, y0, cz, 0.06, rail_h, 0.06, floor=floor))
        bars = max(4, int(round(span_w / 0.24)))
        for i in range(bars):
            frac = (i + 0.5) / bars - 0.5
            elems.append(_box("railing", "frame", cx + frac * (span_w - 0.1), y0 + 0.05, cz, 0.03, rail_h - 0.05, 0.03, floor=floor))
    else:
        # Bottom U-channel aluminum shoe + stanchion posts + tempered glass + slim handrail
        elems.append(_box("railing", "frame", cx, y0, cz, span_w + 0.04, 0.07, 0.08, floor=floor, tag="railing_shoe"))
        elems.append(_box("railing", "railing_glass", cx, y0 + 0.06, cz, span_w, max(0.45, rail_h - 0.10), 0.04, floor=floor))
        elems.append(_box("railing", "frame", cx, y0 + rail_h - 0.04, cz, span_w + 0.06, 0.05, 0.07, floor=floor))
        post_cnt = max(2, min(6, int(round(span_w / 1.8)) + 1))
        for pi in range(post_cnt):
            frac = (pi / max(1, post_cnt - 1)) - 0.5
            elems.append(_box("railing", "frame", cx + frac * span_w, y0, cz, 0.05, rail_h, 0.06, floor=floor, tag="railing_post"))
        if include_sides > 0.1:
            for side in (-1.0, 1.0):
                sx_pos = cx + side * span_w * 0.5
                sc_z = cz - include_sides * 0.5
                elems.append(_box("railing", "frame", sx_pos, y0, sc_z, 0.08, 0.07, include_sides, floor=floor, tag="railing_shoe"))
                elems.append(_box("railing", "railing_glass", sx_pos, y0 + 0.06, sc_z, 0.04, max(0.45, rail_h - 0.10), include_sides, floor=floor))
                elems.append(_box("railing", "frame", sx_pos, y0 + rail_h - 0.04, sc_z, 0.07, 0.05, include_sides, floor=floor))


def _add_portico_columns(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    span_w: float,
    col_h: float,
    *,
    style: str = "round_classical",
    floor: int = 1,
) -> None:
    """Add classical round, modern square, or double-height portico entrance columns + entablature."""
    if style == "none" or span_w < 1.2:
        return
    eff_h = min(col_h * 1.9, 6.8) if style == "double_height" else col_h
    col_span = max(1.6, min(span_w - 0.35, max(2.2, span_w * 0.52)))
    for side in (-1.0, 1.0):
        px = cx + side * col_span * 0.5
        if style in ("round_classical", "double_height"):
            ped_h = 0.32
            cap_h = 0.20
            shaft_h = max(1.6, eff_h - ped_h - cap_h)
            elems.append(_box("column", "stone", px, y0, cz, 0.42, ped_h, 0.42, floor=floor, tag="portico_column", intrinsic=True))
            elems.append(_cyl("column", "cornice", px, y0 + ped_h + shaft_h * 0.5, cz, 0.15, 0.18, shaft_h, floor=floor, radial=12, tag="portico_column", intrinsic=True))
            elems.append(_box("cornice", "cornice", px, y0 + ped_h + shaft_h, cz, 0.44, cap_h, 0.44, floor=floor, tag="portico_column", intrinsic=True))
        else:
            elems.append(_box("column", "wall", px, y0, cz, 0.34, eff_h, 0.34, floor=floor, tag="portico_column", intrinsic=True))
    lintel_w = col_span + 0.72
    elems.append(_box("cornice", "cornice", cx, y0 + eff_h - 0.12, cz - 0.18, lintel_w, 0.28, 0.95, floor=floor, tag="portico_entablature", intrinsic=True))
    if style in ("round_classical", "double_height"):
        elems.append(_box("cornice", "cornice", cx, y0 + eff_h + 0.16, cz - 0.14, lintel_w * 0.86, 0.18, 0.86, floor=floor, tag="portico_entablature", intrinsic=True))
    # Front portico steps
    elems.append(_box("plinth", "stone", cx, 0.0, cz + 0.32, col_span + 0.9, 0.12, 0.75, floor=0, tag="portico_steps"))
    elems.append(_box("plinth", "stone", cx, 0.12, cz + 0.08, col_span + 0.7, 0.08, 0.55, floor=0, tag="portico_steps"))


def _add_cornice_bands(
    elems: list[dict[str, Any]],
    cx: float,
    cz: float,
    sx: float,
    sz: float,
    floors: int,
    floor_h: float,
    plinth_y: float = 0.20,
) -> None:
    """Add 2-step stringcourse cornice moldings at each floor and 3-tier crown entablature."""
    for f in range(1, floors + 1):
        level_top = plinth_y + f * floor_h
        is_crown = f == floors
        if is_crown:
            elems.append(_box("cornice", "cornice", cx, level_top - 0.24, cz, sx + 0.18, 0.10, sz + 0.18, floor=f, tag="floor_cornice", intrinsic=True))
            elems.append(_box("cornice", "cornice", cx, level_top - 0.14, cz, sx + 0.28, 0.08, sz + 0.28, floor=f, tag="floor_cornice", intrinsic=True))
            elems.append(_box("cornice", "cornice", cx, level_top - 0.06, cz, sx + 0.38, 0.06, sz + 0.38, floor=f, tag="floor_cornice", intrinsic=True))
        else:
            elems.append(_box("cornice", "cornice", cx, level_top - 0.19, cz, sx + 0.14, 0.13, sz + 0.14, floor=f, tag="floor_cornice", intrinsic=True))
            elems.append(_box("cornice", "cornice", cx, level_top - 0.06, cz, sx + 0.24, 0.05, sz + 0.24, floor=f, tag="floor_cornice", intrinsic=True))


def _add_arched_header_trim(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    bay_w: float,
    bay_h: float,
    *,
    floor: int = 1,
    with_pilasters: bool = True,
    with_arches: bool = True,
) -> None:
    """Add stepped classical/Indochine arch header molding + keystone + 3-part flanked pilasters."""
    arch_y = y0 + bay_h - 0.18
    if with_arches:
        elems.append(_box("cornice", "cornice", cx, arch_y, cz + 0.02, bay_w + 0.26, 0.12, 0.14, floor=floor, tag="arch_trim", intrinsic=True))
        elems.append(_box("cornice", "cornice", cx, arch_y + 0.12, cz + 0.03, bay_w * 0.72, 0.12, 0.16, floor=floor, tag="arch_trim", intrinsic=True))
        elems.append(_box("cornice", "cornice", cx, arch_y + 0.24, cz + 0.04, max(0.24, bay_w * 0.24), 0.16, 0.19, floor=floor, tag="arch_trim", intrinsic=True))
    if with_pilasters:
        offset = bay_w * 0.5 + 0.18
        pil_h = max(1.4, bay_h + 0.12)
        for side in (-1.0, 1.0):
            px = cx + side * offset
            elems.append(_box("cornice", "cornice", px, y0 + 0.02, cz, 0.24, 0.20, 0.18, floor=floor, tag="facade_pilaster", intrinsic=True))
            elems.append(_box("cornice", "cornice", px, y0 + 0.22, cz, 0.17, max(0.9, pil_h - 0.34), 0.14, floor=floor, tag="facade_pilaster", intrinsic=True))
            elems.append(_box("cornice", "cornice", px, y0 + pil_h - 0.12, cz, 0.24, 0.16, 0.18, floor=floor, tag="facade_pilaster", intrinsic=True))


def _add_entrance_sconces_and_gate(
    elems: list[dict[str, Any]],
    cx: float,
    plinth_y: float,
    z_front: float,
    span_w: float,
    floor_h: float,
    depth: float,
    *,
    gate_style: str = "modern-slat",
    add_sconces: bool = True,
    add_gate: bool = False,
) -> None:
    """Add warm exterior Ground Floor entrance sconces and/or framed front gate pillars."""
    if add_sconces and not any(e.get("tag") == "entrance_sconce" for e in elems):
        sconce_y = plinth_y + min(2.15, floor_h * 0.62)
        offset_x = _clamp(span_w * 0.28, 0.9, 2.4)
        for side in (-1.0, 1.0):
            elems.append(_cyl("light", "emissive", cx + side * offset_x, sconce_y, z_front + 0.08, 0.065, 0.075, 0.26, floor=1, radial=8, tag="entrance_sconce"))
    gs = str(gate_style or "modern-slat").lower()
    if add_gate and gs not in ("none", "open-none") and not any(e.get("partId") == "gate" for e in elems):
        gz = depth * 0.5 + 1.45
        gw = max(2.2, span_w * 0.62)
        elems.append(_box("gate", "frame", 0.0, 0.18, gz, gw, 1.82, 0.10, floor=0, tag="gate_leaf", intrinsic=True))
        for side in (-1.0, 1.0):
            px = side * (gw * 0.5 + 0.22)
            elems.append(_box("column", "stone", px, 0.0, gz, 0.40, 2.15, 0.40, floor=0, tag="gate_pillar", intrinsic=True))
            elems.append(_box("cornice", "cornice", px, 2.15, gz, 0.48, 0.10, 0.48, floor=0, tag="gate_pillar", intrinsic=True))


def _add_canopy_with_soffit(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
    *,
    floor: int = 99,
    part_id: str = "roof",
    thickness: float = 0.28,
    warm_soffit: bool = True,
    downlights: int = 3,
    led_strip: bool = False,
    intrinsic: bool = False,
) -> None:
    elems.append(_box(part_id, "roof", cx, y0, cz, sx, thickness, sz, floor=floor, tag="cantilever_slab", intrinsic=intrinsic))
    if warm_soffit:
        elems.append(_box("soffit", "soffit", cx, y0 - 0.03, cz + sz * 0.02, max(0.3, sx - 0.16), 0.04, max(0.3, sz - 0.16), floor=floor, tag="wood_soffit", intrinsic=intrinsic))
    if downlights > 0:
        for i in range(downlights):
            frac = (i + 0.5) / downlights - 0.5
            lx = cx + frac * max(0.4, sx * 0.72)
            elems.append(_cyl("light", "emissive", lx, y0 - 0.05, cz + sz * 0.34, 0.06, 0.06, 0.03, floor=floor, radial=8))
    if led_strip:
        elems.append(_box("light", "emissive", cx, y0 - 0.02, cz + sz * 0.49, sx * 0.96, 0.035, 0.04, floor=floor, tag="led_eaves"))


def _add_user_rooftop(
    elems: list[dict[str, Any]],
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sz: float,
    roof_kind: str,
    *,
    overhang: float = 0.52,
    ridge_h: float = 2.0,
    ridge_axis: str = "x",
    intrinsic: bool = False,
) -> None:
    rk = str(roof_kind or "flat").lower()
    if rk == "mansard":
        elems.append(_box("cornice", "cornice", cx, y0, cz, sx + 0.36, 0.18, sz + 0.36, floor=99, tag="mansard_roof", intrinsic=intrinsic))
        elems.append(_box("roof", "roof", cx, y0 + 0.18, cz, sx + 0.10, 0.72, sz + 0.10, floor=99, tag="mansard_roof", intrinsic=intrinsic))
        elems.append(_box("roof", "roof", cx, y0 + 0.90, cz, max(2.2, sx - 0.55), 0.76, max(3.0, sz - 0.55), floor=99, tag="mansard_roof", intrinsic=intrinsic))
        elems.append(_box("cornice", "cornice", cx, y0 + 1.66, cz, max(2.3, sx - 0.48), 0.12, max(3.1, sz - 0.48), floor=99, tag="mansard_roof", intrinsic=intrinsic))
        # Central classical front dormer window accent
        dorm_z = cz + sz * 0.5 + 0.04
        elems.append(_box("cornice", "cornice", cx, y0 + 0.32, dorm_z, min(1.55, sx * 0.32), 1.05, 0.32, floor=99, tag="mansard_roof", intrinsic=intrinsic))
        elems.append(_box("window", "glass", cx, y0 + 0.42, dorm_z + 0.10, min(1.05, sx * 0.22), 0.78, 0.08, floor=99, tag="mansard_roof", intrinsic=intrinsic))
    elif rk in ("japanese", "hip", "thai"):
        elems.append(_box("roof", "cornice", cx, y0, cz, sx + 0.24, 0.14, sz + 0.24, floor=99, tag="roof_cornice", intrinsic=intrinsic))
        elems.append(_hip_roof(cx, y0 + 0.10, cz, sx, sz, ridge_h * (1.28 if rk == "thai" else 1.0), overhang=overhang, floor=99, intrinsic=intrinsic))
    elif rk in ("gable", "sloped", "pitched"):
        elems.append(_gable_roof(cx, y0, cz, sx, sz, ridge_h, overhang=overhang, ridge_axis=ridge_axis, floor=99, intrinsic=intrinsic))
    elif rk == "pergola":
        elems.append(_box("roof", "roof", cx, y0, cz, sx, 0.22, sz, floor=99))
        _add_pergola(elems, cx, y0 + 0.22, cz, sx * 0.76, sz * 0.62, floor=99, post_h=2.3, rafters=8, with_vines=True, intrinsic=intrinsic)
    else:
        _add_canopy_with_soffit(elems, cx, y0, cz, sx + overhang, sz + overhang * 0.8, floor=99, thickness=0.28, warm_soffit=True, downlights=3, led_strip=True, intrinsic=intrinsic)


# ---------------------------------------------------------------------------
# 20+ Distinct Multi-Volume Archetype Builders
# ---------------------------------------------------------------------------

def _build_villa_multi_hip_portico(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-biet-thu-mai-nhat (`Glowing_Modern_Villa_Architectural_Model-3_a372f95f.png`)."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 9.5, 16.5)
    d = _clamp(ctx["depth"], 8.5, 14.5)
    fh = ctx["floor_h"]
    floors = max(1, min(5, int(ctx.get("floors") or 2)))
    rk = ctx["roof_kind"]
    has_pitched = rk in ("japanese", "hip", "thai", "gable", "sloped")

    _add_plinth_yard(elems, w + 5.2, d + 6.2, with_driveway=False)
    # Raised terrace plinth & 4 front steps
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.2, w + 0.8, 0.36, d + 1.4, floor=0))
    for si in range(4):
        step_w = 3.2 + (3 - si) * 0.24
        step_z = d * 0.5 + 1.05 + (3 - si) * 0.32
        elems.append(_box("plinth", "stone", 0.0, si * 0.09, step_z, step_w, 0.09, 0.34, floor=0))

    # Central volume (matches requested floors; default 2F)
    cw, cd = w * 0.42, d * 0.92
    center_h = fh * floors + 0.28
    f_top = 0.36 + fh * floors + 0.35
    elems.append(_box("wall", "wall", 0.0, 0.36, -0.1, cw, center_h, cd, floor=floors))
    # Left & Right flanking wings
    wing_w = w * 0.30
    wing_d = d * 0.78
    wing_x = cw * 0.5 + wing_w * 0.5 - 0.15
    wing_floors = max(1, min(floors, 2 if floors <= 2 else floors - 1))
    wing_h = fh * wing_floors - 0.05
    for side in (-1.0, 1.0):
        wx = side * wing_x
        elems.append(_box("wall", "wall", wx, 0.36, -0.35, wing_w, wing_h, wing_d, floor=wing_floors))
        for wf in range(1, wing_floors + 1):
            y_off = 0.22 if wf == 1 else (wf - 1 + 0.18)
            _add_facade_glazing_bay(elems, wx, 0.36 + fh * (wf - 1) + (0.22 * fh if wf == 1 else 0.18 * fh), -0.35 + wing_d * 0.5 + 0.04, wing_w * 0.58, fh * 0.62, floor=wf, french_grid=True)
        # Wing cornice & hip/user roof
        _add_user_rooftop(elems, wx, 0.36 + wing_h, -0.35, wing_w, wing_d, rk, overhang=0.48, ridge_h=1.55, intrinsic=has_pitched)

    # Projecting 1F front-left bay pavilion
    bay_w, bay_d = w * 0.26, d * 0.32
    bay_x = -wing_x - 0.12
    bay_z = d * 0.5 - 0.15
    elems.append(_box("wall", "wall", bay_x, 0.36, bay_z, bay_w, fh * 1.02, bay_d, floor=1, intrinsic=True))
    _add_facade_glazing_bay(elems, bay_x, 0.36 + 0.45, bay_z + bay_d * 0.5 + 0.04, bay_w * 0.64, fh * 0.68, floor=1, french_grid=True)
    _add_user_rooftop(elems, bay_x, 0.36 + fh * 1.02, bay_z, bay_w, bay_d, rk, overhang=0.38, ridge_h=1.05, intrinsic=has_pitched)

    # Projecting central 1F grand portico with 2 square classical columns
    port_w, port_d = cw * 0.82, 2.35
    port_z = cd * 0.5 + port_d * 0.45
    elems.append(_box("column", "wall", -port_w * 0.38, 0.36, port_z + port_d * 0.36, 0.38, fh * 1.06, 0.38, floor=1, intrinsic=True))
    elems.append(_box("column", "wall", port_w * 0.38, 0.36, port_z + port_d * 0.36, 0.38, fh * 1.06, 0.38, floor=1, intrinsic=True))
    elems.append(_box("column", "cornice", -port_w * 0.38, 0.36 + fh * 0.98, port_z + port_d * 0.36, 0.48, 0.12, 0.48, floor=1))
    elems.append(_box("column", "cornice", port_w * 0.38, 0.36 + fh * 0.98, port_z + port_d * 0.36, 0.48, 0.12, 0.48, floor=1))
    _add_facade_glazing_bay(elems, 0.0, 0.36, cd * 0.5 - 0.06, cw * 0.48, fh * 0.86, floor=1, door=True, french_grid=True)
    for cf in range(2, floors + 1):
        fy = 0.36 + fh * (cf - 1)
        _add_facade_glazing_bay(elems, 0.0, fy + fh * 0.15, cd * 0.5 - 0.06, cw * 0.52, fh * 0.72, floor=cf, french_grid=True)
        _add_railing(elems, 0.0, fy + 0.08, cd * 0.5 + 0.12, cw * 0.62, floor=cf, style=ctx["railing_style"])

    # Portico hip roof & central crown hip roof
    _add_user_rooftop(elems, 0.0, 0.36 + fh * 1.06, port_z, port_w, port_d, rk, overhang=0.38, ridge_h=1.12, intrinsic=has_pitched)
    _add_user_rooftop(elems, 0.0, f_top - 0.08, -0.1, cw, cd, rk, overhang=0.56, ridge_h=2.15, intrinsic=has_pitched)

    # Front courtyard trees + sconce lights
    elems.append(_cyl("light", "emissive", -port_w * 0.48, 0.36 + fh * 0.55, cd * 0.5 - 0.04, 0.07, 0.07, 0.24, floor=1))
    elems.append(_cyl("light", "emissive", port_w * 0.48, 0.36 + fh * 0.55, cd * 0.5 - 0.04, 0.07, 0.07, 0.24, floor=1))
    _add_tree(elems, -w * 0.5 - 1.4, 0.0, d * 0.52, scale=1.05, floor=1)
    _add_tree(elems, w * 0.5 + 1.4, 0.0, d * 0.46, scale=0.95, floor=1)
    return elems


def _build_villa_pool_l_cantilever(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-biet-thu-ho-boi (`biet_thu.png`)."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 10.0, 17.0)
    d = _clamp(ctx["depth"], 8.5, 14.0)
    fh = ctx["floor_h"]
    floors = max(1, min(5, int(ctx.get("floors") or 2)))
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 5.6, d + 7.2, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, -0.1, w + 1.0, 0.24, d + 1.0, floor=0))

    # F1 left living volume + double-height central atrium glass + right service core
    lw = w * 0.46
    rw = w * 0.42
    elems.append(_box("wall", "wall", -w * 0.26, 0.24, -0.25, lw, fh, d * 0.82, floor=1))
    elems.append(_box("wall", "stone", w * 0.26, 0.24, -0.65, rw, fh, d * 0.70, floor=1))
    # Clean single-storey central entrance door on F1 (never span double-height across F2 slab)
    _add_facade_glazing_bay(elems, 0.0, 0.24, d * 0.22, w * 0.28, fh * 0.86, floor=1, door=True)
    _add_facade_glazing_bay(elems, -w * 0.26, 0.24, -0.25 + d * 0.41 + 0.02, lw * 0.78, fh * 0.86, floor=1, door=True)

    # Upper floors F2..floors
    top_y = 0.24 + fh
    for f in range(2, floors + 1):
        fy = 0.24 + (f - 1) * fh + 0.24 * (f - 1)
        elems.append(_box("slab", "slab", 0.0, fy - 0.24, 0.15, w + 0.8, 0.24, d * 0.92, floor=f))
        if f == 2:
            elems.append(_box("wall", "wall", -w * 0.22, fy, -0.55, w * 0.46, fh, d * 0.68, floor=2))
            elems.append(_box("wall", "wall", w * 0.22, fy, 0.42, w * 0.54, fh, d * 0.84, floor=2, tag="cantilever_wing"))
            _add_facade_glazing_bay(elems, 0.0, fy, d * 0.22, w * 0.24, fh * 0.78, floor=2, door=False)
            _add_facade_glazing_bay(elems, w * 0.22, fy, 0.42 + d * 0.42 + 0.03, w * 0.40, fh * 0.82, floor=2)
            _add_louvers(elems, w * 0.44, fy, 0.42 + d * 0.42 + 0.12, 1.35, fh, floor=2, intrinsic=True)
            _add_railing(elems, -w * 0.22, fy, 0.58, w * 0.44, floor=2, style=ctx["railing_style"])
        else:
            elems.append(_box("wall", "wall", 0.0, fy, -0.15, w * 0.78, fh, d * 0.76, floor=f))
            _add_facade_glazing_bay(elems, 0.0, fy, -0.15 + d * 0.38 + 0.03, w * 0.46, fh * 0.80, floor=f)
            _add_railing(elems, 0.0, fy, 0.45, w * 0.68, floor=f, style=ctx["railing_style"])
        top_y = fy + fh

    # Warm cantilevered roof with continuous LED strip eaves (or user roof override)
    _add_user_rooftop(elems, 0.05, top_y, 0.08, w + 0.7, d * 0.90, rk, overhang=0.72, ridge_h=1.85)

    # Front-right infinity swimming pool + poolside lounge gazebo
    pool_w, pool_d = max(4.2, w * 0.46), max(2.8, d * 0.34)
    pool_x = w * 0.24
    pool_z = d * 0.5 + pool_d * 0.52 + 0.55
    _add_pool(elems, pool_x, 0.02, pool_z, pool_w, pool_d)
    # Poolside lounge gazebo right next to pool
    gaz_x = w * 0.5 + 1.25
    gaz_z = pool_z - 0.8
    elems.append(_box("plinth", "wood", gaz_x, 0.04, gaz_z, 2.5, 0.10, 2.5, floor=1))
    _add_pergola(elems, gaz_x, 0.14, gaz_z, 2.3, 2.3, floor=1, mat_kind="frame", post_h=2.55, rafters=6, intrinsic=True)
    elems.append(_box("roof", "roof", gaz_x, 2.75, gaz_z, 2.6, 0.18, 2.6, floor=1, intrinsic=True))

    # Front-left sculpted multi-tier bonsai pine tree
    _add_tree(elems, -w * 0.36, 0.04, pool_z - 0.15, scale=1.18, bonsai=True, floor=1)
    return elems


def _build_townhouse_left_fin(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-pho-phan-loai (`nha_pho.png`): 3F + dark left fin blade + F2 right louver + vine balconies."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 4.4, 7.6)
    d = _clamp(ctx["depth"], 10.0, 17.5)
    floors = max(2, min(6, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 2.8, d + 4.5, with_driveway=True, driveway_side="right", driveway_w=min(2.2, w * 0.36))
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.3, 0.18, d + 0.6, floor=0))

    # Projecting dark-slate vertical blade fin on the left edge across all floors
    fin_h = 0.18 + floors * fh + 0.42
    elems.append(_box("wall", "roof", -w * 0.5 + 0.14, 0.18, 0.65, 0.34, fin_h, d + 0.72, floor=1, tag="left_blade_fin", intrinsic=True))

    # Stacked floor volumes
    for f in range(1, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        z_shift = 0.45 if f % 2 == 0 else -0.05
        elems.append(_box("wall", "wall", 0.12, y0, z_shift, w - 0.28, fh - 0.24, d - 0.4, floor=f))
        # Floor slab with cantilevered overhang at F2+
        elems.append(_box("slab", "slab", 0.08, y0 + fh - 0.24, z_shift + 0.35, w - 0.12, 0.24, d + 0.35, floor=f))
        if f == 1:
            _add_facade_glazing_bay(elems, 0.15, y0, z_shift + (d - 0.4) * 0.5 + 0.04, w * 0.64, fh - 0.42, floor=1, door=True)
        else:
            # Asymmetric right wood louver screen on F2, left louver on F4
            lx = (w * 0.30) if (f % 2 == 0) else (-w * 0.22)
            _add_louvers(elems, lx, y0, z_shift + (d - 0.4) * 0.5 + 0.62, w * 0.30, fh - 0.24, floor=f)
            _add_facade_glazing_bay(elems, -lx * 0.45, y0, z_shift + (d - 0.4) * 0.5 + 0.04, w * 0.52, fh - 0.38, floor=f)
            bal_z = z_shift + d * 0.5 + 0.35
            _add_railing(elems, 0.10, y0, bal_z, w - 0.36, floor=f, style=ctx["railing_style"])
            _add_planter_vines(elems, -w * 0.14, y0, bal_z + 0.08, w * 0.42, floor=f, hanging_vines=True, shrub_count=3)

    top_y = 0.18 + floors * fh
    _add_user_rooftop(elems, 0.08, top_y, 0.25, w + 0.18, d + 0.55, rk, overhang=0.65, ridge_h=1.65)
    _add_tree(elems, w * 0.5 + 1.12, 0.0, d * 0.5 + 1.25, scale=0.88, floor=0)
    return elems


def _build_townhouse_curved_c_louver(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-bo-cong-lam-go (`Modern_Four-Story_Townhouse_Facade_041d6283.png`)."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 4.6, 8.2)
    d = _clamp(ctx["depth"], 10.5, 17.5)
    floors = max(3, min(6, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 2.6, d + 4.2, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.2, 0.20, d + 0.6, floor=0))

    # F1 Marble stone portal
    elems.append(_box("wall", "stone", 0.0, 0.20, 0.0, w, fh, d, floor=1, intrinsic=True))
    _add_facade_glazing_bay(elems, 0.18, 0.20, d * 0.5 + 0.04, w * 0.56, fh - 0.35, floor=1, door=True)

    # Full-height continuous vertical wood louver screen on left 40% of facade (F2..top)
    louver_w = w * 0.36
    louver_h = (floors - 1) * fh + 0.35
    _add_louvers(elems, -w * 0.5 + louver_w * 0.5 + 0.08, 0.20 + fh, d * 0.5 + 0.42, louver_w, louver_h, floor=2, spacing=0.18, intrinsic=True)

    # Curved-right champagne/wall C-frame slabs & curved glass railings for F2..floors
    for f in range(2, floors + 1):
        y0 = 0.20 + (f - 1) * fh
        elems.append(_box("wall", "wall", 0.08, y0, -0.15, w - 0.16, fh - 0.24, d - 0.3, floor=f))
        _add_facade_glazing_bay(elems, w * 0.12, y0, d * 0.5 - 0.28, w * 0.56, fh - 0.36, floor=f)
        # Curved-right projecting slab
        elems.append(_curved_slab("slab", "slab", 0.0, y0 + fh - 0.24, 0.42, w, 0.24, d + 0.85, floor=f, corner_r=min(1.15, w * 0.22), right_front=True, right_back=False, left_front=False, left_back=False, intrinsic=True))
        _add_railing(elems, w * 0.16, y0, d * 0.5 + 0.72, w * 0.58, floor=f, style=ctx["railing_style"])
        _add_planter_vines(elems, w * 0.18, y0, d * 0.5 + 0.56, w * 0.44, floor=f, hanging_vines=False, shrub_count=3)

    # Curved top crown arch + pergola
    top_y = 0.20 + floors * fh
    if rk == "flat" or rk == "pergola":
        elems.append(_curved_slab("roof", "roof", 0.0, top_y, 0.42, w + 0.2, 0.28, d + 0.9, floor=99, corner_r=min(1.2, w * 0.22), right_front=True, left_front=True, right_back=False, left_back=False, intrinsic=True))
        _add_pergola(elems, 0.05, top_y + 0.28, d * 0.22, w * 0.72, d * 0.32, floor=99, post_h=2.1, rafters=7, with_vines=True, intrinsic=True)
    else:
        _add_user_rooftop(elems, 0.0, top_y, 0.1, w + 0.2, d + 0.4, rk, overhang=0.45, ridge_h=1.65)
    return elems


def _build_townhouse_zigzag_c(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-4tang-khoi-ziczac (`Modern_Townhouse_with_Lush_Terraces-3_4acdce0e.png`)."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 4.6, 8.2)
    d = _clamp(ctx["depth"], 10.0, 17.0)
    floors = max(3, min(6, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 2.6, d + 4.2, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.2, 0.18, d + 0.4, floor=0))

    for f in range(1, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        side = -1.0 if f % 2 == 0 else 1.0
        box_w = w * (0.94 if f == 1 else 0.78)
        cx = 0.0 if f == 1 else side * (w - box_w) * 0.5
        z_proj = 0.0 if f == 1 else (0.55 if f % 2 == 0 else 0.25)
        elems.append(_box("wall", "wall", cx, y0, z_proj, box_w, fh - 0.24, d, floor=f))
        # C-frame thick cheek walls & warm wood soffit
        if f >= 2:
            elems.append(_box("wall", "wall", cx - box_w * 0.48, y0, z_proj + 0.25, 0.24, fh, d * 0.28 + 0.5, floor=f, intrinsic=True))
            elems.append(_box("wall", "wall", cx + box_w * 0.48, y0, z_proj + 0.25, 0.24, fh, d * 0.28 + 0.5, floor=f, intrinsic=True))
            _add_canopy_with_soffit(elems, cx, y0 + fh - 0.24, z_proj + d * 0.28, box_w + 0.12, d * 0.52, floor=f, thickness=0.24, warm_soffit=True, downlights=2)
        else:
            elems.append(_box("slab", "slab", 0.0, y0 + fh - 0.24, 0.2, w + 0.1, 0.24, d + 0.4, floor=1))
        _add_facade_glazing_bay(elems, cx, y0, z_proj + d * 0.5 + 0.04, box_w * 0.72, fh - 0.36, floor=f, door=(f == 1))
        # Terrace planter on the open opposite pocket
        if f >= 2:
            px = -side * (w * 0.32)
            _add_railing(elems, px, y0, z_proj + d * 0.5 + 0.15, w * 0.34, floor=f, style=ctx["railing_style"])
            _add_planter_vines(elems, px, y0, z_proj + d * 0.5 - 0.15, w * 0.32, floor=f, hanging_vines=True, shrub_count=3)

    top_y = 0.18 + floors * fh
    _add_user_rooftop(elems, 0.0, top_y, 0.25, w + 0.16, d + 0.5, rk, overhang=0.52, ridge_h=1.55)
    if rk == "flat":
        _add_tree(elems, 0.0, top_y + 0.28, d * 0.22, scale=0.68, floor=99)
    else:
        _add_tree(elems, w * 0.5 + 1.15, 0.0, d * 0.5 + 1.15, scale=0.85, floor=0)
    return elems


def _build_townhouse_stepped_forecourt(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-san-rong-lam-go (`Modern_Townhouse_with_Lush_Landscaping-3_cb5ab55f.png`)."""
    elems = _build_townhouse_left_fin(ctx)
    w = _clamp(ctx["width"], 4.6, 8.0)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    # Add slatted timber forecourt gate & lush stepped planters in front
    elems.append(_box("gate", "wood", -w * 0.18, 0.18, d * 0.5 + 1.75, w * 0.58, 1.85, 0.12, floor=0, intrinsic=True))
    _add_planter_vines(elems, w * 0.26, 0.12, d * 0.5 + 1.55, w * 0.40, floor=0, hanging_vines=False, shrub_count=4)
    return elems


def _build_townhouse_side_carport(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-gara-hong-san-vuon (`Modern_Townhouse_with_Rooftop_Pergola-1_26f3361a.png`)."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 5.2, 8.8)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 4.4, d + 4.4, with_driveway=True, driveway_side="right", driveway_w=2.8)
    main_w = w * 0.66
    side_w = w * 0.34
    main_x = -side_w * 0.42
    car_x = main_w * 0.5 + side_w * 0.14

    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.8, 0.18, d + 0.8, floor=0))
    for f in range(1, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        elems.append(_box("wall", "wall", main_x, y0, 0.0, main_w, fh - 0.24, d, floor=f))
        elems.append(_box("slab", "slab", main_x, y0 + fh - 0.24, 0.22, main_w + 0.18, 0.24, d + 0.55, floor=f))
        _add_facade_glazing_bay(elems, main_x, y0, d * 0.5 + 0.04, main_w * 0.68, fh - 0.36, floor=f, door=(f == 1))
        if f >= 2:
            _add_railing(elems, main_x, y0, d * 0.5 + 0.45, main_w * 0.88, floor=f, style=ctx["railing_style"])

    # Side garden carport pavilion at F1 with slender columns & terrace pergola above
    elems.append(_box("column", "frame", car_x + side_w * 0.38, 0.18, d * 0.44, 0.16, fh - 0.22, 0.16, floor=1, intrinsic=True))
    elems.append(_box("column", "frame", car_x + side_w * 0.38, 0.18, -d * 0.36, 0.16, fh - 0.22, 0.16, floor=1, intrinsic=True))
    _add_canopy_with_soffit(elems, car_x, 0.18 + fh - 0.24, 0.10, side_w + 0.35, d * 0.88, floor=1, thickness=0.24, warm_soffit=True, downlights=2, intrinsic=True)
    _add_louvers(elems, car_x + side_w * 0.22, 0.18, 0.1, 0.18, fh - 0.24, floor=1, spacing=0.24)
    _add_railing(elems, car_x, 0.18 + fh, d * 0.48, side_w + 0.1, floor=2, style=ctx["railing_style"])

    top_y = 0.18 + floors * fh
    _add_user_rooftop(elems, main_x, top_y, 0.15, main_w + 0.25, d + 0.5, rk, overhang=0.55, ridge_h=1.5)
    _add_pergola(elems, main_x, top_y + 0.24, d * 0.18, main_w * 0.78, d * 0.36, floor=99, post_h=2.1, rafters=7, with_vines=True, intrinsic=True)
    _add_tree(elems, car_x + side_w * 0.2, 0.18, d * 0.5 + 1.0, scale=0.92, floor=1)
    return elems


def _build_townhouse_symmetric_gate(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 4.8, 8.0)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    _add_plinth_yard(elems, w + 3.0, d + 4.4, with_driveway=False)
    for f in range(1, floors + 1):
        y0 = 0.16 + (f - 1) * fh
        elems.append(_box("wall", "wall", 0.0, y0, 0.0, w, fh - 0.24, d, floor=f))
        elems.append(_box("slab", "slab", 0.0, y0 + fh - 0.24, 0.28, w + 0.16, 0.24, d + 0.58, floor=f))
        _add_facade_glazing_bay(elems, 0.0, y0, d * 0.5 + 0.04, w * 0.66, fh - 0.36, floor=f, door=(f == 1))
        if f >= 2:
            _add_louvers(elems, -w * 0.38, y0, d * 0.5 + 0.44, w * 0.18, fh - 0.24, floor=f)
            _add_louvers(elems, w * 0.38, y0, d * 0.5 + 0.44, w * 0.18, fh - 0.24, floor=f)
            _add_railing(elems, 0.0, y0, d * 0.5 + 0.50, w * 0.54, floor=f, style=ctx["railing_style"])
    # Twin symmetrical gate piers
    for side in (-1.0, 1.0):
        elems.append(_box("gate", "stone", side * (w * 0.46), 0.16, d * 0.5 + 1.55, 0.42, 2.05, 0.42, floor=0, intrinsic=True))
    elems.append(_box("gate", "wood", 0.0, 0.18, d * 0.5 + 1.55, w * 0.78, 1.85, 0.10, floor=0, intrinsic=True))
    _add_user_rooftop(elems, 0.0, 0.16 + floors * fh, 0.2, w + 0.25, d + 0.6, ctx["roof_kind"], overhang=0.52, ridge_h=1.55)
    return elems


def _build_townhouse_planter_vine(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems = _build_townhouse_left_fin(ctx)
    w = _clamp(ctx["width"], 4.6, 8.0)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    for f in range(2, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        _add_planter_vines(elems, 0.0, y0, d * 0.5 + 0.52, w * 0.78, floor=f, hanging_vines=True, shrub_count=4, intrinsic=True)
    return elems


def _build_townhouse_framed_pergola(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems = _build_townhouse_symmetric_gate(ctx)
    w = _clamp(ctx["width"], 4.6, 8.0)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(3, min(6, ctx["floors"]))
    fh = ctx["floor_h"]
    top_y = 0.16 + floors * fh
    _add_pergola(elems, 0.0, top_y + 0.28, d * 0.16, w * 0.88, d * 0.42, floor=99, mat_kind="frame", post_h=2.25, rafters=8, with_vines=False, intrinsic=True)
    return elems


def _build_townhouse_warm_soffit(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems = _build_townhouse_left_fin(ctx)
    w = _clamp(ctx["width"], 4.5, 7.6)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    for f in range(2, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        _add_canopy_with_soffit(elems, 0.05, y0 + fh - 0.24, d * 0.5 + 0.35, w * 0.90, 1.35, floor=f, thickness=0.22, warm_soffit=True, downlights=3, intrinsic=True)
    return elems


def _build_townhouse_awning_practical(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    ctx2 = dict(ctx, railing_style="iron")
    elems = _build_townhouse_symmetric_gate(ctx2)
    w = _clamp(ctx["width"], 4.4, 7.5)
    d = _clamp(ctx["depth"], 9.5, 16.0)
    fh = ctx["floor_h"]
    # Sloped corrugated metal awning above F1 doorway
    elems.append(_box("roof", "roof", 0.0, 0.16 + fh - 0.35, d * 0.5 + 0.85, w + 0.2, 0.10, 1.75, floor=1, rot_z=0.0, tag="sloped_awning", intrinsic=True))
    return elems


def _build_bungalow_transverse_gable_veranda(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-cap-4-mai-ngoi (`nha_cap_4.png`): 1F transverse pitched gable + full-width front veranda."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 6.5, 12.5)
    d = _clamp(ctx["depth"], 8.5, 15.0)
    fh = _clamp(ctx["floor_h"], 3.1, 4.0)
    rk = ctx["roof_kind"]
    if rk == "flat":
        rk = "gable"  # preserve distinct bungalow silhouette unless user specifically chose hip/japanese
    elif rk not in ("gable", "japanese", "hip", "thai", "sloped"):
        rk = "gable"

    _add_plinth_yard(elems, w + 4.4, d + 6.0, with_driveway=False)
    # Stepped front terrace plinth
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.25, w + 0.7, 0.36, d + 1.5, floor=0))
    elems.append(_box("plinth", "stone", 0.0, 0.0, d * 0.5 + 1.25, w * 0.55, 0.18, 0.65, floor=0))

    floors = max(1, min(4, int(ctx.get("floors") or 1)))
    # Main 1F enclosed body + wide front veranda porch + optional upper floors
    body_d = d * 0.78
    elems.append(_box("wall", "wall", 0.0, 0.36, -0.55, w, fh, body_d, floor=1))
    # Front veranda deck & 3 slender dark steel posts supporting continuous oak-soffit canopy
    ver_z = -0.55 + body_d * 0.5 + 1.15
    for px in (-w * 0.45, 0.0, w * 0.45):
        elems.append(_box("column", "frame", px, 0.36, ver_z + 0.85, 0.14, fh, 0.14, floor=1, intrinsic=True))
    _add_canopy_with_soffit(elems, 0.0, 0.36 + fh - 0.18, ver_z, w + 0.7, 2.25, floor=1, thickness=0.20, warm_soffit=True, downlights=4, intrinsic=True)

    # Central double glazed entrance door & flanking framed windows
    _add_facade_glazing_bay(elems, 0.0, 0.36, -0.55 + body_d * 0.5 + 0.04, 2.1, fh * 0.78, floor=1, door=True)
    _add_facade_glazing_bay(elems, -w * 0.30, 0.36 + 0.68, -0.55 + body_d * 0.5 + 0.04, 1.55, fh * 0.54, floor=1)
    _add_facade_glazing_bay(elems, w * 0.30, 0.36 + 0.68, -0.55 + body_d * 0.5 + 0.04, 1.55, fh * 0.54, floor=1)

    for f in range(2, floors + 1):
        fy = 0.36 + (f - 1) * fh
        elems.append(_box("wall", "wall", 0.0, fy, -0.55, w * 0.88, fh, body_d * 0.92, floor=f))
        _add_facade_glazing_bay(elems, 0.0, fy + 0.36, -0.55 + body_d * 0.46 + 0.04, w * 0.48, fh * 0.68, floor=f)
        _add_railing(elems, 0.0, fy, -0.55 + body_d * 0.46 + 0.55, w * 0.66, floor=f, style=ctx["railing_style"])

    # Transverse gable (ridge along X) covering house + veranda
    _add_user_rooftop(elems, 0.0, 0.36 + fh * floors, -0.10, w + 0.3, d + 0.5, rk, overhang=0.55, ridge_h=2.35, ridge_axis="x", intrinsic=True)
    _add_tree(elems, -w * 0.5 - 1.15, 0.0, d * 0.52, scale=0.95, floor=1)
    _add_tree(elems, w * 0.5 + 1.15, 0.0, d * 0.42, scale=0.88, floor=1)
    return elems


def _build_bungalow_modular_flat(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems = _build_bungalow_transverse_gable_veranda(dict(ctx, roof_kind="flat"))
    # Replace roof element if user picked non-flat, else keep cantilevered flat
    rk = ctx["roof_kind"]
    w = _clamp(ctx["width"], 6.5, 12.5)
    d = _clamp(ctx["depth"], 8.5, 15.0)
    fh = _clamp(ctx["floor_h"], 3.1, 4.0)
    if rk != "flat":
        elems = [e for e in elems if e.get("tag") not in ("cantilever_slab", "wood_soffit", "roof_gable", "roof_hip")]
        bungalow_floors = max(1, min(4, int(ctx.get("floors") or 1)))
        _add_user_rooftop(elems, 0.0, 0.36 + fh * bungalow_floors, 0.0, w + 0.3, d + 0.5, rk, overhang=0.55, ridge_h=2.1)
    return elems


def _build_garden_flat_pavilion_pond(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-vuon-xanh-mat (`nha_vuon.png`): Wide 1F flat pavilion + oak slats + front-left koi pond + right pergola."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 9.0, 16.5)
    d = _clamp(ctx["depth"], 8.0, 14.0)
    fh = _clamp(ctx["floor_h"], 3.2, 4.0)
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 5.5, d + 6.5, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 1.2, 0.24, d + 1.2, floor=0))
    elems.append(_box("wall", "wall", -w * 0.05, 0.24, -0.35, w * 0.88, fh, d * 0.78, floor=1))
    # Left warm oak vertical slats wall
    _add_louvers(elems, -w * 0.38, 0.24, -0.35 + d * 0.39 + 0.14, w * 0.22, fh, floor=1, spacing=0.16, intrinsic=True)
    # Wide panoramic sliding glass doors
    _add_facade_glazing_bay(elems, 0.08, 0.24, -0.35 + d * 0.39 + 0.04, w * 0.44, fh * 0.84, floor=1, door=True)

    # Broad cantilevered flat roof (or user-selected roof) with warm oak soffit
    _add_user_rooftop(elems, -w * 0.04, 0.24 + fh, -0.10, w * 0.94, d * 0.92, rk, overhang=0.78, ridge_h=1.95, intrinsic=(rk == "flat"))

    # Right timber pergola with lush green vines
    px = w * 0.42
    _add_pergola(elems, px, 0.24, 0.85, w * 0.34, d * 0.56, floor=1, post_h=fh - 0.15, rafters=8, with_vines=True, intrinsic=True)

    # Front-left koi pond with stone boulders
    pond_x = -w * 0.28
    pond_z = d * 0.5 + 1.45
    _add_pool(elems, pond_x, 0.02, pond_z, w * 0.40, 2.35)
    for bx, bz in ((-0.7, 0.9), (0.65, -0.7), (-0.9, -0.4)):
        elems.append(_cyl("greenery", "stone", pond_x + bx, 0.06, pond_z + bz, 0.26, 0.38, 0.36, floor=0, radial=7))
    _add_tree(elems, -w * 0.5 - 1.1, 0.0, d * 0.28, scale=1.05, bonsai=True, floor=1)
    return elems


def _build_garden_pitched_veranda(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    ctx2 = dict(ctx)
    if ctx2["roof_kind"] == "flat":
        ctx2["roof_kind"] = "japanese"
    return _build_garden_flat_pavilion_pond(ctx2)


def _build_shophouse_3bay_awnings(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-shophouse-thuong-mai (`shophouse.png`): 3 commercial bays + 4 white dividing party walls + 3 awnings."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 8.5, 16.0)
    d = _clamp(ctx["depth"], 11.0, 18.0)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 3.2, d + 4.8, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.2, w + 0.6, 0.16, d + 1.6, floor=0))

    bays = 3
    bay_w = w / bays
    total_h = 0.16 + floors * fh + 0.35

    # 4 white vertical party walls spanning full height + projecting forward
    for i in range(bays + 1):
        px = -w * 0.5 + i * bay_w
        elems.append(_box("wall", "wall", px, 0.16, 0.25, 0.28, total_h, d + 0.85, floor=1, tag="party_wall", intrinsic=True))

    for b in range(bays):
        bx = -w * 0.5 + (b + 0.5) * bay_w
        # F1 glazed commercial storefront + F1 ceiling slab + angled dark awning
        elems.append(_box("wall", "wall", bx, 0.16, -0.25, bay_w - 0.24, fh - 0.22, d - 0.3, floor=1))
        elems.append(_box("slab", "slab", bx, 0.16 + fh - 0.22, 0.05, bay_w - 0.10, 0.22, d + 0.3, floor=1))
        _add_facade_glazing_bay(elems, bx, 0.16, d * 0.5 - 0.35, bay_w * 0.82, fh * 0.84, floor=1, door=True)
        elems.append(_box("roof", "roof", bx, 0.16 + fh * 0.78, d * 0.5 + 0.65, bay_w - 0.26, 0.10, 1.35, floor=1, rot_x=0.22, tag="shop_awning", intrinsic=True))
        # Upper recessed balconies with warm wood soffit & right oak louver column
        for f in range(2, floors + 1):
            y0 = 0.16 + (f - 1) * fh
            elems.append(_box("wall", "wall", bx, y0, -0.45, bay_w - 0.24, fh - 0.24, d - 0.65, floor=f))
            elems.append(_box("slab", "slab", bx, y0 + fh - 0.24, 0.20, bay_w - 0.10, 0.24, d + 0.65, floor=f))
            elems.append(_box("soffit", "soffit", bx, y0 + fh - 0.28, d * 0.5 + 0.15, bay_w - 0.32, 0.04, 0.85, floor=f, intrinsic=True))
            _add_facade_glazing_bay(elems, bx - bay_w * 0.08, y0, d * 0.5 - 0.72, bay_w * 0.62, fh - 0.38, floor=f)
            _add_louvers(elems, bx + bay_w * 0.28, y0, d * 0.5 + 0.42, bay_w * 0.24, fh - 0.24, floor=f, spacing=0.18)
            _add_railing(elems, bx, y0, d * 0.5 + 0.46, bay_w - 0.30, floor=f, style=ctx["railing_style"])

    _add_user_rooftop(elems, 0.0, 0.16 + floors * fh, 0.22, w + 0.3, d + 0.85, rk, overhang=0.45, ridge_h=1.7)
    return elems


def _build_shophouse_urban_single(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    elems = _build_townhouse_left_fin(ctx)
    w = _clamp(ctx["width"], 4.6, 8.0)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    fh = ctx["floor_h"]
    # Prominent signage fascia beam & double-glass storefront
    elems.append(_box("wall", "frame", 0.0, 0.18 + fh - 0.18, d * 0.5 + 0.55, w + 0.12, 0.52, 0.28, floor=1, tag="signage_fascia", intrinsic=True))
    return elems


def _build_rowhouse_terraced_4bay(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-pho-lien-ke-dong-bo (`nha_pho_lien_ke.png`): Repeating bays + F1 grey stone dado + iron picket railings."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 8.5, 16.5)
    d = _clamp(ctx["depth"], 10.0, 16.5)
    floors = max(2, min(5, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 2.8, d + 4.4, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.1, w + 0.5, 0.16, d + 1.2, floor=0))

    bays = 3
    bay_w = w / bays
    total_h = 0.16 + floors * fh + 0.25
    for i in range(bays + 1):
        px = -w * 0.5 + i * bay_w
        elems.append(_box("wall", "stone", px, 0.16, 0.20, 0.26, total_h, d + 0.55, floor=1, intrinsic=True))

    for b in range(bays):
        bx = -w * 0.5 + (b + 0.5) * bay_w
        # F1 grey stone dado + gate/door
        elems.append(_box("wall", "stone", bx, 0.16, 0.0, bay_w - 0.22, fh - 0.22, d, floor=1, intrinsic=True))
        _add_facade_glazing_bay(elems, bx, 0.16, d * 0.5 + 0.04, bay_w * 0.64, fh - 0.38, floor=1, door=True)
        _add_planter_vines(elems, bx, 0.16, d * 0.5 + 0.55, bay_w * 0.65, floor=1, hanging_vines=False, shrub_count=3)
        for f in range(2, floors + 1):
            y0 = 0.16 + (f - 1) * fh
            elems.append(_box("wall", "wall", bx, y0, -0.15, bay_w - 0.22, fh - 0.24, d - 0.3, floor=f))
            elems.append(_box("slab", "slab", bx, y0 + fh - 0.24, 0.18, bay_w - 0.08, 0.24, d + 0.55, floor=f))
            _add_facade_glazing_bay(elems, bx, y0, d * 0.5 - 0.26, bay_w * 0.64, fh - 0.38, floor=f)
            _add_railing(elems, bx, y0, d * 0.5 + 0.42, bay_w - 0.28, floor=f, style="iron")

    _add_user_rooftop(elems, 0.0, 0.16 + floors * fh, 0.18, w + 0.25, d + 0.6, rk, overhang=0.42, ridge_h=1.6)
    return elems


def _build_prefab_front_gable_patio(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-tien-che-khung-thep (`nha_tien_che.png`): Exposed steel H-columns + front gable along Z + front pergola."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 5.8, 11.5)
    d = _clamp(ctx["depth"], 9.0, 15.5)
    fh = _clamp(ctx["floor_h"], 3.2, 4.2)
    rk = ctx["roof_kind"]
    if rk == "flat":
        rk = "gable"

    _add_plinth_yard(elems, w + 4.0, d + 5.6, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.2, w + 0.6, 0.22, d + 1.8, floor=0))

    body_d = d * 0.78
    elems.append(_box("wall", "wall", 0.0, 0.22, -0.65, w, fh, body_d, floor=1))
    # Vertical steel H-columns on front corners & mid-span
    for sx in (-w * 0.5, 0.0 if w > 7.5 else None, w * 0.5):
        if sx is None:
            continue
        for sz in (-0.65 - body_d * 0.48, -0.65 + body_d * 0.48):
            elems.append(_box("column", "frame", sx, 0.22, sz, 0.18, fh + 0.06, 0.18, floor=1, tag="steel_hcol", intrinsic=True))

    # Front patio dark steel pergola
    patio_z = -0.65 + body_d * 0.5 + 1.25
    _add_pergola(elems, 0.0, 0.22, patio_z, w * 0.88, 2.35, floor=1, mat_kind="frame", post_h=fh * 0.82, rafters=9, with_vines=False, intrinsic=True)
    _add_facade_glazing_bay(elems, -w * 0.18, 0.22, -0.65 + body_d * 0.5 + 0.04, w * 0.46, fh * 0.82, floor=1, door=True)
    _add_facade_glazing_bay(elems, w * 0.26, 0.22 + 0.65, -0.65 + body_d * 0.5 + 0.04, w * 0.26, fh * 0.52, floor=1)

    # Front-facing standing seam gable (ridge_axis="z")
    _add_user_rooftop(elems, 0.0, 0.22 + fh, -0.65, w, body_d, rk, overhang=0.45, ridge_h=2.05, ridge_axis="z", intrinsic=True)
    return elems


def _build_prefab_gable_portico_clerestory(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-tien-che-chu-a (`Holographic_Modern_Gable_House-1_f844ec12.png`): Tall glazed A/gable steel house."""
    elems = _build_prefab_front_gable_patio(ctx)
    w = _clamp(ctx["width"], 5.8, 11.5)
    d = _clamp(ctx["depth"], 9.0, 15.5)
    fh = _clamp(ctx["floor_h"], 3.2, 4.2)
    # Add tall central glazed clerestory feature up into the front gable
    elems.append(_box("window", "glass", 0.0, 0.22 + fh * 0.85, -0.65 + d * 0.39 + 0.04, w * 0.42, 1.35, 0.08, floor=2, intrinsic=True))
    return elems


def _build_container_corrugated_deck(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-container-modular (`nha_container.png`): Charcoal corrugated container + wide timber deck + deep canopy."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 5.5, 11.0)
    d = _clamp(ctx["depth"], 8.0, 13.5)
    floors = max(1, min(3, ctx["floors"]))
    fh = _clamp(ctx["floor_h"], 2.85, 3.3)
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 4.4, d + 5.8, with_driveway=False)
    elems.append(_box("plinth", "wood", 0.0, 0.0, 0.35, w + 1.4, 0.20, d + 2.2, floor=0, tag="container_deck", intrinsic=True))

    box_w = min(w * 0.84, 7.6)
    box_d = min(d * 0.56, 5.2)
    for f in range(1, floors + 1):
        y0 = 0.20 + (f - 1) * fh
        cx = 0.0 if f == 1 else w * 0.10
        elems.append(_box("wall", "container", cx, y0, -0.85, box_w, fh, box_d, floor=f, intrinsic=True))
        # Corrugated vertical steel ribs along front & sides
        rib_n = max(10, int(round(box_w / 0.32)))
        for ri in range(rib_n):
            rx = cx - box_w * 0.48 + (ri / max(1, rib_n - 1)) * (box_w * 0.96)
            elems.append(_box("wall", "container", rx, y0 + 0.06, -0.85 + box_d * 0.5 + 0.03, 0.08, fh - 0.12, 0.06, floor=f, intrinsic=True))
        _add_facade_glazing_bay(elems, cx - box_w * 0.14, y0, -0.85 + box_d * 0.5 + 0.04, box_w * 0.44, fh * 0.82, floor=f, door=(f == 1))
        # Black side window + warm sconce
        _add_facade_glazing_bay(elems, cx + box_w * 0.24, y0 + 0.72, -0.85 + box_d * 0.5 + 0.04, box_w * 0.22, fh * 0.54, floor=f)
        elems.append(_cyl("light", "emissive", cx + box_w * 0.40, y0 + fh * 0.58, -0.85 + box_d * 0.5 + 0.09, 0.06, 0.06, 0.22, floor=f))

    # Deep front cantilevered steel canopy with warm oak soffit & slim steel corner posts
    can_z = -0.85 + box_d * 0.5 + 1.55
    for px in (-box_w * 0.46, box_w * 0.46):
        elems.append(_box("column", "frame", px, 0.20, can_z + 1.25, 0.14, fh - 0.08, 0.14, floor=1, intrinsic=True))
    _add_canopy_with_soffit(elems, 0.0, 0.20 + fh - 0.12, can_z, box_w + 0.6, 3.1, floor=1, thickness=0.20, warm_soffit=True, downlights=4, intrinsic=True)

    top_y = 0.20 + floors * fh
    if rk != "flat":
        _add_user_rooftop(elems, 0.0, top_y, -0.85, box_w, box_d, rk, overhang=0.4, ridge_h=1.45)
    return elems


def _build_boarding_corridor_5bay_tank(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-nha-tro-cho-thue & tp-nha-tro-2-tang (`nha_tro.png`): 5 repeating bays + veranda awning + rooftop tank."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 8.5, 16.0)
    d = _clamp(ctx["depth"], 10.0, 18.0)
    floors = max(1, min(3, ctx["floors"]))
    fh = _clamp(ctx["floor_h"], 3.0, 3.5)
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 3.2, d + 4.4, with_driveway=True, driveway_side="right", driveway_w=2.4)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.4, 0.16, d + 0.8, floor=0))

    # Arrange 5 repeating bays across X so the whole modular rhythm reads clearly
    bays = 5
    bay_w = w / bays
    for f in range(1, floors + 1):
        y0 = 0.16 + (f - 1) * fh
        elems.append(_box("wall", "wall", 0.0, y0, -0.45, w, fh - 0.18, d * 0.72, floor=f))
        elems.append(_box("slab", "slab", 0.0, y0 + fh - 0.18, -0.45, w + 0.14, 0.18, d * 0.72 + 0.14, floor=f))
        for b in range(bays):
            bx = -w * 0.5 + (b + 0.5) * bay_w
            # Grey steel room door + small barred window per bay
            elems.append(_box("door", "frame", bx - bay_w * 0.20, y0, -0.45 + d * 0.36 + 0.03, bay_w * 0.36, fh * 0.74, 0.07, floor=f))
            _add_facade_glazing_bay(elems, bx + bay_w * 0.18, y0 + 0.85, -0.45 + d * 0.36 + 0.03, bay_w * 0.32, fh * 0.42, floor=f)
        # Continuous sloped steel veranda awning
        elems.append(_box("roof", "roof", 0.0, y0 + fh * 0.82, -0.45 + d * 0.36 + 0.78, w + 0.25, 0.08, 1.55, floor=f, tag="veranda_awning", intrinsic=True))
        if f >= 2:
            _add_railing(elems, 0.0, y0, -0.45 + d * 0.36 + 1.15, w, floor=f, style="iron")

    # Left laundry/utility alcove
    elems.append(_box("wall", "stone", -w * 0.5 - 0.55, 0.16, 0.0, 0.95, 1.65, d * 0.42, floor=1))

    top_y = 0.16 + floors * fh
    _add_user_rooftop(elems, 0.0, top_y, -0.45, w + 0.2, d * 0.76, "gable" if rk == "flat" else rk, overhang=0.42, ridge_h=1.35)
    # Rooftop stainless cylindrical water tank on steel frame
    tx, tz = -w * 0.30, -0.55
    elems.append(_box("column", "frame", tx, top_y, tz, 1.1, 0.85, 1.1, floor=99, wireframe=False, intrinsic=True))
    elems.append(_cyl("tank", "metal", tx, top_y + 0.85, tz, 0.52, 0.52, 1.45, floor=99, radial=14, intrinsic=True))
    return elems


def _build_apartment_3bay_canopy(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """tp-can-ho-dich-vu-* (`can_ho_dich_vu.png`): 3-bay symmetric multi-storey + F1 canopy + right louvers."""
    elems: list[dict[str, Any]] = []
    w = _clamp(ctx["width"], 6.5, 12.5)
    d = _clamp(ctx["depth"], 11.0, 18.0)
    floors = max(3, min(7, ctx["floors"]))
    fh = ctx["floor_h"]
    rk = ctx["roof_kind"]

    _add_plinth_yard(elems, w + 3.0, d + 4.8, with_driveway=False)
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.15, w + 0.5, 0.18, d + 1.4, floor=0))
    # 3 lit front steps
    for si in range(3):
        elems.append(_box("plinth", "stone", 0.0, si * 0.06, d * 0.5 + 1.15 - si * 0.24, w * 0.52, 0.06, 0.30, floor=0))

    # F1 grey stone cladding + wide flat charcoal entry canopy
    elems.append(_box("wall", "stone", 0.0, 0.18, 0.0, w, fh - 0.18, d, floor=1, intrinsic=True))
    _add_facade_glazing_bay(elems, 0.0, 0.18, d * 0.5 + 0.04, w * 0.52, fh * 0.82, floor=1, door=True)
    _add_canopy_with_soffit(elems, 0.0, 0.18 + fh - 0.22, d * 0.5 + 0.95, w * 0.86, 1.95, floor=1, thickness=0.22, warm_soffit=True, downlights=4, led_strip=True, intrinsic=True)

    # Upper 3 repeating balcony bays + right-side full-height vertical wood louvers
    bays = 3
    bay_w = (w * 0.82) / bays
    louv_h = (floors - 1) * fh
    _add_louvers(elems, w * 0.5 - w * 0.09, 0.18 + fh, d * 0.5 + 0.42, w * 0.16, louv_h, floor=2, spacing=0.16, intrinsic=True)

    for f in range(2, floors + 1):
        y0 = 0.18 + (f - 1) * fh
        elems.append(_box("wall", "wall", 0.0, y0, -0.15, w, fh - 0.24, d - 0.3, floor=f))
        elems.append(_box("slab", "slab", 0.0, y0 + fh - 0.24, 0.22, w + 0.16, 0.24, d + 0.55, floor=f))
        for b in range(bays):
            bx = -w * 0.5 + w * 0.06 + (b + 0.5) * bay_w
            _add_facade_glazing_bay(elems, bx, y0, d * 0.5 - 0.26, bay_w * 0.76, fh - 0.38, floor=f)
            _add_railing(elems, bx, y0, d * 0.5 + 0.42, bay_w * 0.88, floor=f, style=ctx["railing_style"])

    _add_user_rooftop(elems, 0.0, 0.18 + floors * fh, 0.18, w + 0.24, d + 0.6, rk, overhang=0.52, ridge_h=1.7)
    return elems


def _build_custom_analyzed_facade(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Compile local CV analysis (`custom_facade_spec`) + 2-phase `build_plan` into a style-faithful 3D house."""
    cspec = ctx.get("custom_facade_spec") or {}
    bplan = ctx.get("build_plan") if isinstance(ctx.get("build_plan"), dict) else {}
    fc = bplan.get("facade_components") if isinstance(bplan.get("facade_components"), dict) else {}
    bmass = bplan.get("massing") if isinstance(bplan.get("massing"), dict) else {}
    broof = bplan.get("roof") if isinstance(bplan.get("roof"), dict) else {}
    blands = bplan.get("landscape") if isinstance(bplan.get("landscape"), dict) else {}

    w = _clamp(ctx["width"], 4.4, 16.0)
    d = _clamp(ctx["depth"], 8.0, 17.5)
    floors = max(1, min(6, _safe_int(ctx.get("floors"), _safe_int(cspec.get("observedFloors"), 3))))
    fh = ctx["floor_h"]
    rk = str(broof.get("roof_kind") or cspec.get("roofKind") or ctx["roof_kind"] or "flat").lower()
    wing_layout = str(bmass.get("pattern") or cspec.get("wingLayout") or "standard").lower()
    bay_count = max(1, min(4, _safe_int(bmass.get("bay_count") if bmass.get("bay_count") is not None else cspec.get("bayCount"), 1)))
    has_symmetry = bool(bmass.get("symmetry") if "symmetry" in bmass else cspec.get("hasSymmetry", False))
    rail_style = str(fc.get("railing_style") or cspec.get("railingStyle") or ctx["railing_style"] or "glass").lower()
    portico_col = str(fc.get("portico_columns") or cspec.get("porticoColumns") or "none").lower()
    has_arches = bool(fc.get("has_arches") if "has_arches" in fc else cspec.get("hasArches", False))
    has_cornices = bool(fc.get("has_cornices") if "has_cornices" in fc else cspec.get("hasCornices", False))
    has_pilasters = bool(fc.get("has_pilasters") if "has_pilasters" in fc else cspec.get("hasPilasters", False))
    french_grid = bool(fc.get("french_grid") if "french_grid" in fc else cspec.get("frenchGrid", False))
    has_louvers = bool(fc.get("has_wood_louvers") if "has_wood_louvers" in fc else cspec.get("hasWoodLouvers", True))
    louver_side = str(fc.get("louver_side") or cspec.get("louverSide") or "left").lower()
    has_fin = bool(fc.get("has_left_fin") if "has_left_fin" in fc else cspec.get("hasLeftFin", False))
    curved = bool(fc.get("curved_corners") if "curved_corners" in fc else cspec.get("curvedCorners", False))
    has_warm_soffit = bool(fc.get("has_warm_soffit") if "has_warm_soffit" in fc else cspec.get("hasWarmSoffit", False))
    has_planters = bool(fc.get("has_planter_boxes") if "has_planter_boxes" in fc else cspec.get("hasPlanterBoxes", False))
    has_ground_stone = bool(fc.get("has_ground_stone") if "has_ground_stone" in fc else cspec.get("hasGroundStone", True))
    has_canopy = bool(fc.get("has_canopy") if "has_canopy" in fc else cspec.get("hasCanopy", False))
    win_style = str(fc.get("window_style") or ctx.get("window_style") or "modern-alu").lower()
    use_french_grid = french_grid or win_style in ("french_grid", "grid-french", "arched_classic")
    has_pool = bool(blands.get("has_pool") if "has_pool" in blands else cspec.get("hasPool", False))
    greenery_density = str(blands.get("greenery_density") or "moderate").lower()
    has_pergola = bool(fc.get("has_pergola") if "has_pergola" in fc else cspec.get("hasPergola", False)) or rk == "pergola"
    has_vines = bool(fc.get("has_hanging_vines") if "has_hanging_vines" in fc else cspec.get("hasHangingVines", False))
    roof_overhang = _clamp(_safe_float(broof.get("overhang_m"), 0.55), 0.35, 1.05)
    has_explicit_slope = isinstance(broof, dict) and broof.get("slope_deg") is not None
    slope_deg = _clamp(_safe_float(broof.get("slope_deg"), 22.0), 8.0, 48.0)
    roof_ridge_h = _clamp((w * 0.5 + roof_overhang) * math.tan(math.radians(slope_deg)), 1.05, 3.2) if has_explicit_slope else 1.75

    # Delegate specialized layouts only when they don't drop planned classical/mansard details
    # and never apply wide 3-wing villa layouts onto narrow urban townhouses (prevents overlapping volumes)
    hid_ctx = str(ctx.get("house_type_id") or "").lower()
    allow_villa_wings = w >= 7.5 and hid_ctx not in ("nha-pho", "nha-ong", "nha-pho-lien-ke", "nha-tro")
    if not allow_villa_wings and wing_layout in ("tripartite_villa", "symmetric_tripartite", "l_cantilever"):
        wing_layout = "standard_box"
    if wing_layout in ("tripartite_villa", "symmetric_tripartite") and allow_villa_wings and rk != "mansard" and portico_col == "none":
        return _build_villa_multi_hip_portico({**ctx, "floors": floors, "roof_kind": rk, "railing_style": rail_style})
    if wing_layout == "l_cantilever" and allow_villa_wings and not has_cornices:
        return _build_villa_pool_l_cantilever({**ctx, "floors": floors, "roof_kind": rk, "railing_style": rail_style})
    if wing_layout == "zigzag" and not has_cornices and not has_arches:
        return _build_townhouse_zigzag_c({**ctx, "floors": floors, "roof_kind": rk, "railing_style": rail_style})
    if (wing_layout == "curved_corner" or (curved and has_louvers)) and not has_cornices:
        return _build_townhouse_curved_c_louver({**ctx, "floors": floors, "roof_kind": rk, "railing_style": rail_style})

    elems: list[dict[str, Any]] = []
    _add_plinth_yard(elems, w + (4.2 if w >= 8.5 else 2.8), d + 5.0, with_driveway=(w < 8.5))
    elems.append(_box("plinth", "stone", 0.0, 0.0, 0.0, w + 0.5, 0.20, d + 0.8, floor=0))

    if has_fin:
        elems.append(_box("wall", "roof", -w * 0.5 + 0.14, 0.20, 0.5, 0.32, floors * fh + 0.35, d + 0.6, floor=1, tag="left_blade_fin", intrinsic=True))

    if has_ground_stone:
        elems.append(_box("plinth", "stone", 0.0, 0.20, d * 0.5 - 0.14, w + 0.06, fh - 0.25, 0.14, floor=1, tag="ground_stone"))

    bay_w = w / bay_count
    is_zigzag = (wing_layout == "zigzag")
    is_flush = not is_zigzag
    d_base = max(4.5, d - 0.35)
    z_rear_anchor = -d_base * 0.5
    added_f1_canopy = False
    raw_floors_spec = bplan.get("floors_spec") if isinstance(bplan.get("floors_spec"), list) else []
    use_floors_spec = len(raw_floors_spec) > 0 and bool(bplan.get("has_explicit_floors_spec") or bplan.get("use_custom_facade"))
    fl_spec_map = {
        int(fs.get("floor") or idx + 1): fs
        for idx, fs in enumerate(raw_floors_spec)
        if isinstance(fs, dict)
    }

    if use_floors_spec:
        for f in range(1, floors + 1):
            y0 = 0.20 + (f - 1) * fh
            fs = fl_spec_map.get(f) or {}
            setback_m = _clamp(_safe_float(fs.get("setback_m"), 0.0), -0.45, 0.85)
            cantilever_m = _clamp(_safe_float(fs.get("cantilever_m"), 0.55 if f >= 2 else 0.0), 0.0, 1.35)
            has_bal = bool(fs.get("has_balcony", f >= 2))
            curved_l = bool(fs.get("curved_left", curved and f >= 2))
            curved_r = bool(fs.get("curved_right", curved and f >= 2))
            z_off = (0.28 if (is_zigzag and f % 2 == 0) else 0.0)
            d_f = max(4.5, d_base - max(0.0, setback_m))
            z_c = z_rear_anchor + d_f * 0.5 + z_off
            w_f = max(3.6, w - max(0.0, setback_m) * 0.55)
            elems.append(_box("wall", "wall", 0.0, y0, z_c, w_f, fh, d_f, floor=f))

            bays = fs.get("bays") if isinstance(fs.get("bays"), list) and fs["bays"] else [
                {"x0": round(b / bay_count, 2), "x1": round((b + 1) / bay_count, 2), "kind": "door" if (f == 1 and (bay_count == 1 or b == bay_count // 2)) else "window", "material": "glass"}
                for b in range(bay_count)
            ]
            glaze_z = z_c + d_f * 0.5 + 0.04
            for bi, bay in enumerate(bays):
                if not isinstance(bay, dict):
                    continue
                bx0 = _clamp(_safe_float(bay.get("x0"), bi / max(1, len(bays))), 0.0, 0.96)
                bx1 = _clamp(_safe_float(bay.get("x1"), (bi + 1) / max(1, len(bays))), bx0 + 0.08, 1.0)
                bx = -w_f * 0.5 + ((bx0 + bx1) * 0.5) * w_f
                bay_span = (bx1 - bx0) * w_f
                sub_w = max(0.72, bay_span - 0.14)
                b_kind = str(bay.get("kind") or "window").lower()
                b_mat = str(bay.get("material") or "glass").lower()
                if b_kind == "louver_screen":
                    _add_louvers(elems, bx, y0, glaze_z + 0.36, max(0.68, sub_w * 0.88), fh - 0.22, floor=f, intrinsic=True)
                elif b_kind == "solid_wall":
                    panel_mk = b_mat if b_mat in ("stone", "wood") else "wall"
                    elems.append(_box("facade", panel_mk, bx, y0 + 0.05, glaze_z + 0.04, sub_w * 0.90, fh - 0.32, 0.10, floor=f, tag="facade_accent_panel"))
                else:
                    is_door = b_kind == "door" or (f == 1 and len(bays) == 1)
                    is_arch_b = b_kind == "arch_window" or bool(bay.get("has_arch"))
                    b_win_style = "arched_classic" if is_arch_b else win_style
                    if b_win_style == "panoramic":
                        glaze_w, glaze_h, glaze_y0 = sub_w * 0.78, fh - 0.36, y0
                    elif b_win_style == "ribbon_horizontal" and not is_door:
                        glaze_w, glaze_h, glaze_y0 = sub_w * 0.82, max(1.1, fh * 0.44), y0 + fh * 0.28
                    elif b_win_style == "vertical_tall" and not is_door:
                        glaze_w, glaze_h, glaze_y0 = sub_w * 0.44, fh * 0.80, y0 + 0.08
                    else:
                        glaze_w = sub_w * (0.56 if (is_arch_b or has_pilasters) else 0.68)
                        glaze_h = fh - (0.44 if is_arch_b else 0.38)
                        glaze_y0 = y0
                    _add_facade_glazing_bay(
                        elems, bx, glaze_y0, glaze_z, glaze_w, glaze_h,
                        floor=f, door=is_door, french_grid=(use_french_grid or is_arch_b), window_style=b_win_style,
                    )
                    if is_arch_b or has_arches:
                        _add_arched_header_trim(elems, bx, glaze_y0, glaze_z + 0.02, glaze_w, glaze_h, floor=f, with_pilasters=has_pilasters, with_arches=is_arch_b)
                    if f == 1 and bay.get("has_canopy") and portico_col == "none" and not added_f1_canopy:
                        added_f1_canopy = True
                        _add_canopy_with_soffit(elems, bx, y0 + fh - 0.30, glaze_z + 0.62, min(w_f * 0.86, max(1.5, bay_span * 0.92)), 1.24, floor=1, thickness=0.14, warm_soffit=True, downlights=2, led_strip=True, intrinsic=True)
                if f >= 2 and bay.get("has_planter"):
                    _add_planter_vines(elems, bx, y0, z_c + d_f * 0.5 + max(0.30, cantilever_m * 0.65), min(1.8, sub_w * 0.75), floor=f, hanging_vines=has_vines, shrub_count=3)

            if f >= 2 and has_bal and cantilever_m > 0.05:
                bal_d = cantilever_m + 0.04
                bal_z = z_c + d_f * 0.5 + cantilever_m * 0.5 - 0.02
                if curved_l or curved_r:
                    elems.append(_curved_slab("slab", "wall", 0.0, y0 + fh - 0.22, bal_z, w_f, 0.22, bal_d, floor=f, corner_r=min(0.95, w_f * 0.20), right_front=curved_r or curved_l, right_back=False))
                else:
                    elems.append(_box("slab", "wall", 0.0, y0 + fh - 0.22, bal_z, w_f, 0.22, bal_d, floor=f, tag="balcony_cantilever_slab"))
            if f >= 2:
                if has_warm_soffit:
                    elems.append(_box("soffit", "soffit", 0.0, y0 + fh - 0.26, z_c + d_f * 0.5 + 0.15, w_f - 0.04, 0.05, 0.72, floor=f, tag="wood_soffit"))
                if has_bal:
                    _add_railing(elems, 0.0, y0, z_c + d_f * 0.5 + max(0.24, cantilever_m * 0.72), w_f * 0.88, floor=f, style=rail_style)
    else:
        for f in range(1, floors + 1):
            y0 = 0.20 + (f - 1) * fh
            z_off = (0.32 if (is_zigzag and f % 2 == 0) else 0.0)
            for b in range(bay_count):
                bx = -w * 0.5 + (b + 0.5) * bay_w
                sub_w = bay_w - (0.18 if bay_count > 1 else 0.0)
                elems.append(_box("wall", "wall", bx, y0, z_off, sub_w, fh, d - 0.35, floor=f))
                is_entry_door = (f == 1 and (bay_count == 1 or b == bay_count // 2))
                if win_style == "panoramic":
                    glaze_w = sub_w * 0.74
                    glaze_h = fh - 0.36
                    glaze_y0 = y0
                elif win_style == "ribbon_horizontal" and not is_entry_door:
                    glaze_w = sub_w * 0.82
                    glaze_h = max(1.1, fh * 0.44)
                    glaze_y0 = y0 + fh * 0.28
                elif win_style == "vertical_tall" and not is_entry_door:
                    glaze_w = sub_w * 0.42
                    glaze_h = fh * 0.80
                    glaze_y0 = y0 + 0.08
                else:
                    glaze_w = sub_w * (0.52 if (has_arches or has_pilasters) else 0.62)
                    glaze_h = fh - (0.44 if has_arches else 0.38)
                    glaze_y0 = y0
                glaze_z = z_off + (d - 0.35) * 0.5 + 0.04
                _add_facade_glazing_bay(
                    elems,
                    bx,
                    glaze_y0,
                    glaze_z,
                    glaze_w,
                    glaze_h,
                    floor=f,
                    door=is_entry_door,
                    french_grid=use_french_grid,
                    window_style=win_style,
                )
                if has_arches:
                    _add_arched_header_trim(elems, bx, glaze_y0, glaze_z + 0.02, glaze_w, glaze_h, floor=f, with_pilasters=has_pilasters)
                if f >= 2:
                    bal_d = 0.65
                    bal_z = z_off + (d - 0.35) * 0.5 + bal_d * 0.5 - 0.02
                    if curved:
                        elems.append(_curved_slab("slab", "wall", bx, y0 + fh - 0.22, bal_z, sub_w, 0.22, bal_d, floor=f, corner_r=min(0.95, sub_w * 0.22), right_front=True, right_back=False))
                    else:
                        elems.append(_box("slab", "wall", bx, y0 + fh - 0.22, bal_z, sub_w, 0.22, bal_d, floor=f, tag="balcony_cantilever_slab"))
                if f >= 2:
                    if has_warm_soffit:
                        elems.append(_box("soffit", "soffit", bx, y0 + fh - 0.26, z_off + d * 0.5 + 0.15, sub_w - 0.04, 0.05, 0.72, floor=f, tag="wood_soffit"))
                    _add_railing(elems, bx, y0, z_off + d * 0.5 + 0.34, sub_w * 0.86, floor=f, style=rail_style)
                    if has_vines or has_planters:
                        _add_planter_vines(elems, bx, y0, z_off + d * 0.5 + 0.44, sub_w * 0.44, floor=f, hanging_vines=has_vines, shrub_count=3)
            if has_louvers and f >= 2:
                if louver_side in ("left", "both"):
                    _add_louvers(elems, -w * 0.5 + w * 0.16, y0, z_off + d * 0.5 + 0.45, max(0.7, w * 0.24), fh - 0.22, floor=f, intrinsic=True)
                if louver_side in ("right", "both"):
                    _add_louvers(elems, w * 0.5 - w * 0.16, y0, z_off + d * 0.5 + 0.45, max(0.7, w * 0.24), fh - 0.22, floor=f, intrinsic=True)

    if portico_col != "none":
        _add_portico_columns(elems, 0.0, 0.20, d * 0.5 + 0.45, w, fh - 0.18, style=portico_col, floor=1)
    elif has_canopy and not added_f1_canopy:
        _add_canopy_with_soffit(elems, 0.0, 0.20 + fh - 0.22, d * 0.5 + 0.62, min(w * 0.86, max(2.4, w * 0.72)), 1.45, floor=1, thickness=0.20, warm_soffit=True, downlights=3, led_strip=True, intrinsic=True)
    if has_cornices:
        _add_cornice_bands(elems, 0.0, 0.0, w, d - 0.25, floors, fh, plinth_y=0.20)

    top_y = 0.20 + floors * fh
    _add_user_rooftop(elems, 0.0, top_y, 0.15, w + 0.2, d + 0.4, rk, overhang=roof_overhang, ridge_h=roof_ridge_h)
    if has_pergola and rk != "pergola":
        _add_pergola(elems, 0.0, top_y + 0.24, d * 0.16, w * 0.78, d * 0.36, floor=99, post_h=2.1, rafters=7, with_vines=True, intrinsic=True)
    if has_pool:
        _add_pool(elems, w * 0.22, 0.02, d * 0.5 + 1.85, max(3.2, w * 0.46), 2.3)
    _add_tree(elems, -w * 0.5 - 0.9, 0.0, d * 0.5 + 0.95, scale=0.92, floor=1)
    if greenery_density in ("moderate", "lush"):
        _add_tree(elems, w * 0.5 + 0.9, 0.0, d * 0.5 + 0.85, scale=0.86, floor=1)
    if greenery_density == "lush":
        _add_tree(elems, -w * 0.30, 0.0, d * 0.5 + 1.65, scale=0.78, bonsai=True, floor=1)
        _add_planter_vines(elems, -w * 0.28, 0.20, d * 0.5 + 0.42, min(1.5, w * 0.26), floor=1, hanging_vines=False, shrub_count=3)
    _add_entrance_sconces_and_gate(elems, 0.0, 0.20, d * 0.5, w, fh, d, gate_style=str(fc.get("gate_style") or ctx.get("gate_style") or "modern-slat"), add_sconces=True, add_gate=bool(fc.get("gate_style")))
    return elems


_ARCHETYPE_BUILDERS = {
    "villa_multi_hip_portico": _build_villa_multi_hip_portico,
    "villa_pool_l_cantilever": _build_villa_pool_l_cantilever,
    "townhouse_left_fin": _build_townhouse_left_fin,
    "townhouse_curved_c_louver": _build_townhouse_curved_c_louver,
    "townhouse_zigzag_c": _build_townhouse_zigzag_c,
    "townhouse_stepped_forecourt": _build_townhouse_stepped_forecourt,
    "townhouse_side_carport": _build_townhouse_side_carport,
    "townhouse_symmetric_gate": _build_townhouse_symmetric_gate,
    "townhouse_planter_vine": _build_townhouse_planter_vine,
    "townhouse_framed_pergola": _build_townhouse_framed_pergola,
    "townhouse_warm_soffit": _build_townhouse_warm_soffit,
    "townhouse_awning_practical": _build_townhouse_awning_practical,
    "bungalow_transverse_gable_veranda": _build_bungalow_transverse_gable_veranda,
    "bungalow_modular_flat": _build_bungalow_modular_flat,
    "garden_flat_pavilion_pond": _build_garden_flat_pavilion_pond,
    "garden_pitched_veranda": _build_garden_pitched_veranda,
    "shophouse_3bay_awnings": _build_shophouse_3bay_awnings,
    "shophouse_urban_single": _build_shophouse_urban_single,
    "rowhouse_terraced_4bay": _build_rowhouse_terraced_4bay,
    "prefab_front_gable_patio": _build_prefab_front_gable_patio,
    "prefab_gable_portico_clerestory": _build_prefab_gable_portico_clerestory,
    "container_corrugated_deck": _build_container_corrugated_deck,
    "boarding_corridor_5bay_tank": _build_boarding_corridor_5bay_tank,
    "apartment_3bay_canopy": _build_apartment_3bay_canopy,
    "custom_uploaded_facade": _build_custom_analyzed_facade,
}


# ---------------------------------------------------------------------------
# Main compiler & refresh entrypoints
# ---------------------------------------------------------------------------

def _infer_roof_kind(spec: dict[str, Any], arch_id: str) -> str:
    ext = spec.get("exterior") or {}
    raw = " ".join([
        str(ext.get("roofKind") or ""),
        str(ext.get("roofType") or ""),
        str(spec.get("roof_type") or ""),
    ]).lower()
    if any(k in raw for k in ("mansard", "vương miện")):
        return "mansard"
    if any(k in raw for k in ("japanese", "mái nhật", "mai nhat", "hip", "tứ diện")):
        return "japanese"
    if any(k in raw for k in ("thai", "mái thái", "mai thai")):
        return "thai"
    if any(k in raw for k in ("gable", "ngói", "ngoi", "lệch", "lech", "chữ a", "chu a", "dốc", "doc")):
        return "gable"
    if any(k in raw for k in ("pergola", "lam che", "sân thượng", "san thuong")):
        return "pergola"
    if any(k in raw for k in ("flat", "mái bằng", "mai bang", "bằng")):
        return "flat"
    if arch_id in ("villa_multi_hip_portico", "garden_pitched_veranda"):
        return "japanese"
    if arch_id in ("bungalow_transverse_gable_veranda", "prefab_front_gable_patio", "prefab_gable_portico_clerestory"):
        return "gable"
    return "flat"


def _apply_architectural_plan_details(
    elems: list[dict[str, Any]],
    build_plan: dict[str, Any],
    core_box: dict[str, float],
    width: float,
    depth: float,
    floors: int,
    floor_h: float,
) -> None:
    """Apply missing style components from 2-phase `build_plan` anchored to `core_box`."""
    if not isinstance(build_plan, dict) or not build_plan:
        return
    fc = build_plan.get("facade_components") if isinstance(build_plan.get("facade_components"), dict) else {}
    ls = build_plan.get("landscape") if isinstance(build_plan.get("landscape"), dict) else {}
    cx = float(core_box.get("cx") or 0.0)
    cz = float(core_box.get("cz") or 0.0)
    sx = float(core_box.get("sx") or width)
    sz = float(core_box.get("sz") or depth)
    plinth_y = float(core_box.get("y0") or 0.20)
    z_front = cz + sz * 0.5

    existing_tags = {str(e.get("tag") or "") for e in elems}
    existing_pids = {str(e.get("partId") or "") for e in elems}

    portico_col = str(fc.get("portico_columns") or "none").lower()
    has_portico_col = any(
        e.get("partId") == "column" and e.get("tag") != "gate_pillar" and int(e.get("floor") or 1) == 1
        for e in elems
    )
    if portico_col != "none" and "portico_column" not in existing_tags and not has_portico_col:
        _add_portico_columns(elems, cx, plinth_y, z_front + 0.55, sx, floor_h - 0.16, style=portico_col, floor=1)

    if (fc.get("has_cornices") or fc.get("has_cornice_moldings")) and "floor_cornice" not in existing_tags:
        _add_cornice_bands(elems, cx, cz, sx, sz, floors, floor_h, plinth_y=plinth_y)

    want_arch = bool(fc.get("has_arches")) and "arch_trim" not in existing_tags
    want_pilaster = bool(fc.get("has_pilasters")) and "facade_pilaster" not in existing_tags
    if want_arch or want_pilaster:
        for f in range(1, floors + 1):
            fy = plinth_y + (f - 1) * floor_h
            _add_arched_header_trim(
                elems,
                cx,
                fy,
                z_front + 0.05,
                min(sx * 0.54, 2.8),
                floor_h - 0.45,
                floor=f,
                with_pilasters=want_pilaster,
                with_arches=want_arch,
            )

    if fc.get("has_ground_stone") and "ground_stone" not in existing_tags:
        elems.append(_box("plinth", "stone", cx, plinth_y, z_front - 0.06, sx + 0.04, max(1.8, floor_h - 0.25), 0.10, floor=1, tag="ground_stone"))

    if fc.get("has_wood_louvers") and "louvers" not in existing_pids and floors >= 2:
        l_side = str(fc.get("louver_side") or "left").lower()
        for side_x in ((-sx * 0.30,) if l_side == "left" else ((sx * 0.30,) if l_side == "right" else (-sx * 0.30, sx * 0.30))):
            _add_louvers(elems, cx + side_x, plinth_y + floor_h, z_front + 0.42, max(0.75, sx * 0.24), floor_h - 0.22, floor=2, intrinsic=True)

    if fc.get("has_left_fin") and "left_blade_fin" not in existing_tags:
        elems.append(_box("wall", "roof", cx - sx * 0.5 + 0.14, plinth_y, cz + 0.35, 0.28, floors * floor_h + 0.3, sz + 0.5, floor=1, tag="left_blade_fin", intrinsic=True))

    if (fc.get("has_planter_boxes") or fc.get("has_hanging_vines")) and "planter" not in existing_pids and floors >= 2:
        _add_planter_vines(elems, cx, plinth_y + floor_h, z_front + 0.42, min(2.4, sx * 0.42), floor=2, hanging_vines=bool(fc.get("has_hanging_vines")), shrub_count=3)

    if fc.get("has_canopy") and "cantilever_slab" not in existing_tags and portico_col == "none":
        _add_canopy_with_soffit(elems, cx, plinth_y + floor_h - 0.22, z_front + 0.65, min(sx * 0.84, max(2.2, sx * 0.68)), 1.35, floor=1, thickness=0.20, warm_soffit=True, downlights=3, led_strip=True, intrinsic=True)

    if fc.get("has_warm_soffit") and "wood_soffit" not in existing_tags and floors >= 2:
        _add_canopy_with_soffit(elems, cx, plinth_y + floor_h - 0.26, z_front + 0.15, max(1.8, sx * 0.85), 0.78, floor=2, thickness=0.06, warm_soffit=True, downlights=3, led_strip=False, intrinsic=True)

    if fc.get("has_pergola") and "pergola" not in existing_pids:
        top_y = plinth_y + floors * floor_h
        _add_pergola(elems, cx, top_y + 0.18, cz + sz * 0.10, sx * 0.72, min(4.0, sz * 0.34), floor=99, post_h=2.1, rafters=7, with_vines=True, intrinsic=True)

    if ls.get("has_pool") and "water" not in existing_pids:
        _add_pool(elems, cx + sx * 0.25, 0.02, z_front + 2.0, max(3.2, sx * 0.42), 2.3)

    _add_entrance_sconces_and_gate(
        elems,
        cx,
        plinth_y,
        z_front,
        sx,
        floor_h,
        sz,
        gate_style=str(fc.get("gate_style") or ""),
        add_sconces=not any(e.get("partId") == "light" and int(e.get("floor") or 1) == 1 for e in elems),
        add_gate=bool(fc.get("gate_style")),
    )


def _compute_bounds(elems: list[dict[str, Any]]) -> dict[str, list[float]]:
    min_x = min_y = min_z = 1e9
    max_x = max_y = max_z = -1e9
    for el in elems:
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        if el.get("kind") == "cylinder":
            r = max(_safe_float(el.get("rTop"), 0.2), _safe_float(el.get("rBot"), 0.2))
            sx, sy, sz = r * 2.0, _safe_float(el.get("h"), 0.5), r * 2.0
            cy = _safe_float(pos[1], 0.0)
        elif el.get("kind") in ("hip_roof", "gable_roof"):
            s = el.get("size") or [4.0, 1.5, 4.0]
            sx, sy, sz = _safe_float(s[0], 4.0), _safe_float(s[1], 1.5), _safe_float(s[2], 4.0)
            cy = _safe_float(pos[1], 0.0) + sy * 0.5
        else:
            s = el.get("size") or [1.0, 1.0, 1.0]
            sx, sy, sz = _safe_float(s[0], 1.0), _safe_float(s[1], 1.0), _safe_float(s[2], 1.0)
            cy = _safe_float(pos[1], 0.0)
        cx, cz = _safe_float(pos[0], 0.0), _safe_float(pos[2], 0.0)
        min_x = min(min_x, cx - sx * 0.5)
        max_x = max(max_x, cx + sx * 0.5)
        min_y = min(min_y, cy - sy * 0.5)
        max_y = max(max_y, cy + sy * 0.5)
        min_z = min(min_z, cz - sz * 0.5)
        max_z = max(max_z, cz + sz * 0.5)
    if min_x > max_x:
        return {"min": [-5.0, 0.0, -5.0], "max": [5.0, 6.0, 5.0]}
    return {
        "min": [round(min_x, 3), round(min(0.0, min_y), 3), round(min_z, 3)],
        "max": [round(max_x, 3), round(max(1.0, max_y), 3), round(max_z, 3)],
    }


def _collect_footprint_pts(elems: list[dict[str, Any]], w: float, d: float) -> list[list[float]]:
    walls = [e for e in elems if e.get("partId") == "wall" and int(e.get("floor", 1)) == 1]
    if not walls:
        hw, hd = round(w * 0.5, 3), round(d * 0.5, 3)
        return [[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]]
    min_x = min(float(e["pos"][0]) - float(e["size"][0]) * 0.5 for e in walls)
    max_x = max(float(e["pos"][0]) + float(e["size"][0]) * 0.5 for e in walls)
    min_z = min(float(e["pos"][2]) - float(e["size"][2]) * 0.5 for e in walls)
    max_z = max(float(e["pos"][2]) + float(e["size"][2]) * 0.5 for e in walls)
    return [
        [round(min_x, 3), round(min_z, 3)],
        [round(max_x, 3), round(min_z, 3)],
        [round(max_x, 3), round(max_z, 3)],
        [round(min_x, 3), round(max_z, 3)],
    ]


# ---------------------------------------------------------------------------
# Hollow OpenBIM Shell & Interior Furniture / Staircase & MEP/Structure Compiler
# ---------------------------------------------------------------------------

def _split_wall_run(
    out_elems: list[dict[str, Any]],
    mat_kind: str,
    fixed_coord: float,
    fixed_axis: str,
    run_start: float,
    run_end: float,
    y0: float,
    sy: float,
    wall_t: float,
    openings: list[tuple[float, float, float, float]],
    *,
    floor: int,
    intrinsic: bool = False,
    tag: str = "exterior_wall",
) -> None:
    """Emit segmented wall piers, sill spandrels, and lintels around true punched openings."""
    if run_end - run_start < 0.06 or sy < 0.06:
        return
    clean_ops: list[tuple[float, float, float, float]] = []
    for oa, ob, oy0, oy1 in sorted(openings, key=lambda t: t[0]):
        ca = max(run_start + 0.16, oa)
        cb = min(run_end - 0.16, ob)
        if cb - ca < 0.35:
            continue
        if clean_ops and ca < clean_ops[-1][1] + 0.10:
            ca = clean_ops[-1][1] + 0.10
        if cb - ca < 0.35:
            continue
        clean_ops.append((ca, cb, max(y0, oy0), min(y0 + sy, oy1)))

    def _emit_seg(sa: float, sb: float, yb: float, yt: float) -> None:
        seg_len = sb - sa
        seg_h = yt - yb
        if seg_len < 0.04 or seg_h < 0.04:
            return
        mid = (sa + sb) * 0.5
        if fixed_axis == "z":
            out_elems.append(_box("wall", mat_kind, mid, yb, fixed_coord, seg_len, seg_h, wall_t, floor=floor, tag=tag, intrinsic=intrinsic))
        else:
            out_elems.append(_box("wall", mat_kind, fixed_coord, yb, mid, wall_t, seg_h, seg_len, floor=floor, tag=tag, intrinsic=intrinsic))

    cursor = run_start
    for oa, ob, oy0, oy1 in clean_ops:
        if oa > cursor + 0.03:
            _emit_seg(cursor, oa, y0, y0 + sy)
        if oy0 > y0 + 0.04:
            _emit_seg(oa, ob, y0, oy0)
        if y0 + sy > oy1 + 0.04:
            _emit_seg(oa, ob, oy1, y0 + sy)
        cursor = ob
    if run_end > cursor + 0.03:
        _emit_seg(cursor, run_end, y0, y0 + sy)


def _find_primary_core_bounds(elems: list[dict[str, Any]], fallback_w: float, fallback_d: float, fallback_fh: float) -> dict[str, float]:
    """Identify the primary F1 habitable building volume for interior stairs, furniture & BIM transform."""
    cands = [
        e for e in elems
        if e.get("kind") == "box"
        and e.get("partId") == "wall"
        and e.get("tag") not in ("left_blade_fin", "party_wall", "signage_fascia")
        and float((e.get("size") or [0, 0, 0])[0]) >= 2.2
        and float((e.get("size") or [0, 0, 0])[2]) >= 2.2
        and float((e.get("size") or [0, 0, 0])[1]) >= 2.0
    ]
    if not cands:
        return {"cx": 0.0, "cz": 0.0, "sx": fallback_w, "sz": fallback_d, "y0": 0.18, "sy": fallback_fh}
    best = max(cands, key=lambda e: (1 if float(e["pos"][1]) - float(e["size"][1]) * 0.5 < 1.2 else 0, float(e["size"][0]) * float(e["size"][2])))
    sx, sy, sz = [float(v) for v in best["size"]]
    cx, cy, cz = [float(v) for v in best["pos"]]
    return {"cx": cx, "cz": cz, "sx": sx, "sz": sz, "y0": cy - sy * 0.5, "sy": sy}


def _hollowize_building_volumes(
    elems: list[dict[str, Any]],
    floors: int,
    floor_h: float,
    stair_void: tuple[float, float, float, float] | None,
    wall_t: float = 0.22,
) -> list[dict[str, Any]]:
    """Replace solid mass wall boxes with hollow punched perimeter walls, 110mm partitions & slabs."""
    glazing = [
        e for e in elems
        if e.get("kind") == "box" and e.get("partId") in ("window", "door")
    ]
    solid_vol_indices: set[int] = set()
    vol_boxes: list[tuple[int, dict[str, Any]]] = []
    for idx, el in enumerate(elems):
        if (
            el.get("kind") == "box"
            and el.get("partId") == "wall"
            and el.get("tag") not in ("left_blade_fin", "party_wall", "signage_fascia")
        ):
            sx, sy, sz = el.get("size") or [0.0, 0.0, 0.0]
            if float(sx) >= 1.8 and float(sz) >= 1.8 and float(sy) >= 1.8:
                solid_vol_indices.add(idx)
                vol_boxes.append((idx, el))

    out = [el for idx, el in enumerate(elems) if idx not in solid_vol_indices]
    wall_t = _clamp(float(wall_t), 0.11, 0.40)

    # Pre-extract sibling X/Z footprints to avoid punching windows into shared party walls
    sib_footprints = [
        (
            float(e["pos"][0]) - float(e["size"][0]) * 0.5,
            float(e["pos"][0]) + float(e["size"][0]) * 0.5,
            float(e["pos"][2]) - float(e["size"][2]) * 0.5,
            float(e["pos"][2]) + float(e["size"][2]) * 0.5,
        )
        for _i, e in vol_boxes
    ]

    for v_idx, el in vol_boxes:
        cx, cy, cz = [float(v) for v in el["pos"]]
        sx, sy, sz = [float(v) for v in el["size"]]
        y_start = cy - sy * 0.5
        mat_kind = str(el.get("matKind") or "wall")
        intrinsic = bool(el.get("intrinsic")) and mat_kind != "wall"
        x0, x1 = cx - sx * 0.5, cx + sx * 0.5
        z0, z1 = cz - sz * 0.5, cz + sz * 0.5

        # Detect if left or right wall abuts another wing/bay
        left_abutted = any(
            abs(ox1 - x0) < 0.45 and min(oz1, z1) - max(oz0, z0) > 1.2
            for j, (ox0, ox1, oz0, oz1) in enumerate(sib_footprints)
            if abs(ox0 - x0) > 0.2 or abs(ox1 - x1) > 0.2
        )
        right_abutted = any(
            abs(ox0 - x1) < 0.45 and min(oz1, z1) - max(oz0, z0) > 1.2
            for j, (ox0, ox1, oz0, oz1) in enumerate(sib_footprints)
            if abs(ox0 - x0) > 0.2 or abs(ox1 - x1) > 0.2
        )

        # Split tall multi-floor volumes (like villa central core/wings) per storey
        n_sub = max(1, min(floors, int(round(sy / max(2.4, floor_h))))) if sy > floor_h * 1.45 else 1
        sub_h = sy / n_sub
        base_fl = 1 if (y_start < 1.2 and n_sub > 1) else max(1, int(el.get("floor") or 1))

        for si in range(n_sub):
            sub_y0 = y_start + si * sub_h
            sub_y1 = sub_y0 + sub_h
            sub_fl = min(floors, base_fl + si)
            # Floor slab (strictly inset 40mm inside outer wall face to guarantee ZERO coplanar Z-fighting streaks)
            slab_h = 0.16
            sl_in = 0.04 if min(sx, sz) > 0.6 else 0.0
            ix0, ix1 = x0 + sl_in, x1 - sl_in
            iz0, iz1 = z0 + sl_in, z1 - sl_in
            isx, isz = max(0.3, ix1 - ix0), max(0.3, iz1 - iz0)
            if sub_fl >= 2 and stair_void is not None:
                vx, vz, vw, vd = stair_void
                vx0, vx1 = vx - vw * 0.5, vx + vw * 0.5
                vz0, vz1 = vz - vd * 0.5, vz + vd * 0.5
                if vx0 > ix0 + 0.35 and vx1 < ix1 - 0.35 and vz0 > iz0 + 0.35 and vz1 < iz1 - 0.35:
                    # 4 surrounding floor slab strips leaving a clean open stairwell
                    out.append(_box("slab", "slab", (ix0 + vx0) * 0.5, sub_y0, cz, vx0 - ix0, slab_h, isz, floor=sub_fl, tag="structural_floor_slab"))
                    out.append(_box("slab", "slab", (vx1 + ix1) * 0.5, sub_y0, cz, ix1 - vx1, slab_h, isz, floor=sub_fl, tag="structural_floor_slab"))
                    out.append(_box("slab", "slab", (vx0 + vx1) * 0.5, sub_y0, (iz0 + vz0) * 0.5, vx1 - vx0, slab_h, vz0 - iz0, floor=sub_fl, tag="structural_floor_slab"))
                    out.append(_box("slab", "slab", (vx0 + vx1) * 0.5, sub_y0, (vz1 + iz1) * 0.5, vx1 - vx0, slab_h, iz1 - vz1, floor=sub_fl, tag="structural_floor_slab"))
                else:
                    out.append(_box("slab", "slab", cx, sub_y0, cz, isx, slab_h, isz, floor=sub_fl, tag="structural_floor_slab"))
            else:
                out.append(_box("slab", "slab", cx, sub_y0, cz, isx, slab_h, isz, floor=sub_fl, tag="structural_floor_slab"))

            # Collect intersecting archetype front openings
            front_ops: list[tuple[float, float, float, float]] = []
            for g in glazing:
                gx, gy, gz = [float(v) for v in g["pos"]]
                gsx, gsy, _gsz = [float(v) for v in g["size"]]
                gy0, gy1 = gy - gsy * 0.5, gy + gsy * 0.5
                if abs(gz - z1) < 0.85 and gx > x0 + 0.1 and gx < x1 - 0.1 and gy1 > sub_y0 + 0.25 and gy0 < sub_y1 - 0.25:
                    front_ops.append((gx - gsx * 0.5, gx + gsx * 0.5, max(sub_y0 + 0.08, gy0), min(sub_y1 - 0.18, gy1)))

            if not front_ops and sx >= 2.2:
                ow = min(sx * 0.56, 2.2)
                sill = 0.08 if sub_fl == 1 else 0.72
                oh = min(sub_h - 0.32, sub_h * 0.78 if sub_fl == 1 else sub_h * 0.54)
                front_ops.append((cx - ow * 0.5, cx + ow * 0.5, sub_y0 + sill, sub_y0 + sill + oh))
                _add_facade_glazing_bay(out, cx, sub_y0 + sill, z1 - wall_t * 0.45, ow, oh, floor=sub_fl, door=(sub_fl == 1))

            _split_wall_run(out, mat_kind, z1 - wall_t * 0.5, "z", x0, x1, sub_y0, sub_h, wall_t, front_ops, floor=sub_fl, intrinsic=intrinsic)

            # Rear wall (+ natural ventilation windows)
            rear_ops: list[tuple[float, float, float, float]] = []
            if sx >= 3.0 and sz >= 4.2:
                rw = min(1.5, sx * 0.34)
                rh = min(1.35, sub_h * 0.46)
                rsill = 0.90
                rear_ops.append((cx - rw * 0.5, cx + rw * 0.5, sub_y0 + rsill, sub_y0 + rsill + rh))
                _add_facade_glazing_bay(out, cx, sub_y0 + rsill, z0 + wall_t * 0.45, rw, rh, floor=sub_fl)
            _split_wall_run(out, mat_kind, z0 + wall_t * 0.5, "z", x0, x1, sub_y0, sub_h, wall_t, rear_ops, floor=sub_fl, intrinsic=intrinsic)

            # Left & Right side walls (punched side windows on detached/exposed flanks)
            side_w_run_start = z0 + wall_t
            side_w_run_end = z1 - wall_t
            for side_sign, is_abutted, side_x in ((-1.0, left_abutted, x0 + wall_t * 0.5), (1.0, right_abutted, x1 - wall_t * 0.5)):
                side_ops: list[tuple[float, float, float, float]] = []
                if not is_abutted and (side_w_run_end - side_w_run_start) >= 4.6:
                    w_len = min(1.4, (side_w_run_end - side_w_run_start) * 0.24)
                    w_h = min(1.3, sub_h * 0.44)
                    side_ops.append((cz - w_len * 0.5, cz + w_len * 0.5, sub_y0 + 0.92, sub_y0 + 0.92 + w_h))
                    out.append(_box("window", "glass", side_x, sub_y0 + 0.95, cz, 0.05, w_h - 0.06, w_len - 0.08, floor=sub_fl))
                    out.append(_box("frame", "frame", side_x, sub_y0 + 0.92, cz, 0.09, 0.05, w_len, floor=sub_fl))
                    out.append(_box("frame", "frame", side_x, sub_y0 + 0.92 + w_h - 0.05, cz, 0.09, 0.05, w_len, floor=sub_fl))
                _split_wall_run(out, mat_kind, side_x, "x", side_w_run_start, side_w_run_end, sub_y0, sub_h, wall_t, side_ops, floor=sub_fl, intrinsic=intrinsic)

            # Interior 110mm room partition walls + framed wooden interior doorways + WC core
            if sx >= 3.4 and sz >= 5.0:
                part_t = 0.11
                part_z = cz + sz * 0.12
                door_w = 0.95
                door_h = min(sub_h - 0.35, 2.15)
                door_cx = cx + sx * 0.18
                _split_wall_run(
                    out,
                    "wall",
                    part_z,
                    "z",
                    x0 + wall_t,
                    x1 - wall_t,
                    sub_y0 + slab_h,
                    sub_h - slab_h,
                    part_t,
                    [(door_cx - door_w * 0.5, door_cx + door_w * 0.5, sub_y0 + slab_h, sub_y0 + slab_h + door_h)],
                    floor=sub_fl,
                    tag="interior_partition",
                )
                # Interior wood doorway frame leaf ajar slightly
                out.append(_box("door", "wood", door_cx - door_w * 0.46, sub_y0 + slab_h, part_z, 0.06, door_h, 0.13, floor=sub_fl, tag="interior_partition"))
                out.append(_box("door", "wood", door_cx + door_w * 0.46, sub_y0 + slab_h, part_z, 0.06, door_h, 0.13, floor=sub_fl, tag="interior_partition"))
                out.append(_box("door", "wood", door_cx, sub_y0 + slab_h + door_h - 0.06, part_z, door_w, 0.06, 0.13, floor=sub_fl, tag="interior_partition"))

                # Compact WC enclosure in back-right corner
                wc_w, wc_d = 1.65, 1.75
                wc_x0 = x1 - wall_t - wc_w
                wc_z0 = z0 + wall_t
                wc_z1 = wc_z0 + wc_d
                _split_wall_run(
                    out, "wall", wc_x0, "x", wc_z0, wc_z1, sub_y0 + slab_h, sub_h - slab_h, part_t,
                    [(wc_z0 + wc_d * 0.25, wc_z0 + wc_d * 0.72, sub_y0 + slab_h, sub_y0 + slab_h + min(door_h, 2.05))],
                    floor=sub_fl, tag="interior_partition",
                )
                _split_wall_run(
                    out, "wall", wc_z1, "z", wc_x0, x1 - wall_t, sub_y0 + slab_h, sub_h - slab_h, part_t,
                    [], floor=sub_fl, tag="interior_partition",
                )

    return out


def _add_interior_bim_contents(
    elems: list[dict[str, Any]],
    core_box: dict[str, float],
    floors: int,
    floor_h: float,
    stair_void: tuple[float, float, float, float] | None,
) -> None:
    """Populate realistic 3D U-turn stairs and room furniture + WC fixtures inside the hollow floors."""
    cx, cz = core_box["cx"], core_box["cz"]
    sx, sz = core_box["sx"], core_box["sz"]
    y0_base = core_box["y0"]
    slab_h = 0.16

    # 1. Stepped U-turn staircase connecting floor f -> f+1
    if floors >= 2 and stair_void is not None:
        st_x, st_z, st_w, st_d = stair_void
        run_w = st_w * 0.45
        for f in range(1, floors):
            fy0 = y0_base + (f - 1) * floor_h + slab_h
            fh_eff = floor_h
            steps_per_flight = 6
            step_rise = (fh_eff * 0.5) / steps_per_flight
            step_run = (st_d * 0.62) / steps_per_flight
            # Lower flight (left side rising toward rear -Z)
            for s in range(steps_per_flight):
                sy_top = fy0 + (s + 1) * step_rise
                sz_pos = st_z + st_d * 0.36 - (s + 0.5) * step_run
                elems.append(_box("stairs", "wood", st_x - st_w * 0.24, sy_top - 0.10, sz_pos, run_w, 0.10, step_run + 0.03, floor=f, intrinsic=True))
            # Mid-landing slab
            elems.append(_box("stairs", "stone", st_x, fy0 + fh_eff * 0.5 - 0.12, st_z - st_d * 0.34, st_w, 0.14, st_d * 0.32, floor=f, intrinsic=True))
            # Upper return flight (right side rising toward front +Z)
            for s in range(steps_per_flight):
                sy_top = fy0 + fh_eff * 0.5 + (s + 1) * step_rise
                sz_pos = st_z - st_d * 0.16 + (s + 0.5) * step_run
                elems.append(_box("stairs", "wood", st_x + st_w * 0.24, sy_top - 0.10, sz_pos, run_w, 0.10, step_run + 0.03, floor=f, intrinsic=True))
            # Sleek stair guard rail
            elems.append(_box("stairs", "frame", st_x, fy0 + 0.45, st_z, 0.04, fh_eff * 0.72, st_d * 0.64, floor=f, intrinsic=True))

    # 2. LOD 400 Interior room furniture + WC sanitary fixtures on every habitable floor
    if sx < 2.6 or sz < 3.6:
        return
    for f in range(1, floors + 1):
        fy = y0_base + (f - 1) * floor_h + slab_h
        wc_x = cx + sx * 0.5 - 0.95
        wc_z = cz - sz * 0.5 + 0.85
        # WC Core: Toilet base, seat bowl, rear cistern + floating wood vanity, ceramic basin, framed mirror
        elems.append(_box("interior", "cornice", wc_x, fy, wc_z - 0.25, 0.36, 0.38, 0.54, floor=f, intrinsic=True, color_hex="#F5F5F4", tag="wc_toilet_bowl"))
        elems.append(_box("interior", "cornice", wc_x, fy + 0.38, wc_z - 0.45, 0.38, 0.38, 0.18, floor=f, intrinsic=True, color_hex="#F5F5F4", tag="wc_toilet_cistern"))
        elems.append(_box("interior", "wood", wc_x - 0.52, fy + 0.48, wc_z + 0.38, 0.62, 0.28, 0.42, floor=f, intrinsic=True, color_hex="#8E6849", tag="wc_vanity"))
        elems.append(_box("interior", "cornice", wc_x - 0.52, fy + 0.76, wc_z + 0.38, 0.48, 0.11, 0.34, floor=f, intrinsic=True, color_hex="#FAFAFA", tag="wc_basin"))
        elems.append(_box("interior", "frame", wc_x - 0.52, fy + 1.05, wc_z + 0.56, 0.58, 0.74, 0.03, floor=f, intrinsic=True, color_hex="#262A30", tag="wc_mirror_frame"))
        elems.append(_box("interior", "glass", wc_x - 0.52, fy + 1.07, wc_z + 0.55, 0.52, 0.70, 0.02, floor=f, intrinsic=True, tag="wc_mirror_glass"))

        if f == 1:
            # Living room front (LOD 400): Woven rug + Sofa (frame, seat, back, 2 arms, 2 throw pillows) + Coffee Table + TV Console & OLED TV
            sofa_x = cx - sx * 0.18
            sofa_z = cz + sz * 0.26
            sw_s = min(2.05, sx * 0.45)
            elems.append(_box("interior", "cornice", sofa_x, fy, sofa_z + 0.52, min(2.6, sx * 0.54), 0.02, 1.95, floor=f, intrinsic=True, color_hex="#DCD5C9", tag="living_rug"))
            elems.append(_box("interior", "wood", sofa_x, fy, sofa_z, sw_s, 0.16, 0.84, floor=f, intrinsic=True, color_hex="#7A5638", tag="sofa_base"))
            elems.append(_box("interior", "cornice", sofa_x, fy + 0.16, sofa_z + 0.04, sw_s - 0.16, 0.22, 0.72, floor=f, intrinsic=True, color_hex="#E8E2D7", tag="sofa_seat"))
            elems.append(_box("interior", "cornice", sofa_x, fy + 0.38, sofa_z - 0.26, sw_s - 0.06, 0.36, 0.22, floor=f, intrinsic=True, color_hex="#DFD8CB", tag="sofa_back"))
            elems.append(_box("interior", "wood", sofa_x - sw_s * 0.45, fy + 0.16, sofa_z, 0.16, 0.40, 0.82, floor=f, intrinsic=True, color_hex="#DFD8CB", tag="sofa_arm_l"))
            elems.append(_box("interior", "wood", sofa_x + sw_s * 0.45, fy + 0.16, sofa_z, 0.16, 0.40, 0.82, floor=f, intrinsic=True, color_hex="#DFD8CB", tag="sofa_arm_r"))
            elems.append(_box("interior", "wood", sofa_x - sw_s * 0.28, fy + 0.38, sofa_z - 0.08, 0.34, 0.26, 0.14, floor=f, intrinsic=True, color_hex="#8C6749", tag="sofa_pillow_l"))
            elems.append(_box("interior", "wood", sofa_x + sw_s * 0.28, fy + 0.38, sofa_z - 0.08, 0.34, 0.26, 0.14, floor=f, intrinsic=True, color_hex="#8C6749", tag="sofa_pillow_r"))
            # Stone-top coffee table on 4 dark metal legs
            ct_w = min(1.12, sx * 0.28)
            elems.append(_box("interior", "stone", sofa_x, fy + 0.35, sofa_z + 1.05, ct_w, 0.06, 0.58, floor=f, intrinsic=True, color_hex="#ECE7DE", tag="coffee_table_top"))
            for lx_s in (-1, 1):
                for lz_s in (-1, 1):
                    elems.append(_box("interior", "frame", sofa_x + lx_s * (ct_w * 0.42), fy, sofa_z + 1.05 + lz_s * 0.22, 0.05, 0.35, 0.05, floor=f, intrinsic=True, color_hex="#25292E", tag="coffee_leg"))
            # Floating walnut TV console & wall-mounted slim OLED TV
            tv_x = cx + sx * 0.24
            elems.append(_box("interior", "wood", tv_x, fy + 0.12, sofa_z + 0.55, 0.42, 0.42, 1.65, floor=f, intrinsic=True, color_hex="#6D4B32", tag="tv_console"))
            elems.append(_box("interior", "frame", tv_x + 0.12, fy + 0.72, sofa_z + 0.55, 0.05, 0.82, 1.42, floor=f, intrinsic=True, color_hex="#1D2228", tag="tv_screen"))

            # Kitchen & Dining rear (LOD 400): 4-leg oak dining table + 4 high-back chairs + upper/lower kitchen + LED
            din_x = cx + sx * 0.08
            din_z = cz - sz * 0.18
            dw = min(1.52, sx * 0.34)
            elems.append(_box("interior", "wood", din_x, fy + 0.70, din_z, dw, 0.05, 0.90, floor=f, intrinsic=True, color_hex="#9B724B", tag="dining_top"))
            for lx_s in (-1, 1):
                for lz_s in (-1, 1):
                    elems.append(_box("interior", "wood", din_x + lx_s * (dw * 0.42), fy, din_z + lz_s * 0.36, 0.06, 0.70, 0.06, floor=f, intrinsic=True, color_hex="#745134", tag="dining_leg"))
            for chx, chz, bz_off in ((-0.44, -0.58, -0.15), (0.44, -0.58, -0.15), (-0.44, 0.58, 0.15), (0.44, 0.58, 0.15)):
                elems.append(_box("interior", "wood", din_x + chx, fy, din_z + chz, 0.36, 0.44, 0.36, floor=f, intrinsic=True, color_hex="#A47B56", tag="dining_chair_seat"))
                elems.append(_box("interior", "wood", din_x + chx, fy + 0.44, din_z + chz + bz_off, 0.36, 0.42, 0.06, floor=f, intrinsic=True, color_hex="#8A6443", tag="dining_chair_back"))

            kit_x = cx - sx * 0.12
            kit_z = cz - sz * 0.5 + 0.62
            kw = min(2.25, sx * 0.46)
            elems.append(_box("interior", "wood", kit_x, fy, kit_z, kw, 0.84, 0.62, floor=f, intrinsic=True, color_hex="#7B593E", tag="kitchen_lower"))
            elems.append(_box("interior", "stone", kit_x, fy + 0.84, kit_z, kw + 0.02, 0.06, 0.64, floor=f, intrinsic=True, color_hex="#EDEAE4", tag="kitchen_counter"))
            elems.append(_box("interior", "frame", kit_x - kw * 0.24, fy + 0.90, kit_z, 0.56, 0.04, 0.42, floor=f, intrinsic=True, color_hex="#8D959E", tag="kitchen_sink"))
            elems.append(_box("interior", "frame", kit_x + kw * 0.24, fy + 0.90, kit_z, 0.62, 0.03, 0.46, floor=f, intrinsic=True, color_hex="#1D2228", tag="kitchen_hob"))
            elems.append(_box("interior", "wood", kit_x, fy + 1.48, kit_z - 0.13, kw, 0.64, 0.35, floor=f, intrinsic=True, color_hex="#C8B69F", tag="kitchen_upper"))
            elems.append(_box("interior", "emissive", kit_x, fy + 1.45, kit_z - 0.04, kw * 0.88, 0.03, 0.04, floor=f, intrinsic=True, color_hex="#FFE2B0", tag="kitchen_led"))
        else:
            # Front Master Bedroom (LOD 400): Soft rug + bed + mattress + throw blanket + 2 pillows + headboard + 2 nightstands + lamps + framed sliding wardrobe
            bed_z = cz + sz * 0.28
            bw = min(1.68, sx * 0.40)
            elems.append(_box("interior", "cornice", cx, fy, bed_z + 0.10, min(2.4, sx * 0.54), 0.02, 2.35, floor=f, intrinsic=True, color_hex="#DFD9CE", tag="bedroom_rug"))
            elems.append(_box("interior", "wood", cx, fy, bed_z, bw, 0.28, 1.98, floor=f, intrinsic=True, color_hex="#8C6445", tag="bed_platform"))
            elems.append(_box("interior", "cornice", cx, fy + 0.28, bed_z - 0.04, bw - 0.10, 0.22, 1.84, floor=f, intrinsic=True, color_hex="#F7F5F0", tag="bed_mattress"))
            elems.append(_box("interior", "wood", cx, fy + 0.50, bed_z + 0.44, bw - 0.08, 0.04, 0.72, floor=f, intrinsic=True, color_hex="#9A7B5C", tag="bed_blanket"))
            elems.append(_box("interior", "cornice", cx - bw * 0.23, fy + 0.50, bed_z - 0.68, 0.56, 0.10, 0.34, floor=f, intrinsic=True, color_hex="#FFFFFF", tag="bed_pillow_l"))
            elems.append(_box("interior", "cornice", cx + bw * 0.23, fy + 0.50, bed_z - 0.68, 0.56, 0.10, 0.34, floor=f, intrinsic=True, color_hex="#FFFFFF", tag="bed_pillow_r"))
            elems.append(_box("interior", "wood", cx, fy + 0.28, bed_z - 0.94, bw + 0.14, 0.82, 0.10, floor=f, intrinsic=True, color_hex="#735138", tag="bed_headboard"))
            for ns_s in (-1, 1):
                nx = cx + ns_s * (bw * 0.5 + 0.28)
                elems.append(_box("interior", "wood", nx, fy, bed_z - 0.72, 0.42, 0.48, 0.40, floor=f, intrinsic=True, color_hex="#825C3E", tag="nightstand"))
                elems.append(_box("interior", "emissive", nx, fy + 0.48, bed_z - 0.72, 0.18, 0.24, 0.18, floor=f, intrinsic=True, color_hex="#FFE0AD", tag="bed_lamp"))
            # Sliding floor-to-ceiling wardrobe with dark aluminum trim
            wrd_x = cx + sx * 0.5 - 0.58
            elems.append(_box("interior", "wood", wrd_x, fy, bed_z + 0.2, 0.56, 2.15, 1.38, floor=f, intrinsic=True, color_hex="#B59574", tag="wardrobe_body"))
            elems.append(_box("interior", "frame", wrd_x - 0.285, fy + 0.10, bed_z + 0.2, 0.02, 1.96, 0.04, floor=f, intrinsic=True, color_hex="#262A30", tag="wardrobe_trim"))

            # Rear Study / Bedroom 2 (LOD 400)
            if sz >= 6.8:
                rbed_z = cz - sz * 0.24
                rbw = min(1.45, sx * 0.35)
                elems.append(_box("interior", "wood", cx - sx * 0.12, fy, rbed_z, rbw, 0.28, 1.85, floor=f, intrinsic=True, color_hex="#8C6445", tag="bed2_platform"))
                elems.append(_box("interior", "cornice", cx - sx * 0.12, fy + 0.28, rbed_z - 0.03, rbw - 0.10, 0.20, 1.74, floor=f, intrinsic=True, color_hex="#F7F5F0", tag="bed2_mattress"))
                elems.append(_box("interior", "wood", cx + sx * 0.18, fy + 0.68, cz - sz * 0.02, 0.98, 0.05, 0.52, floor=f, intrinsic=True, color_hex="#8C6445", tag="study_desk_top"))
                elems.append(_box("interior", "frame", cx + sx * 0.18 - 0.42, fy, cz - sz * 0.02, 0.06, 0.68, 0.46, floor=f, intrinsic=True, color_hex="#282C32", tag="study_leg_l"))
                elems.append(_box("interior", "frame", cx + sx * 0.18 + 0.42, fy, cz - sz * 0.02, 0.06, 0.68, 0.46, floor=f, intrinsic=True, color_hex="#282C32", tag="study_leg_r"))


def _project_spec_fixtures_to_blueprint_3d(
    elems: list[dict[str, Any]],
    spec: dict[str, Any],
    bim_transform: dict[str, Any],
    storeys: list[dict[str, Any]],
    storey_heights_m: list[float] | None,
    floor_h: float,
    floors: int,
) -> None:
    """Project `spec['fixtures']` 1-to-1 into `blueprint_3d` elements so 2D, 3D Iso, Main 3D & IFC4 share identical objects."""
    from . import bim_families

    hab_fixtures = [
        fx for fx in (spec.get("fixtures") or [])
        if isinstance(fx, dict)
        and str(fx.get("storey_id") or "").upper() != "ROOF"
        and isinstance(fx.get("pos_mm"), list)
        and len(fx["pos_mm"]) >= 2
        and not str(fx.get("sku") or "").upper().startswith("LIGHT-")
    ]
    if not hab_fixtures:
        return

    # Replace synthetic template interior placeholders with real spec["fixtures"] objects
    elems[:] = [e for e in elems if e.get("partId") != "interior"]

    st_idx_map = {s.get("id"): idx + 1 for idx, s in enumerate(storeys)}
    src_span_x = max(0.5, float(bim_transform["srcMaxX"]) - float(bim_transform["srcMinX"]))
    src_span_y = max(0.5, float(bim_transform["srcMaxY"]) - float(bim_transform["srcMinY"]))
    src_mid_x = (float(bim_transform["srcMinX"]) + float(bim_transform["srcMaxX"])) * 0.5
    src_mid_y = (float(bim_transform["srcMinY"]) + float(bim_transform["srcMaxY"])) * 0.5
    sx_r = float(bim_transform["dstWidth"]) / src_span_x
    sz_r = float(bim_transform["dstDepth"]) / src_span_y
    pl_y = float(bim_transform["plinthY"])

    for fx in hab_fixtures:
        fl_n = st_idx_map.get(fx.get("storey_id"), 1)
        if not (1 <= fl_n <= floors):
            continue
        fam = bim_families.get_family(str(fx.get("sku") or ""))
        sub = str(fx.get("subtype") or fam["subtype"]).lower()
        bb = bim_families.fixture_bbox_mm(fx)
        w_m = max(0.25, bb[0] / 1000.0)
        d_m = max(0.25, bb[1] / 1000.0)
        h_m = max(0.35, bb[2] / 1000.0)

        xm = float(fx["pos_mm"][0]) / 1000.0
        ym = float(fx["pos_mm"][1]) / 1000.0
        wx = float(bim_transform["dstCenterX"]) + (xm - src_mid_x) * sx_r
        wz = float(bim_transform["dstCenterZ"]) + (src_mid_y - ym) * sz_r
        y_base = (pl_y + sum(storey_heights_m[: fl_n - 1])) if storey_heights_m else (pl_y + (fl_n - 1) * floor_h)
        fy = y_base + 0.16

        rot_deg = float(fx.get("rot_deg") or 0.0)
        rad = math.radians(rot_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        rot_y = -rad if abs(rad) > 1e-4 else 0.0

        def _emit(
            mat_k: str,
            lx: float,
            ly0: float,
            lz: float,
            bsx: float,
            bsy: float,
            bsz: float,
            *,
            color_hex: str | None = None,
            tag: str | None = None,
        ) -> None:
            rx = wx + (lx * ca - lz * sa)
            rz = wz + (lx * sa + lz * ca)
            el = _box(
                "interior",
                mat_k,
                rx,
                fy + ly0,
                rz,
                bsx,
                bsy,
                bsz,
                floor=fl_n,
                rot_y=rot_y,
                intrinsic=True,
                color_hex=color_hex,
                tag=tag or f"fx_{sub}",
            )
            el["fixtureId"] = fx["id"]
            el["sku"] = fx.get("sku")
            el["subtype"] = sub
            elems.append(el)

        if sub == "toilet":
            _emit("cornice", 0.0, 0.0, 0.08, min(0.38, w_m), 0.39, max(0.36, d_m * 0.72), color_hex="#F5F5F4", tag="wc_toilet_bowl")
            _emit("cornice", 0.0, 0.36, -d_m * 0.32, min(0.38, w_m), 0.38, 0.18, color_hex="#F5F5F4", tag="wc_toilet_cistern")
        elif sub == "basin":
            _emit("wood", 0.0, 0.42, 0.0, w_m, 0.30, max(0.36, d_m * 0.88), color_hex="#8E6849", tag="wc_vanity")
            _emit("cornice", 0.0, 0.72, 0.0, w_m * 0.80, 0.11, d_m * 0.72, color_hex="#FAFAFA", tag="wc_basin")
            _emit("frame", 0.0, 1.02, -d_m * 0.44, w_m * 0.92, 0.74, 0.03, color_hex="#262A30", tag="wc_mirror")
        elif sub == "shower":
            _emit("stone", 0.0, 0.0, 0.0, w_m, 0.05, d_m, color_hex="#E2E8F0", tag="wc_shower_tray")
            _emit("glass", 0.0, 0.05, d_m * 0.48, w_m, 2.05, 0.02, tag="wc_shower_glass")
        elif sub in ("bed", "bed_single"):
            _emit("wood", 0.0, 0.0, 0.0, w_m, 0.24, d_m, color_hex="#8C6445", tag="bed_platform")
            _emit("cornice", 0.0, 0.24, 0.02, w_m - 0.08, 0.20, d_m - 0.12, color_hex="#F7F5F0", tag="bed_mattress")
            _emit("wood", 0.0, 0.44, d_m * 0.18, w_m - 0.06, 0.05, d_m * 0.50, color_hex="#9A7B5C", tag="bed_blanket")
            _emit("wood", 0.0, 0.24, -d_m * 0.5 + 0.05, w_m, 0.72, 0.09, color_hex="#735138", tag="bed_headboard")
        elif sub == "wardrobe":
            _emit("wood", 0.0, 0.0, 0.0, w_m, min(2.4, h_m), d_m, color_hex="#B59574", tag="wardrobe_body")
            _emit("frame", 0.0, 0.08, d_m * 0.5 + 0.01, 0.03, min(2.2, h_m - 0.15), 0.02, color_hex="#262A30", tag="wardrobe_trim")
        elif sub == "sofa":
            _emit("wood", 0.0, 0.0, 0.0, w_m, 0.16, d_m, color_hex="#7A5638", tag="sofa_base")
            _emit("cornice", 0.0, 0.16, 0.05, w_m - 0.16, 0.24, d_m * 0.78, color_hex="#E8E2D7", tag="sofa_seat")
            _emit("cornice", 0.0, 0.36, -d_m * 0.36, w_m - 0.06, 0.36, max(0.18, d_m * 0.22), color_hex="#DFD8CB", tag="sofa_back")
        elif sub == "dining":
            _emit("wood", 0.0, 0.68, 0.0, w_m, 0.06, d_m, color_hex="#9B724B", tag="dining_top")
            _emit("frame", -w_m * 0.38, 0.0, -d_m * 0.34, 0.06, 0.68, 0.06, color_hex="#25292E", tag="dining_leg")
            _emit("frame", w_m * 0.38, 0.0, -d_m * 0.34, 0.06, 0.68, 0.06, color_hex="#25292E", tag="dining_leg")
            _emit("frame", -w_m * 0.38, 0.0, d_m * 0.34, 0.06, 0.68, 0.06, color_hex="#25292E", tag="dining_leg")
            _emit("frame", w_m * 0.38, 0.0, d_m * 0.34, 0.06, 0.68, 0.06, color_hex="#25292E", tag="dining_leg")
        elif sub == "kitchen":
            _emit("wood", 0.0, 0.0, 0.0, w_m, 0.82, d_m, color_hex="#7B593E", tag="kitchen_lower")
            _emit("stone", 0.0, 0.82, 0.0, w_m + 0.02, 0.06, d_m + 0.02, color_hex="#EDEAE4", tag="kitchen_counter")
            _emit("frame", -w_m * 0.24, 0.88, 0.0, min(0.56, w_m * 0.28), 0.04, min(0.42, d_m * 0.7), color_hex="#8D959E", tag="kitchen_sink")
            _emit("frame", w_m * 0.24, 0.88, 0.0, min(0.62, w_m * 0.30), 0.03, min(0.44, d_m * 0.72), color_hex="#1D2228", tag="kitchen_hob")
            _emit("wood", 0.0, 1.48, -d_m * 0.16, w_m, 0.62, min(0.36, d_m * 0.65), color_hex="#C8B69F", tag="kitchen_upper")
            _emit("emissive", 0.0, 1.45, -d_m * 0.06, w_m * 0.86, 0.03, 0.04, color_hex="#FFE2B0", tag="kitchen_led")
        elif sub == "desk":
            _emit("wood", 0.0, 0.70, 0.0, w_m, 0.05, d_m, color_hex="#8C6445", tag="desk_top")
            _emit("frame", -w_m * 0.42, 0.0, 0.0, 0.06, 0.70, d_m * 0.82, color_hex="#282C32", tag="desk_leg_l")
            _emit("frame", w_m * 0.42, 0.0, 0.0, 0.06, 0.70, d_m * 0.82, color_hex="#282C32", tag="desk_leg_r")
        elif sub == "tv_console":
            _emit("wood", 0.0, 0.08, 0.0, w_m, 0.44, d_m, color_hex="#6D4B32", tag="tv_console")
            _emit("frame", 0.0, 0.68, -d_m * 0.25, min(1.6, w_m * 0.7), 0.82, 0.05, color_hex="#1D2228", tag="tv_screen")
        elif sub == "altar":
            _emit("wood", 0.0, 0.0, 0.0, w_m, 1.25, d_m, color_hex="#6A3E24", tag="altar_table")
        else:
            _emit("wood", 0.0, 0.0, 0.0, w_m, min(1.8, h_m), d_m, color_hex="#A38365", tag="cabinet_body")


def _build_bim_alignment_and_extras(
    elems: list[dict[str, Any]],
    spec: dict[str, Any],
    core_box: dict[str, float],
    floors: int,
    floor_h: float,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, Any]], list[list[float]]]:
    """Compute OpenBIM-to-Blueprint3D coordinate transform + wing structure + branch MEP + 2D floorplan zones."""
    site = spec.get("site") or {}
    site_w_m = round(float(site.get("width_mm") or (core_box["sx"] * 1000)) / 1000.0, 3)
    site_d_m = round(float(site.get("depth_mm") or (core_box["sz"] * 1000)) / 1000.0, 3)

    # Bounding box of real OpenBIM walls in CadFabric mm space
    bim_walls = [w for w in (spec.get("walls") or []) if isinstance(w.get("start_mm"), list) and isinstance(w.get("end_mm"), list)]
    if bim_walls:
        xs = [float(w["start_mm"][0]) / 1000.0 for w in bim_walls] + [float(w["end_mm"][0]) / 1000.0 for w in bim_walls]
        ys = [float(w["start_mm"][1]) / 1000.0 for w in bim_walls] + [float(w["end_mm"][1]) / 1000.0 for w in bim_walls]
        src_min_x, src_max_x = min(xs), max(xs)
        src_min_y, src_max_y = min(ys), max(ys)
    else:
        fsb = float(site.get("front_setback_mm") or 1000) / 1000.0
        rsb = float(site.get("rear_setback_mm") or 1000) / 1000.0
        src_min_x, src_max_x = 0.0, site_w_m
        src_min_y, src_max_y = fsb, max(fsb + 4.0, site_d_m - rsb)

    f1_ext = [e for e in elems if e.get("partId") == "wall" and int(e.get("floor") or 1) == 1 and e.get("tag") == "exterior_wall"]
    if f1_ext:
        ux0 = min(float(e["pos"][0]) - float(e["size"][0]) * 0.5 for e in f1_ext)
        ux1 = max(float(e["pos"][0]) + float(e["size"][0]) * 0.5 for e in f1_ext)
        uz0 = min(float(e["pos"][2]) - float(e["size"][2]) * 0.5 for e in f1_ext)
        uz1 = max(float(e["pos"][2]) + float(e["size"][2]) * 0.5 for e in f1_ext)
        dst_cx, dst_cz = (ux0 + ux1) * 0.5, (uz0 + uz1) * 0.5
        dst_w, dst_d = max(core_box["sx"], ux1 - ux0), max(core_box["sz"], uz1 - uz0)
    else:
        dst_cx, dst_cz, dst_w, dst_d = core_box["cx"], core_box["cz"], core_box["sx"], core_box["sz"]

    bim_transform = {
        "siteWidthM": site_w_m,
        "siteDepthM": site_d_m,
        "srcMinX": round(src_min_x, 3),
        "srcMaxX": round(src_max_x, 3),
        "srcMinY": round(src_min_y, 3),
        "srcMaxY": round(src_max_y, 3),
        "dstCenterX": round(dst_cx, 3),
        "dstCenterZ": round(dst_cz, 3),
        "dstWidth": round(dst_w, 3),
        "dstDepth": round(dst_d, 3),
        "plinthY": round(core_box["y0"], 3),
        "floorCount": floors,
        "floorHeight": round(floor_h, 3),
    }

    # Extra wing structure (columns/beams outside core + roof trusses for pitched roofs)
    wing_cols: list[dict[str, Any]] = []
    wing_beams: list[dict[str, Any]] = []
    wing_trusses: list[dict[str, Any]] = []
    cols_2d: list[list[float]] = []

    def _to_fp_xy(wx: float, wz: float) -> list[float]:
        fx = _clamp(site_w_m * 0.5 + wx, 0.1, max(0.2, site_w_m - 0.1))
        fz_cad = _clamp(site_d_m * 0.5 + wz, 0.1, max(0.2, site_d_m - 0.1))
        return [round(fx, 2), round(fz_cad, 2)]

    for el in elems:
        pid = str(el.get("partId") or "")
        kind = str(el.get("kind") or "box")
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        if pid == "column" and kind == "box":
            s = el.get("size") or [0.2, 3.0, 0.2]
            wing_cols.append({"pos": pos, "size": s, "floor": int(el.get("floor") or 1)})
            cols_2d.append(_to_fp_xy(float(pos[0]), float(pos[2])))
        elif kind in ("hip_roof", "gable_roof"):
            s = el.get("size") or [4.0, 1.5, 4.0]
            bs = el.get("baseSize") or [s[0], s[2]]
            cx, y0, cz = float(pos[0]), float(pos[1]), float(pos[2])
            bw, bd = float(bs[0]), float(bs[1])
            rh = float(s[1])
            if kind == "hip_roof":
                ridge_z = bd >= bw
                h_ridge = max(0.25, (bd if ridge_z else bw) * 0.5 - min(bw, bd) * 0.32)
                ra = [cx, y0 + rh, cz - h_ridge] if ridge_z else [cx - h_ridge, y0 + rh, cz]
                rb = [cx, y0 + rh, cz + h_ridge] if ridge_z else [cx + h_ridge, y0 + rh, cz]
                wing_trusses.append([ra, rb])
                for corner in ([cx - bw * 0.5, y0, cz - bd * 0.5], [cx + bw * 0.5, y0, cz - bd * 0.5], [cx - bw * 0.5, y0, cz + bd * 0.5], [cx + bw * 0.5, y0, cz + bd * 0.5]):
                    target = ra if ((corner[2] < cz) if ridge_z else (corner[0] < cx)) else rb
                    wing_trusses.append([corner, target])
            else:
                ra_x = str(el.get("ridgeAxis") or "x").lower() == "x"
                ra = [cx - bw * 0.5, y0 + rh, cz] if ra_x else [cx, y0 + rh, cz - bd * 0.5]
                rb = [cx + bw * 0.5, y0 + rh, cz] if ra_x else [cx, y0 + rh, cz + bd * 0.5]
                wing_trusses.append([ra, rb])
                for frac in (-0.36, 0.0, 0.36):
                    if ra_x:
                        rx = cx + frac * bw
                        wing_trusses.append([[rx, y0, cz - bd * 0.5], [rx, y0 + rh, cz]])
                        wing_trusses.append([[rx, y0, cz + bd * 0.5], [rx, y0 + rh, cz]])
                    else:
                        rz = cz + frac * bd
                        wing_trusses.append([[cx - bw * 0.5, y0, rz], [cx, y0 + rh, rz]])
                        wing_trusses.append([[cx + bw * 0.5, y0, rz], [cx, y0 + rh, rz]])

    # Extra wing MEP pipes/conduits linking main core -> pools/tanks/outdoor lights
    wing_mep: list[dict[str, Any]] = []
    core_src = [round(core_box["cx"], 2), round(core_box["y0"] + 0.45, 2), round(core_box["cz"] - core_box["sz"] * 0.25, 2)]
    for el in elems:
        pid = str(el.get("partId") or "")
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        if pid == "water":
            px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
            wing_mep.append({"system": "waterSupply", "radius": 0.032, "pts": [core_src, [px - 0.4, 0.12, core_src[2]], [px - 0.4, 0.12, pz], [px - 0.4, py, pz]]})
            wing_mep.append({"system": "waterDrain", "radius": 0.045, "pts": [[px + 0.4, py, pz], [px + 0.4, 0.08, pz], [px + 0.4, 0.08, site_d_m * 0.48]]})
        elif pid == "tank":
            px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
            wing_mep.append({"system": "waterSupply", "radius": 0.035, "pts": [[core_box["cx"], core_box["y0"] + 0.5, core_src[2]], [px, core_box["y0"] + 0.5, pz], [px, py, pz]]})
        elif pid == "light" and int(el.get("floor") or 1) == 1:
            px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
            wing_mep.append({"system": "lighting", "radius": 0.018, "pts": [[core_box["cx"], floor_h * 0.72, pz - 0.25], [px, py, pz]]})

    # Multi-volume 2D floorplan zones (porticos, pools, pergolas, terraces)
    fp_zones: list[dict[str, Any]] = []
    for el in elems:
        pid = str(el.get("partId") or "")
        tag = str(el.get("tag") or "")
        if pid in ("water", "pergola", "column") or tag in ("cantilever_wing", "shop_awning", "container_deck", "wood_soffit"):
            s = el.get("size") or [2.0, 1.0, 2.0]
            if pid == "column" and (float(s[0]) > 0.6 or float(s[2]) > 0.6):
                continue
            pos = el.get("pos") or [0.0, 0.0, 0.0]
            zw = max(0.35, float(s[0]))
            zh = max(0.35, float(s[2]))
            zx = _clamp(site_w_m * 0.5 + float(pos[0]) - zw * 0.5, 0.0, site_w_m)
            # In floorplanModel.js: y=0 rear -> y=siteD front. worldZ>0 = front -> fpY = siteD*0.5 + worldZ!
            zy = _clamp(site_d_m * 0.5 + float(pos[2]) - zh * 0.5, 0.0, site_d_m)
            label_map = {
                "water": "Hồ bơi / Tiểu cảnh nước",
                "pergola": "Giàn Pergola / Sân hiên",
                "column": "Trụ sảnh / Cột hiên",
                "cantilever_wing": "Khối đua tầng 2",
                "container_deck": "Sân sàn gỗ",
                "wood_soffit": "Mái hiên đón",
            }
            fp_zones.append({
                "floor": max(1, min(floors, int(el.get("floor") or 1))) if int(el.get("floor") or 1) < 99 else floors,
                "kind": pid if pid in ("water", "pergola", "column") else "wing",
                "label": label_map.get(pid) or label_map.get(tag) or "Khối kiến trúc",
                "x": round(zx, 2),
                "y": round(zy, 2),
                "w": round(zw, 2),
                "h": round(zh, 2),
            })

    return (
        bim_transform,
        {"columns": wing_cols, "beams": wing_beams, "roofTrusses": wing_trusses},
        {"pipes": wing_mep},
        fp_zones,
        cols_2d,
    )


def _seal_vertical_gaps(elems: list[dict[str, Any]], floors: int) -> None:
    """Guarantee zero vertical air gaps between consecutive storeys and beneath the rooftop."""
    ignore_tags = {
        "veranda_awning",
        "sloped_awning",
        "left_blade_fin",
        "party_wall",
        "yard_turf",
        "front_court",
        "driveway",
    }
    max_fl = max([int(e.get("floor") or 1) for e in elems if 1 <= int(e.get("floor") or 1) < 99] or [max(1, floors)])

    for f in range(1, max_fl):
        prev_top = -1e9
        next_bot = 1e9
        for el in elems:
            fl = int(el.get("floor") or 1)
            pid = str(el.get("partId") or "")
            if pid not in ("wall", "slab") or str(el.get("tag") or "") in ignore_tags:
                continue
            pos = el.get("pos") or [0.0, 0.0, 0.0]
            sz = el.get("size") or [0.0, 0.0, 0.0]
            if len(sz) < 2:
                continue
            py, sy = float(pos[1]), float(sz[1])
            if fl == f:
                prev_top = max(prev_top, py + sy * 0.5)
            elif fl == f + 1:
                next_bot = min(next_bot, py - sy * 0.5)
        gap = next_bot - prev_top
        if prev_top > -1e8 and next_bot < 1e8 and 0.015 < gap < 0.40:
            for el in elems:
                if int(el.get("floor") or 1) != f or str(el.get("partId") or "") != "wall":
                    continue
                if str(el.get("tag") or "") in ignore_tags:
                    continue
                pos = el.get("pos")
                sz = el.get("size")
                if not isinstance(pos, list) or not isinstance(sz, list) or len(sz) < 2:
                    continue
                py, sy = float(pos[1]), float(sz[1])
                if py + sy * 0.5 >= prev_top - 0.05:
                    sz[1] = round(sy + gap, 4)
                    pos[1] = round(py + gap * 0.5, 4)

    top_struct_y = -1e9
    min_roof_y = 1e9
    for el in elems:
        fl = int(el.get("floor") or 1)
        pid = str(el.get("partId") or "")
        tag = str(el.get("tag") or "")
        if tag in ignore_tags:
            continue
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        sz = el.get("size") or [0.0, 0.0, 0.0]
        if fl < 99 and pid in ("wall", "slab", "cornice") and len(sz) >= 2:
            top_struct_y = max(top_struct_y, float(pos[1]) + float(sz[1]) * 0.5)
        elif fl >= 99 and pid in ("roof", "cornice"):
            k = str(el.get("kind") or "")
            py = float(pos[1])
            sy = float(sz[1]) if len(sz) >= 2 else 0.0
            ymin = py if k in ("hip_roof", "gable_roof") else (py - sy * 0.5)
            min_roof_y = min(min_roof_y, ymin)
    roof_gap = min_roof_y - top_struct_y
    if top_struct_y > -1e8 and min_roof_y < 1e8 and 0.015 < roof_gap < 0.65:
        for el in elems:
            if int(el.get("floor") or 1) >= 99 and isinstance(el.get("pos"), list) and len(el["pos"]) >= 2:
                el["pos"][1] = round(float(el["pos"][1]) - roof_gap, 4)


def sanitize_coplanar_seams(elems: list[dict[str, Any]]) -> int:
    """Eliminate coplanar outer-face Z-fighting between slabs & exterior walls and remove duplicate canopies."""
    fixed = 0
    ext_walls = [
        e for e in elems
        if e.get("partId") == "wall"
        and e.get("tag") not in ("interior_partition", "left_blade_fin", "party_wall")
        and isinstance(e.get("pos"), list) and isinstance(e.get("size"), list)
        and len(e["pos"]) >= 3 and len(e["size"]) >= 3
    ]
    for sl in elems:
        if sl.get("partId") != "slab" or sl.get("tag") == "balcony_cantilever_slab":
            continue
        if int(sl.get("floor") or 1) >= 99 or str(sl.get("kind") or "box") != "box":
            continue
        sp, ss = sl.get("pos"), sl.get("size")
        if not isinstance(sp, list) or not isinstance(ss, list) or len(sp) < 3 or len(ss) < 3:
            continue
        sx0, sx1 = float(sp[0]) - float(ss[0]) * 0.5, float(sp[0]) + float(ss[0]) * 0.5
        sy0, sy1 = float(sp[1]) - float(ss[1]) * 0.5, float(sp[1]) + float(ss[1]) * 0.5
        sz0, sz1 = float(sp[2]) - float(ss[2]) * 0.5, float(sp[2]) + float(ss[2]) * 0.5
        if sx1 - sx0 < 0.5 or sz1 - sz0 < 0.5:
            continue
        nsx0, nsx1, nsz0, nsz1 = sx0, sx1, sz0, sz1
        for wl in ext_walls:
            wp, ws = wl["pos"], wl["size"]
            wy0, wy1 = float(wp[1]) - float(ws[1]) * 0.5, float(wp[1]) + float(ws[1]) * 0.5
            if min(sy1, wy1) - max(sy0, wy0) <= 0.01:
                continue
            wx0, wx1 = float(wp[0]) - float(ws[0]) * 0.5, float(wp[0]) + float(ws[0]) * 0.5
            wz0, wz1 = float(wp[2]) - float(ws[2]) * 0.5, float(wp[2]) + float(ws[2]) * 0.5
            if min(sz1, wz1) - max(sz0, wz0) > 0.25:
                if abs(sx0 - wx0) < 0.025 and (nsx1 - (wx0 + 0.04)) >= 0.35:
                    nsx0 = max(nsx0, wx0 + 0.04)
                if abs(sx1 - wx1) < 0.025 and ((wx1 - 0.04) - nsx0) >= 0.35:
                    nsx1 = min(nsx1, wx1 - 0.04)
            if min(sx1, wx1) - max(sx0, wx0) > 0.25:
                if abs(sz0 - wz0) < 0.025 and (nsz1 - (wz0 + 0.04)) >= 0.35:
                    nsz0 = max(nsz0, wz0 + 0.04)
                if abs(sz1 - wz1) < 0.025 and ((wz1 - 0.04) - nsz0) >= 0.35:
                    nsz1 = min(nsz1, wz1 - 0.04)
        if (nsx0 != sx0 or nsx1 != sx1 or nsz0 != sz0 or nsz1 != sz1) and (nsx1 - nsx0) >= 0.3 and (nsz1 - nsz0) >= 0.3:
            sp[0] = round((nsx0 + nsx1) * 0.5, 4)
            ss[0] = round(nsx1 - nsx0, 4)
            sp[2] = round((nsz0 + nsz1) * 0.5, 4)
            ss[2] = round(nsz1 - nsz0, 4)
            fixed += 1

    # Deduplicate overlapping same-floor canopies/soffits whose 3D AABBs intersect > 40%
    seen_canopies: list[tuple[int, str, float, float, float, float, float, float]] = []
    deduped: list[dict[str, Any]] = []
    for el in elems:
        tag = str(el.get("tag") or "")
        if tag in ("cantilever_slab", "wood_soffit") and isinstance(el.get("pos"), list) and isinstance(el.get("size"), list) and len(el["pos"]) >= 3 and len(el["size"]) >= 3:
            fl = int(el.get("floor") or 1)
            px, py, pz = [float(v) for v in el["pos"][:3]]
            sx, sy, sz = [float(v) for v in el["size"][:3]]
            a0 = (fl, tag, px - sx * 0.5, px + sx * 0.5, py - sy * 0.5, py + sy * 0.5, pz - sz * 0.5, pz + sz * 0.5)
            vol = max(1e-6, sx * sy * sz)
            is_dup = False
            for b in seen_canopies:
                if b[0] != a0[0] or b[1] != a0[1]:
                    continue
                ox = max(0.0, min(a0[3], b[3]) - max(a0[2], b[2]))
                oy = max(0.0, min(a0[5], b[5]) - max(a0[4], b[4]))
                oz = max(0.0, min(a0[7], b[7]) - max(a0[6], b[6]))
                b_vol = max(1e-6, (b[3] - b[2]) * (b[5] - b[4]) * (b[7] - b[6]))
                if (ox * oy * oz) / min(vol, b_vol) > 0.40:
                    is_dup = True
                    fixed += 1
                    break
            if is_dup:
                continue
            seen_canopies.append(a0)
        deduped.append(el)
    if len(deduped) != len(elems):
        elems[:] = deduped
    return fixed


def compile_template_3d_blueprint(
    spec: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compile a full deterministic multi-volume `blueprint_3d` payload from `spec` + context."""
    ctx_in = dict(context or spec.get("template_3d_context") or {})
    ext = spec.get("exterior") or {}
    studio = spec.get("studio") or {}
    part_mats = studio.get("partMaterials") or {}
    site = spec.get("site") or {}

    template_id = str(ctx_in.get("template_id") or ext.get("previewTemplateId") or "").strip()
    house_type_id = str(ctx_in.get("house_type_id") or spec.get("house_type_id") or "nha_pho").strip()
    image_url = str(ctx_in.get("image_url") or ext.get("previewImageUrl") or "").strip()
    custom_facade_spec = ctx_in.get("custom_facade_spec")
    arch_id = resolve_archetype_id(template_id, house_type_id, image_url, ext, custom_facade_spec=custom_facade_spec)

    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    floors = max(
        1,
        min(
            7,
            len(storeys) if storeys else _safe_int(spec.get("floors"), _safe_int(ext.get("floors"), 3)),
        ),
    )
    raw_w = site.get("width")
    if raw_w is None and site.get("width_mm") is not None:
        raw_w = float(site["width_mm"]) / 1000.0
    width = _clamp(_safe_float(raw_w if raw_w is not None else spec.get("building_width"), 5.2), 3.6, 18.5)

    raw_d = site.get("depth")
    if raw_d is None and site.get("depth_mm") is not None:
        raw_d = max(
            5.5,
            (float(site["depth_mm"]) - float(site.get("front_setback_mm") or 0) - float(site.get("rear_setback_mm") or 0)) / 1000.0,
        )
    depth = _clamp(_safe_float(raw_d if raw_d is not None else spec.get("building_depth"), 12.0), 6.0, 22.0)

    raw_fh = (float(storeys[-1].get("height_mm") or 3450) / 1000.0) if storeys else _safe_float(spec.get("floor_height"), 3.45)
    storey_heights_m = [
        _clamp(float(s.get("height_mm") or 3450) / 1000.0, 2.6, 6.0)
        for s in storeys
    ] if storeys else []
    floor_h = _clamp(raw_fh, 2.75, 4.4)
    roof_kind = _infer_roof_kind(spec, arch_id)

    cv_info = ctx_in.get("cv_info") or {}
    ai_syn = ctx_in.get("ai_synthesis") or (spec.get("ai_synthesis") if isinstance(spec.get("ai_synthesis"), dict) else {}) or {}
    build_plan = (
        (spec.get("architectural_plan", {}).get("build_plan") if isinstance(spec.get("architectural_plan"), dict) else None)
        or ctx_in.get("build_plan")
        or (ctx_in.get("architectural_plan") if isinstance(ctx_in.get("architectural_plan"), dict) else None)
        or (ai_syn.get("build_plan") if isinstance(ai_syn.get("build_plan"), dict) else None)
        or {}
    )
    bp_roof = build_plan.get("roof") if isinstance(build_plan.get("roof"), dict) else {}
    bp_fc = build_plan.get("facade_components") if isinstance(build_plan.get("facade_components"), dict) else {}
    bp_pal = build_plan.get("palette") if isinstance(build_plan.get("palette"), dict) else {}
    ai_palette = ai_syn.get("palette") if isinstance(ai_syn.get("palette"), dict) else {}

    if not str(ext.get("roofType") or "").strip() and bp_roof.get("roof_kind"):
        roof_kind = str(bp_roof["roof_kind"]).lower()
    elif bp_roof.get("roof_kind") == "mansard":
        roof_kind = "mansard"

    if (
        (build_plan.get("use_custom_facade") and not template_id)
        or (build_plan.get("use_custom_facade") and build_plan.get("has_explicit_floors_spec"))
        or (arch_id not in _ARCHETYPE_BUILDERS)
    ):
        arch_id = "custom_uploaded_facade" if build_plan.get("use_custom_facade") else str(build_plan.get("selected_archetype") or arch_id)

    railing_raw = str(ext.get("railingType") or ext.get("railingStyle") or bp_fc.get("railing_style") or "glass").lower()
    if any(k in railing_raw for k in ("balustrade", "con tiện", "con tien", "lục bình")):
        railing_style = "balustrade"
    elif "iron" in railing_raw or "sắt" in railing_raw or "sat" in railing_raw:
        railing_style = "iron"
    else:
        railing_style = "glass"

    wall_hex = _norm_hex(
        part_mats.get("wall") or part_mats.get("walls") or ext.get("wallHex") or bp_pal.get("wall_hex") or ai_palette.get("wallHex") or ai_palette.get("wall_hex"),
        "#F5F2EB",
    )
    stone_hex = _norm_hex(
        part_mats.get("plinth") or ext.get("stoneHex") or bp_pal.get("stone_hex") or ai_palette.get("stoneHex") or ai_palette.get("trim_hex"),
        "#525862",
    )
    wood_hex = _norm_hex(
        part_mats.get("louvers") or part_mats.get("facade") or ext.get("woodHex") or bp_pal.get("wood_hex") or ai_palette.get("woodHex") or ai_palette.get("wood_hex"),
        "#C57C40",
    )
    soffit_hex = _norm_hex(part_mats.get("soffit") or ext.get("soffitHex") or bp_pal.get("soffit_hex") or wood_hex, "#CE8A4E")
    roof_hex = _norm_hex(
        part_mats.get("roof") or ext.get("roofHex") or bp_pal.get("roof_hex") or ai_palette.get("roofHex") or ai_palette.get("roof_hex") or cv_info.get("roof_hint_hex"),
        "#2F3640",
    )
    frame_hex = _norm_hex(
        part_mats.get("frame") or ext.get("frameHex") or bp_pal.get("frame_hex") or ai_palette.get("frameHex") or ai_palette.get("frame_hex"),
        "#1E242E",
    )
    slab_hex = _norm_hex(part_mats.get("slab") or bp_pal.get("trim_hex") or wall_hex, "#EAE4D8")
    cornice_hex = _norm_hex(part_mats.get("cornice") or bp_pal.get("cornice_hex") or "#F8F6F0", "#F8F6F0")
    container_hex = _norm_hex(part_mats.get("container") or "#38414E", "#38414E")

    palette = {
        "wall": wall_hex,
        "stone": stone_hex,
        "wood": wood_hex,
        "soffit": soffit_hex,
        "roof": roof_hex,
        "frame": frame_hex,
        "slab": slab_hex,
        "cornice": cornice_hex,
        "container": container_hex,
        "glass": "#9BC2DC",
        "railing_glass": "#AED2EA",
        "water": "#1DB5CC",
        "foliage": "#3B7A43",
        "soil": "#4B3B2B",
        "emissive": "#FFE29A",
        "yard": "#5E8B4F",
        "metal": "#C9D2DC",
    }

    ext_cfg = spec.get("exterior_config") if isinstance(spec.get("exterior_config"), dict) else {}
    build_ctx = {
        "width": width,
        "depth": depth,
        "floors": floors,
        "floor_h": floor_h,
        "storey_heights": storey_heights_m or [floor_h] * floors,
        "roof_kind": roof_kind,
        "railing_style": railing_style,
        "door_style": str(ext.get("doorStyle") or ext_cfg.get("door_style") or "glass-sliding"),
        "door_size": str(ext_cfg.get("door_size") or "medium"),
        "window_style": str(ext.get("windowStyle") or ext_cfg.get("window_style") or "modern-alu"),
        "window_count": _safe_int(ext_cfg.get("window_count"), 3),
        "balcony_depth": _clamp(_safe_float(ext.get("balconyDepth") if ext.get("balconyDepth") is not None else ext_cfg.get("balcony_depth_m"), 1.2), 0.4, 2.8),
        "gate_style": str(ext.get("gateStyle") or ext_cfg.get("gate_style") or "modern-slat"),
        "cv_info": cv_info,
        "ai_synthesis": ai_syn,
        "build_plan": build_plan,
        "custom_facade_spec": custom_facade_spec if isinstance(custom_facade_spec, dict) else {},
    }
    builder = _ARCHETYPE_BUILDERS.get(arch_id, _build_townhouse_left_fin)
    elems = builder(build_ctx)

    # Honor explicit negative overrides from chat/plan updates on top of base archetype
    # while preserving explicit per-bay features requested in floors_spec.
    fs_bays = [
        bay
        for fs in (build_plan.get("floors_spec") or [])
        if isinstance(fs, dict)
        for bay in (fs.get("bays") or [])
        if isinstance(bay, dict)
    ]
    has_fs = bool(build_plan.get("has_explicit_floors_spec"))
    fs_has_louvers = has_fs and any(str(b.get("kind") or "").lower() == "louver_screen" for b in fs_bays)
    fs_has_canopy = has_fs and any(bool(b.get("has_canopy")) for b in fs_bays)
    fs_has_arches = has_fs and any(
        str(b.get("kind") or "").lower() == "arch_window" or bool(b.get("has_arch"))
        for b in fs_bays
    )

    if bp_fc.get("has_wood_louvers") is False and not fs_has_louvers:
        elems = [e for e in elems if e.get("partId") != "louvers"]
    if bp_fc.get("has_canopy") is False and not fs_has_canopy:
        elems = [e for e in elems if e.get("tag") not in ("cantilever_slab", "canopy", "awning")]
    if "portico_columns" in bp_fc and str(bp_fc.get("portico_columns") or "").lower() == "none":
        elems = [e for e in elems if e.get("tag") != "portico_column"]
    if bp_fc.get("has_cornices") is False:
        elems = [e for e in elems if e.get("tag") != "floor_cornice"]
    if bp_fc.get("has_arches") is False and not fs_has_arches:
        elems = [e for e in elems if e.get("tag") != "arch_trim"]
    if bp_fc.get("has_pergola") is False:
        elems = [e for e in elems if e.get("partId") != "pergola"]

    # Apply exterior extras, AI synthesis flags, and Stage 05 parametric details
    extras_raw = ext.get("extras")
    cfg_extras_raw = ext_cfg.get("extras")
    has_explicit_extras = isinstance(extras_raw, list) or isinstance(cfg_extras_raw, list)
    extras_set = {
        str(x).strip().lower()
        for src in (extras_raw or [], cfg_extras_raw or [])
        for x in src
        if str(x).strip()
    }

    want_pool = any("pool" in x or "hồ bơi" in x for x in extras_set) or (
        not has_explicit_extras and bool(ai_syn.get("has_pool") or ext.get("hasPool"))
    )
    if want_pool and not any(e.get("partId") == "water" for e in elems):
        _add_pool(elems, width * 0.25, 0.02, depth * 0.5 + 2.2, max(3.6, width * 0.4), 2.4)
    elif has_explicit_extras and not any("pool" in x or "hồ bơi" in x for x in extras_set):
        elems = [
            e for e in elems
            if e.get("partId") != "water" and e.get("tag") not in ("pool_coping", "infinity_pool")
        ]

    if any("pergola" in x for x in extras_set) and not any(e.get("partId") == "pergola" for e in elems):
        _add_pergola(
            elems,
            0.0,
            floors * floor_h + 0.16,
            depth * 0.12,
            width * 0.72,
            min(4.2, depth * 0.34),
            floor=99,
            post_h=2.1,
            rafters=7,
            with_vines=True,
        )

    if any("louver" in x or "lam" in x for x in extras_set) and not any(e.get("partId") == "louvers" for e in elems) and floors >= 2:
        _add_louvers(
            elems,
            -width * 0.28,
            floor_h + 0.16,
            depth * 0.5 + 0.36,
            max(0.85, width * 0.22),
            max(1.8, floor_h - 0.24),
            floor=2,
        )

    gate_style_cfg = build_ctx["gate_style"].lower()
    if gate_style_cfg in ("none", "open-none"):
        elems = [e for e in elems if e.get("partId") != "gate" and e.get("tag") != "gate_pillar"]
    elif gate_style_cfg and not any(e.get("partId") == "gate" for e in elems):
        _add_entrance_sconces_and_gate(elems, 0.0, 0.18, depth * 0.5, width, floor_h, depth, gate_style=gate_style_cfg, add_sconces=False, add_gate=True)

    skylight_m2 = _safe_float(spec.get("skylight_area_m2"), 0.0)
    if (any("skylight" in x or "giếng trời" in x for x in extras_set) or skylight_m2 > 0.1) and not any(e.get("tag") == "roof_skylight" for e in elems):
        eff_sk_area = _clamp(skylight_m2 if skylight_m2 > 0.1 else 3.2, 1.2, 12.0)
        sk_w = round(min(width * 0.48, math.sqrt(eff_sk_area * 1.35)), 4)
        sk_d = round(eff_sk_area / max(0.6, sk_w), 4)
        sk_y = floors * floor_h + 0.22
        elems.append(_box("frame", "frame", 0.0, sk_y, -depth * 0.08, sk_w + 0.16, 0.12, sk_d + 0.16, floor=99, tag="roof_skylight_frame"))
        elems.append(_box("glass", "glass", 0.0, sk_y + 0.05, -depth * 0.08, sk_w, 0.07, sk_d, floor=99, tag="roof_skylight"))

    if ext_cfg.get("_trees_user_modified") and isinstance(ext_cfg.get("trees"), list):
        elems = [
            e for e in elems
            if not (e.get("partId") == "greenery" and e.get("tag") != "pergola_canopy")
        ]
        for t in ext_cfg["trees"]:
            tx = _safe_float(t.get("x"), -0.35) * max(4.0, width * 0.9)
            tz = _safe_float(t.get("z"), 0.65) * max(4.5, depth * 0.85)
            tsc = _clamp(_safe_float(t.get("scale"), 0.95), 0.55, 1.55)
            _add_tree(elems, tx, 0.0, tz, scale=tsc, floor=1)

    roof_slope_pct = _safe_float(spec.get("roof_slope_pct"), 0.0)
    if roof_slope_pct > 0:
        for el in elems:
            if el.get("kind") in ("hip_roof", "gable_roof") and isinstance(el.get("size"), list) and len(el["size"]) == 3:
                span_ref = min(float(el["size"][0]), float(el["size"][2])) if el["kind"] == "hip_roof" else (
                    float(el["size"][2]) if el.get("ridgeAxis") == "x" else float(el["size"][0])
                )
                el["size"][1] = round(_clamp(span_ref * 0.5 * (roof_slope_pct / 100.0), 0.45, 4.8), 4)

    # Transform solid architectural wall blocks into genuine hollow OpenBIM shells + interiors + OpenBIM alignment
    core_box = _find_primary_core_bounds(elems, width, depth, floor_h)
    _apply_architectural_plan_details(elems, build_plan, core_box, width, depth, floors, floor_h)
    if not any(e.get("partId") == "light" and int(e.get("floor") or 1) == 1 for e in elems):
        _add_entrance_sconces_and_gate(
            elems,
            float(core_box.get("cx") or 0.0),
            float(core_box.get("y0") or 0.20),
            float(core_box.get("cz") or 0.0) + float(core_box.get("sz") or depth) * 0.5,
            float(core_box.get("sx") or width),
            floor_h,
            depth,
            add_sconces=True,
            add_gate=False,
        )
    _enforce_exterior_trees_outside_house(elems, core_box, width, depth)
    stair_void = (
        (core_box["cx"] - core_box["sx"] * 0.24, core_box["cz"] - core_box["sz"] * 0.06, 1.55, 2.35)
        if (floors >= 2 and core_box["sx"] >= 3.8 and core_box["sz"] >= 5.2)
        else None
    )
    wall_t_m = _clamp(_safe_float(spec.get("ext_wall_thickness_mm"), 220.0) / 1000.0, 0.11, 0.40)
    elems = _hollowize_building_volumes(elems, floors, floor_h, stair_void, wall_t=wall_t_m)
    _add_interior_bim_contents(elems, core_box, floors, floor_h, stair_void)
    bim_transform, wing_structure, wing_mep, fp_zones, cols_2d = _build_bim_alignment_and_extras(
        elems, spec, core_box, floors, floor_h
    )

    # Reflect Stage 04/05 per-storey heights accurately onto blueprint_3d elements
    if storey_heights_m and len(storey_heights_m) >= floors and any(abs(h - floor_h) > 0.02 for h in storey_heights_m[:floors]):
        plinth_y = float(core_box.get("y0") or 0.18)
        cum_y = [plinth_y]
        for fh_i in storey_heights_m[:floors]:
            cum_y.append(cum_y[-1] + fh_i)
        old_top = plinth_y + floors * floor_h
        new_top = cum_y[-1]
        for el in elems:
            fl_i = int(el.get("floor") or 1)
            pos = el.get("pos")
            if not isinstance(pos, list) or len(pos) < 3:
                continue
            if fl_i >= 99 or el.get("partId") == "roof":
                pos[1] = round(float(pos[1]) + (new_top - old_top), 4)
            elif 1 <= fl_i <= floors:
                old_base = plinth_y + (fl_i - 1) * floor_h
                new_base = cum_y[fl_i - 1]
                sc_h = storey_heights_m[fl_i - 1] / max(0.5, floor_h)
                if el.get("kind") in ("hip_roof", "gable_roof"):
                    pos[1] = round(new_base + (float(pos[1]) - old_base) * sc_h, 4)
                else:
                    pos[1] = round(new_base + (float(pos[1]) - old_base) * sc_h, 4)
                    if isinstance(el.get("size"), list) and len(el["size"]) >= 2:
                        el["size"][1] = round(float(el["size"][1]) * sc_h, 4)

    # Sync confirmed Stage 04/current interior walls into blueprint_3d so 2D & 3D partitions always match
    int_walls = [w for w in (spec.get("walls") or []) if not w.get("is_exterior") and isinstance(w.get("start_mm"), list) and isinstance(w.get("end_mm"), list)]
    if int_walls:
        elems = [e for e in elems if e.get("tag") != "interior_partition"]
        st_idx_map = {s.get("id"): idx + 1 for idx, s in enumerate(storeys)}
        src_span_x = max(0.5, float(bim_transform["srcMaxX"]) - float(bim_transform["srcMinX"]))
        src_span_y = max(0.5, float(bim_transform["srcMaxY"]) - float(bim_transform["srcMinY"]))
        src_mid_x = (float(bim_transform["srcMinX"]) + float(bim_transform["srcMaxX"])) * 0.5
        src_mid_y = (float(bim_transform["srcMinY"]) + float(bim_transform["srcMaxY"])) * 0.5
        sx_r = float(bim_transform["dstWidth"]) / src_span_x
        sz_r = float(bim_transform["dstDepth"]) / src_span_y
        pl_y = float(bim_transform["plinthY"])
        for iw in int_walls:
            fl_n = st_idx_map.get(iw.get("storey_id"), 1)
            if not (1 <= fl_n <= floors):
                continue
            x1m, y1m = float(iw["start_mm"][0]) / 1000.0, float(iw["start_mm"][1]) / 1000.0
            x2m, y2m = float(iw["end_mm"][0]) / 1000.0, float(iw["end_mm"][1]) / 1000.0
            wx1 = float(bim_transform["dstCenterX"]) + (x1m - src_mid_x) * sx_r
            wz1 = float(bim_transform["dstCenterZ"]) + (src_mid_y - y1m) * sz_r
            wx2 = float(bim_transform["dstCenterX"]) + (x2m - src_mid_x) * sx_r
            wz2 = float(bim_transform["dstCenterZ"]) + (src_mid_y - y2m) * sz_r
            seg_l = math.hypot(wx2 - wx1, wz2 - wz1)
            if seg_l < 0.25:
                continue
            fh_cur = storey_heights_m[fl_n - 1] if (storey_heights_m and fl_n - 1 < len(storey_heights_m)) else floor_h
            y_base = pl_y + sum(storey_heights_m[: fl_n - 1]) if storey_heights_m else (pl_y + (fl_n - 1) * floor_h)
            th_m = max(0.08, float(iw.get("thickness_mm") or 110) / 1000.0)
            if abs(wz2 - wz1) >= abs(wx2 - wx1):
                elems.append(_box("wall", "wall", (wx1 + wx2) * 0.5, y_base + 0.16, (wz1 + wz2) * 0.5, th_m, max(1.8, fh_cur - 0.34), seg_l, floor=fl_n, tag="interior_partition"))
            else:
                elems.append(_box("wall", "wall", (wx1 + wx2) * 0.5, y_base + 0.16, (wz1 + wz2) * 0.5, seg_l, max(1.8, fh_cur - 0.34), th_m, floor=fl_n, tag="interior_partition"))

    # Project canonical spec["fixtures"] 1-to-1 into blueprint_3d so 2D, 3D Iso, Main 3D & IFC4 share the exact same objects
    _project_spec_fixtures_to_blueprint_3d(elems, spec, bim_transform, storeys, storey_heights_m, floor_h, floors)

    _seal_vertical_gaps(elems, floors)
    sanitize_coplanar_seams(elems)
    bounds = _compute_bounds(elems)
    span_x = bounds["max"][0] - bounds["min"][0]
    span_y = bounds["max"][1] - bounds["min"][1]
    span_z = bounds["max"][2] - bounds["min"][2]
    cam_dist = max(13.5, max(span_x, span_z) * 1.12 + span_y * 0.55)
    style_id = str(build_plan.get("style_id") or ai_syn.get("style_id") or "hien_dai")
    style_label_vi = str(build_plan.get("style_label_vi") or ai_syn.get("style_label_vi") or spec.get("architectural_plan", {}).get("style_label_vi") or "Hiện đại")
    sig_src = json.dumps(
        {
            "v": 5,
            "arch": arch_id,
            "style": style_id,
            "floors": floors,
            "w": round(width, 2),
            "d": round(depth, 2),
            "fh": round(floor_h, 2),
            "wt": round(wall_t_m, 3),
            "rs": round(roof_slope_pct, 1),
            "sk": round(skylight_m2, 2),
            "ex": sorted(extras_set),
            "rk": roof_kind,
            "rail": railing_style,
            "col": bp_fc.get("portico_columns", "none"),
            "corn": bool(bp_fc.get("has_cornices", False)),
            "arch_t": bool(bp_fc.get("has_arches", False)),
            "wall": wall_hex,
            "roof": roof_hex,
            "wood": wood_hex,
            "stone": stone_hex,
            "frame": frame_hex,
            "n": len(elems),
        },
        sort_keys=True,
    )
    bp_hash = hashlib.sha1(sig_src.encode("utf-8")).hexdigest()[:12]

    return {
        "version": 3,
        "hollowOpenBim": True,
        "storeyHeightsRemapped": True,
        "archetypeId": arch_id,
        "styleId": style_id,
        "styleLabelVi": style_label_vi,
        "architecturalPlan": {
            "styleId": style_id,
            "styleLabelVi": style_label_vi,
            "porticoColumns": bp_fc.get("portico_columns", "none"),
            "hasCornices": bool(bp_fc.get("has_cornices", False)),
            "hasArches": bool(bp_fc.get("has_arches", False)),
            "railingStyle": railing_style,
            "buildStepsVi": build_plan.get("build_steps_vi") or [],
        },
        "templateId": template_id or None,
        "houseTypeId": house_type_id,
        "imageUrl": image_url or None,
        "roofKind": roof_kind,
        "roofSig": f"{roof_kind}:{roof_hex}:{bp_hash}",
        "floors": floors,
        "width": round(width, 3),
        "depth": round(depth, 3),
        "floorHeight": round(floor_h, 3),
        "palette": palette,
        "bounds": bounds,
        "footprintPts": _collect_footprint_pts(elems, width, depth),
        "camera": {
            "target": [0.0, round(span_y * 0.42, 3), 0.2],
            "position": [round(cam_dist * 0.32, 3), round(span_y * 0.52 + 2.5, 3), round(cam_dist * 0.96, 3)],
        },
        "bimTransform": bim_transform,
        "primaryCore": {k: round(float(v), 4) for k, v in core_box.items()},
        "wingStructure": wing_structure,
        "wingMep": wing_mep,
        "floorplanZones": fp_zones,
        "structuralColumns2d": cols_2d,
        "elements": elems,
        "intrinsicParts": sorted({str(e.get("partId")) for e in elems if e.get("intrinsic")}),
        "syncParams": {
            "widthM": round(width, 3),
            "depthM": round(depth, 3),
            "floors": floors,
            "storeyHeightsM": [round(float(s.get("height_mm") or 3400) / 1000.0, 3) for s in storeys],
            "roofKind": roof_kind,
            "roofSlopePct": round(float(spec.get("roof_slope_pct") or 0.0), 2),
            "balconyDepthM": round(float(ext_cfg.get("balcony_depth_m") or ext.get("balconyDepth") or 0.9), 2),
            "openingCount": len(spec.get("openings") or []),
            "stairCount": len(spec.get("stairs") or []),
        },
    }


def sync_facade_plan_to_bim_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Synchronize `build_plan` facade bays, portico columns, balconies, railings & roof metadata back into OpenBIM `spec`."""
    from .spec_schema import deterministic_ifc_guid

    if not isinstance(spec, dict):
        return spec
    arch_plan = spec.get("architectural_plan") if isinstance(spec.get("architectural_plan"), dict) else {}
    tctx = spec.get("template_3d_context") if isinstance(spec.get("template_3d_context"), dict) else {}
    ai_syn_spec = spec.get("ai_synthesis") if isinstance(spec.get("ai_synthesis"), dict) else {}
    bplan = (
        arch_plan.get("build_plan")
        if isinstance(arch_plan.get("build_plan"), dict) and arch_plan.get("build_plan")
        else (
            tctx.get("build_plan")
            if isinstance(tctx.get("build_plan"), dict) and tctx.get("build_plan")
            else (ai_syn_spec.get("build_plan") if isinstance(ai_syn_spec.get("build_plan"), dict) else None)
        )
    )
    if not isinstance(bplan, dict) or not bplan:
        return spec

    pid = str(spec.get("project_id") or "AA-PROJ")
    site = spec.get("site") or {}
    front_sb = float(site.get("front_setback_mm") or 1200)
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    storey_by_idx = {idx + 1: s for idx, s in enumerate(non_roof)}
    fc = bplan.get("facade_components") if isinstance(bplan.get("facade_components"), dict) else {}
    broof = bplan.get("roof") if isinstance(bplan.get("roof"), dict) else {}
    floors_spec = bplan.get("floors_spec") if isinstance(bplan.get("floors_spec"), list) else []

    # 1. Sync roof metadata & overhang
    if broof.get("roof_kind"):
        rk = str(broof["roof_kind"]).lower()
        rt_map = {"japanese": "Mái Nhật", "hip": "Mái Nhật", "thai": "Mái Thái", "flat": "Mái bằng", "gable": "Mái ngói dốc", "mansard": "Mái Mansard", "pergola": "Mái Pergola"}
        if rt_map.get(rk):
            spec["roof_type"] = rt_map[rk]
            spec.setdefault("exterior_config", {})["roof_type"] = rt_map[rk]
    if broof.get("slope_deg") is not None:
        sd = _clamp(_safe_float(broof["slope_deg"], 15.0), 0.5, 48.0)
        spec["roof_slope_pct"] = round(math.tan(math.radians(sd)) * 100.0, 2)
        spec.setdefault("exterior_config", {})["roof_slope_deg"] = sd
    if broof.get("overhang_m") is not None:
        spec.setdefault("exterior_config", {})["roof_overhang_m"] = round(_clamp(_safe_float(broof["overhang_m"], 0.55), 0.15, 1.4), 2)

    # 2. Sync railing styles & balcony depths cleanly
    rail_style = str(fc.get("railing_style") or "").lower()
    mapped_rail = {"balustrade": "balustrade", "iron": "iron_baluster", "glass": "tempered_glass"}.get(rail_style, "tempered_glass") if rail_style else ""
    if mapped_rail:
        for rl in spec.get("railings") or []:
            if "STAIR" not in str(rl.get("id") or "").upper():
                rl["style"] = mapped_rail

    max_cant_m = 0.0
    if floors_spec:
        fl_map = {int(fs.get("floor") or idx + 1): fs for idx, fs in enumerate(floors_spec) if isinstance(fs, dict)}
        for idx, st in storey_by_idx.items():
            fs = fl_map.get(idx)
            if not fs or not fs.get("has_balcony"):
                continue
            cant_m = _clamp(_safe_float(fs.get("cantilever_m"), 0.0), 0.0, 2.8)
            if cant_m >= 0.45:
                max_cant_m = max(max_cant_m, cant_m)
                target_d_mm = round(_clamp(max(cant_m, 0.85) * 1000.0, 800.0, 2800.0), 1)
                for sp in spec.get("spaces") or []:
                    if sp.get("storey_id") == st["id"] and "balcony" in str(sp.get("kind") or "").lower() and isinstance(sp.get("rect_mm"), list) and len(sp["rect_mm"]) >= 4:
                        old_y0 = float(sp["rect_mm"][1])
                        old_d = float(sp["rect_mm"][3])
                        y_back = old_y0 + old_d
                        sp["rect_mm"][1] = round(max(0.0, y_back - target_d_mm), 1)
                        sp["rect_mm"][3] = target_d_mm
            if idx >= 2 and (bplan.get("has_explicit_floors_spec") or bplan.get("use_custom_facade")):
                existing_bal_rails = [
                    r for r in (spec.get("railings") or [])
                    if r.get("storey_id") == st["id"] and "STAIR" not in str(r.get("id") or "").upper()
                ]
                if not existing_bal_rails:
                    rid = f"RAIL-{st['id']}-BALCONY"
                    site_w_mm = float((site.get("width_mm") or 5000))
                    cands_r = [
                        w for w in (spec.get("walls") or [])
                        if w.get("storey_id") == st["id"] and w.get("is_exterior") and abs(float(w["start_mm"][1]) - float(w["end_mm"][1])) < 140.0
                    ]
                    fw_r = min(cands_r, key=lambda w: float(w["start_mm"][1])) if cands_r else None
                    rx_lo = min(float(fw_r["start_mm"][0]), float(fw_r["end_mm"][0])) + 150.0 if fw_r else 200.0
                    rx_hi = max(float(fw_r["start_mm"][0]), float(fw_r["end_mm"][0])) - 150.0 if fw_r else max(2600.0, site_w_mm - 200.0)
                    ry_front = max(100.0, (float(fw_r["start_mm"][1]) if fw_r else front_sb) - max(850.0, cant_m * 1000.0))
                    bal_len_mm = max(1800.0, rx_hi - rx_lo)
                    spec.setdefault("railings", []).append({
                        "id": rid,
                        "ifc_guid": deterministic_ifc_guid(pid, f"RAIL:{rid}"),
                        "storey_id": st["id"],
                        "style": mapped_rail or "tempered_glass",
                        "start_mm": [round(rx_lo, 1), round(ry_front, 1)],
                        "end_mm": [round(rx_lo + bal_len_mm, 1), round(ry_front, 1)],
                        "height_mm": 1050,
                        "length_mm": round(bal_len_mm, 1),
                        "status": "ASSUMED",
                    })
    if max_cant_m >= 0.45:
        spec.setdefault("exterior_config", {})["balcony_depth_m"] = round(max_cant_m, 2)
    elif fc.get("balcony_depth_m") is not None:
        spec.setdefault("exterior_config", {})["balcony_depth_m"] = round(_clamp(_safe_float(fc.get("balcony_depth_m"), 1.0), 0.45, 2.8), 2)

    # 3. Sync front exterior wall openings (`spec["openings"]`) from explicit `floors_spec` bays
    if floors_spec and bool(bplan.get("has_explicit_floors_spec") or bplan.get("use_custom_facade")):
        fl_map = {int(fs.get("floor") or idx + 1): fs for idx, fs in enumerate(floors_spec) if isinstance(fs, dict)}
        front_walls: dict[str, dict[str, Any]] = {}
        for idx, st in storey_by_idx.items():
            sid = st["id"]
            cands = [
                w for w in (spec.get("walls") or [])
                if w.get("storey_id") == sid
                and w.get("is_exterior")
                and abs(float(w["start_mm"][1]) - float(w["end_mm"][1])) < 140.0
                and abs(float(w["end_mm"][0]) - float(w["start_mm"][0])) >= 2200.0
            ]
            if cands:
                fw = min(cands, key=lambda w: float(w["start_mm"][1]))
                if float(fw["start_mm"][1]) <= front_sb + 1400.0:
                    front_walls[sid] = fw

        front_wall_ids = {w["id"] for w in front_walls.values()}
        kept_openings = [o for o in (spec.get("openings") or []) if o.get("host_wall_id") not in front_wall_ids]
        synced_front_openings: list[dict[str, Any]] = []
        for idx, st in storey_by_idx.items():
            sid = st["id"]
            fw = front_walls.get(sid)
            fs = fl_map.get(idx)
            if not fw or not fs:
                continue
            wx0 = min(float(fw["start_mm"][0]), float(fw["end_mm"][0]))
            wx1 = max(float(fw["start_mm"][0]), float(fw["end_mm"][0]))
            w_len = wx1 - wx0
            st_h = int(st.get("height_mm") or 3400)
            bays = fs.get("bays") if isinstance(fs.get("bays"), list) else []
            has_balcony_sp = bool(fs.get("has_balcony")) or any(
                sp.get("storey_id") == sid and str(sp.get("kind") or "").lower() == "balcony"
                for sp in (spec.get("spaces") or [])
            )
            placed_balcony_door = False
            last_end = 150
            for bi, bay in enumerate(bays[:4]):
                if not isinstance(bay, dict):
                    continue
                b_kind = str(bay.get("kind") or "window").lower()
                if b_kind in ("louver_screen", "solid_wall"):
                    continue
                bx0 = _clamp(_safe_float(bay.get("x0"), bi / max(1, len(bays))), 0.0, 0.92)
                bx1 = _clamp(_safe_float(bay.get("x1"), (bi + 1) / max(1, len(bays))), bx0 + 0.12, 1.0)
                span_mm = int(round((bx1 - bx0) * w_len))
                open_w = max(750, min(int(span_mm * 0.76), int(w_len - 300)))
                center_mm = int(round(((bx0 + bx1) * 0.5) * w_len))
                off_mm = max(last_end, min(center_mm - open_w // 2, int(w_len - open_w - 150)))
                if off_mm + open_w > int(w_len - 150):
                    open_w = max(650, int(w_len - 150 - off_mm))
                if open_w < 650 or off_mm >= int(w_len - 200):
                    continue
                last_end = off_mm + open_w + 150
                is_bal_door = has_balcony_sp and not placed_balcony_door and idx >= 2
                is_door = b_kind == "door" or is_bal_door or (idx == 1 and bi == len(bays) // 2 and len(bays) == 1)
                if is_bal_door:
                    placed_balcony_door = True
                oid = f"{'D' if is_door else 'W'}-{sid}-FACADE-{bi + 1}"
                sku_id = "DOOR-SHOP-4PANEL-4200x3000" if is_door else "WIN-REAR-2PANEL-1800x1400"
                sill_val = 0 if is_door else 850
                synced_front_openings.append({
                    "id": oid,
                    "ifc_guid": deterministic_ifc_guid(pid, f"OPEN:{oid}"),
                    "storey_id": sid,
                    "kind": "door" if is_door else "window",
                    "sku": sku_id,
                    "host_wall_id": fw["id"],
                    "offset_mm": off_mm,
                    "width_mm": open_w,
                    "height_mm": min(2850, st_h - 450) if is_door else min(1950, max(1200, st_h - 1350)),
                    "sill_mm": sill_val,
                    "sill_height_mm": sill_val,
                    "arch_top": (b_kind == "arch_window" or bool(bay.get("has_arch"))),
                    "status": "ASSUMED",
                })
        # Preserve original F1 front door fallback if bays somehow produced zero openings on a wall
        if synced_front_openings:
            spec["openings"] = synced_front_openings + kept_openings

        # Sync louver bays from floors_spec into spec["facade_elements"] so 2D elevations & IFC agree with 3D
        fe_clean = [fe for fe in (spec.get("facade_elements") or []) if not str(fe.get("id") or "").startswith("BP3D-LOUVER-")]
        for idx, st in storey_by_idx.items():
            sid = st["id"]
            fw = front_walls.get(sid)
            fs = fl_map.get(idx)
            if not fw or not fs:
                continue
            wx0 = min(float(fw["start_mm"][0]), float(fw["end_mm"][0]))
            w_len = abs(float(fw["end_mm"][0]) - float(fw["start_mm"][0]))
            fy = float(fw["start_mm"][1])
            ez0 = float(st.get("elevation_mm") or 0) + 150.0
            ez1 = float(st.get("elevation_mm") or 0) + float(st.get("height_mm") or 3400) - 220.0
            for bi, bay in enumerate(fs.get("bays") or []):
                if str(bay.get("kind") or "").lower() != "louver_screen":
                    continue
                bx0 = _clamp(_safe_float(bay.get("x0"), 0.0), 0.0, 0.92)
                bx1 = _clamp(_safe_float(bay.get("x1"), 1.0), bx0 + 0.1, 1.0)
                fe_id = f"BP3D-LOUVER-{sid}-{bi + 1}"
                lv_area_m2 = round(max(0.5, ((bx1 - bx0) * w_len / 1000.0) * ((ez1 - ez0) / 1000.0)), 2)
                fe_clean.append({
                    "id": fe_id,
                    "ifc_guid": deterministic_ifc_guid(pid, f"FE:{fe_id}"),
                    "storey_id": sid,
                    "kind": "louver_screen",
                    "work_code": "F4_TIMBER_LOUVER_M2",
                    "name": f"Hệ lam gỗ che nắng mặt tiền [{sid}]",
                    "qty": lv_area_m2,
                    "unit": "m2",
                    "bbox_min_mm": [round(wx0 + bx0 * w_len, 1), round(max(0.0, fy - 240.0), 1), round(ez0, 1)],
                    "bbox_max_mm": [round(wx0 + bx1 * w_len, 1), round(max(80.0, fy - 40.0), 1), round(ez1, 1)],
                    "blades": max(6, int(round((bx1 - bx0) * w_len / 180.0))),
                    "status": "ASSUMED",
                })
        spec["facade_elements"] = fe_clean

    # 4. Sync F1 portico entrance columns (`spec["columns"]`)
    portico_col = str(fc.get("portico_columns") or ("double_square" if fc.get("has_portico") else "none")).lower()
    cols_clean = [c for c in (spec.get("columns") or []) if not str(c.get("id") or "").startswith("COL-PORTICO-")]
    if portico_col != "none" and 1 in storey_by_idx:
        st1 = storey_by_idx[1]
        cands_f1 = [
            w for w in (spec.get("walls") or [])
            if w.get("storey_id") == st1["id"] and w.get("is_exterior") and abs(float(w["start_mm"][1]) - float(w["end_mm"][1])) < 140.0
        ]
        fw1 = min(cands_f1, key=lambda w: float(w["start_mm"][1])) if cands_f1 else None
        if fw1:
            fx0 = min(float(fw1["start_mm"][0]), float(fw1["end_mm"][0]))
            fw_w = abs(float(fw1["end_mm"][0]) - float(fw1["start_mm"][0]))
            fy = float(fw1["start_mm"][1])
            col_y = max(250.0, fy - 420.0)
            col_sz = [320, 320] if "classical" in portico_col or "double" in portico_col else [260, 260]
            for tag_s, frac in (("L", 0.28), ("R", 0.72)):
                cid = f"COL-PORTICO-{tag_s}"
                cols_clean.append({
                    "id": cid,
                    "ifc_guid": deterministic_ifc_guid(pid, f"COL:{cid}"),
                    "storey_id": st1["id"],
                    "center_mm": [round(fx0 + fw_w * frac, 1), round(col_y, 1)],
                    "size_mm": col_sz,
                    "status": "ASSUMED",
                })
    spec["columns"] = cols_clean
    return spec


def sync_2d_openings_to_facade_plan(spec: dict[str, Any]) -> dict[str, Any]:
    """Reverse-sync edited 2D front-wall openings back into `build_plan['floors_spec']`."""
    if not isinstance(spec, dict):
        return spec
    arch_plan = spec.get("architectural_plan")
    tctx = spec.get("template_3d_context")
    bplan = None
    if isinstance(arch_plan, dict) and isinstance(arch_plan.get("build_plan"), dict):
        bplan = arch_plan["build_plan"]
    elif isinstance(tctx, dict) and isinstance(tctx.get("build_plan"), dict):
        bplan = tctx["build_plan"]
    elif isinstance(spec.get("ai_synthesis"), dict) and isinstance(spec["ai_synthesis"].get("build_plan"), dict):
        bplan = spec["ai_synthesis"]["build_plan"]
    if not isinstance(bplan, dict) or not isinstance(bplan.get("floors_spec"), list):
        return spec

    site = spec.get("site") or {}
    front_sb = float(site.get("front_setback_mm") or 1200.0)
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    fl_idx_by_sid = {s["id"]: idx + 1 for idx, s in enumerate(non_roof)}
    fs_by_fl = {int(fs.get("floor") or idx + 1): fs for idx, fs in enumerate(bplan["floors_spec"]) if isinstance(fs, dict)}

    for sid, fl_idx in fl_idx_by_sid.items():
        fs = fs_by_fl.get(fl_idx)
        if not fs:
            continue
        cands = [
            w for w in (spec.get("walls") or [])
            if w.get("storey_id") == sid
            and w.get("is_exterior")
            and abs(float(w["start_mm"][1]) - float(w["end_mm"][1])) < 140.0
            and abs(float(w["end_mm"][0]) - float(w["start_mm"][0])) >= 2200.0
        ]
        if not cands:
            continue
        fw = min(cands, key=lambda w: float(w["start_mm"][1]))
        if float(fw["start_mm"][1]) > front_sb + 1400.0:
            continue
        w_len = max(1000.0, abs(float(fw["end_mm"][0]) - float(fw["start_mm"][0])))
        fw_ops = sorted(
            [o for o in (spec.get("openings") or []) if o.get("host_wall_id") == fw["id"]],
            key=lambda o: float(o.get("offset_mm") or 0.0),
        )
        if not fw_ops:
            continue
        existing_bays = [b for b in (fs.get("bays") or []) if isinstance(b, dict)]
        preserved_non_open = [
            b for b in existing_bays
            if str(b.get("kind") or "").lower() in ("louver_screen", "solid_wall")
        ]
        updated_bays: list[dict[str, Any]] = []
        for op in fw_ops[:4]:
            off = max(0.0, float(op.get("offset_mm") or 0.0))
            ow = max(600.0, float(op.get("width_mm") or 900.0))
            bx0 = round(_clamp(off / w_len, 0.0, 0.90), 2)
            bx1 = round(_clamp((off + ow) / w_len, bx0 + 0.10, 1.0), 2)
            is_door = str(op.get("kind") or "").lower() == "door"
            is_arch = bool(op.get("arch_top"))
            updated_bays.append({
                "x0": bx0,
                "x1": bx1,
                "kind": "door" if is_door else ("arch_window" if is_arch else "window"),
                "material": "glass",
                "has_arch": is_arch,
                "has_canopy": bool(fl_idx == 1 and is_door),
                "has_planter": bool(fl_idx >= 2 and not is_door),
            })
        for pb in preserved_non_open:
            px0 = float(pb.get("x0") or 0.0)
            px1 = float(pb.get("x1") or 1.0)
            overlaps = any(max(px0, ub["x0"]) < min(px1, ub["x1"]) - 0.08 for ub in updated_bays)
            if not overlaps:
                updated_bays.append(dict(pb))
        updated_bays.sort(key=lambda b: float(b.get("x0") or 0.0))
        fs["bays"] = updated_bays[:4]
        bplan["has_explicit_floors_spec"] = True
    return spec


def refresh_spec_blueprint_3d(spec: dict[str, Any]) -> dict[str, Any]:
    """Recompile `spec['blueprint_3d']` in-place after slider, material, or chat edits."""
    if not isinstance(spec, dict):
        return spec
    if not spec.get("blueprint_3d") and not spec.get("template_3d_context"):
        return spec

    ctx = copy.deepcopy(spec.get("template_3d_context") or {})
    ext_cfg = spec.get("exterior_config")
    if isinstance(ext_cfg, dict):
        ext = spec.setdefault("exterior", {})
        cfg_rt = ext_cfg.get("roof_type")
        if cfg_rt and cfg_rt != ctx.get("last_cfg_roof_type"):
            ext["roofType"] = cfg_rt
            rt_low = str(cfg_rt).lower()
            if "nhật" in rt_low or "japanese" in rt_low:
                ext["roofKind"] = "japanese"
            elif "thái" in rt_low or "thai" in rt_low:
                ext["roofKind"] = "thai"
            elif any(k in rt_low for k in ("ngói", "gable", "dốc", "chữ a")):
                ext["roofKind"] = "gable"
            elif "pergola" in rt_low:
                ext["roofKind"] = "pergola"
            elif "bằng" in rt_low or "flat" in rt_low:
                ext["roofKind"] = "flat"
        if ext.get("roofType"):
            ext_cfg["roof_type"] = ext["roofType"]
        ctx["last_cfg_roof_type"] = ext_cfg.get("roof_type")
        if ext_cfg.get("railing_type"):
            ext["railingType"] = ext_cfg["railing_type"]
        if ext_cfg.get("balcony_depth_m") is not None:
            ext["balconyDepth"] = float(ext_cfg["balcony_depth_m"])
        pm = ext_cfg.get("part_materials")
        if isinstance(pm, dict):
            st_pm = spec.setdefault("studio", {}).setdefault("partMaterials", {})
            for src_k, dst_ks in (
                ("walls", ("wall", "walls")),
                ("facade", ("facade", "louvers")),
                ("roof", ("roof",)),
                ("balcony", ("slab", "cornice")),
                ("mainDoor", ("mainDoor",)),
                ("windows", ("frame",)),
                ("gateFence", ("frame",)),
            ):
                hx = (pm.get(src_k) or {}).get("colorHex")
                if hx:
                    for dk in dst_ks:
                        st_pm[dk] = hx
    if not ctx.get("template_id") and (spec.get("exterior") or {}).get("previewTemplateId"):
        ctx["template_id"] = spec["exterior"]["previewTemplateId"]
    if not ctx.get("house_type_id") and spec.get("house_type_id"):
        ctx["house_type_id"] = spec["house_type_id"]
    if not ctx.get("image_url") and (spec.get("exterior") or {}).get("previewImageUrl"):
        ctx["image_url"] = spec["exterior"]["previewImageUrl"]
    spec["template_3d_context"] = ctx
    sync_facade_plan_to_bim_spec(spec)
    spec["blueprint_3d"] = compile_template_3d_blueprint(spec, ctx)
    if isinstance(spec.get("facade_grammar"), dict) and (
        spec["facade_grammar"].get("primitives") or spec["facade_grammar"].get("roof")
    ):
        from . import facade_grammar

        compiled_fg = facade_grammar.compile_facade_grammar_to_spec(spec, spec["facade_grammar"])
        for k_fg in ("blueprint_3d", "palette", "lighting_and_atmosphere", "facade_grammar", "exterior_config"):
            if k_fg in compiled_fg:
                spec[k_fg] = compiled_fg[k_fg]

    # Inject Agent-First parametric kit assemblies (`vn_smart_roof` + `parametric_louvers` + `vn_gate_fence` + `vn_kitchen_cabinet`)
    bp_doc = spec.get("blueprint_3d")
    if isinstance(bp_doc, dict) and isinstance(bp_doc.get("elements"), list):
        elems = [
            e for e in bp_doc["elements"]
            if not str(e.get("tag") or "").startswith(("parametric_louver", "smart_roof_", "vn_gate_fence_", "vn_kitchen_"))
        ]
        smart_roof = spec.get("vn_smart_roof")
        if isinstance(smart_roof, dict) and smart_roof.get("blueprint_elements"):
            elems = [
                e for e in elems
                if not (e.get("partId") == "roof" and e.get("kind") in ("hip_roof", "gable_roof"))
                and str(e.get("tag") or "") not in ("roof_slab", "roof_hip", "roof_gable")
            ]
            elems.extend(copy.deepcopy(smart_roof["blueprint_elements"]))
            rm = smart_roof.get("metrics") or {}
            if rm.get("ext_roof_kind"):
                bp_doc["roofKind"] = rm["ext_roof_kind"]
        for lv in spec.get("parametric_louvers") or []:
            if isinstance(lv, dict) and lv.get("blueprint_elements"):
                elems.extend(copy.deepcopy(lv["blueprint_elements"]))
        gate_fence = spec.get("vn_gate_fence")
        if isinstance(gate_fence, dict) and gate_fence.get("blueprint_elements"):
            elems.extend(copy.deepcopy(gate_fence["blueprint_elements"]))
        kitchen_cab = spec.get("vn_kitchen_cabinet")
        if isinstance(kitchen_cab, dict) and kitchen_cab.get("blueprint_elements"):
            elems.extend(copy.deepcopy(kitchen_cab["blueprint_elements"]))
        bp_doc["elements"] = elems

    from . import scene_3d_auditor

    audit_rep = scene_3d_auditor.audit_3d_scene(spec, auto_sanitize=True)
    if isinstance(spec.get("blueprint_3d"), dict):
        spec["blueprint_3d"]["audit3d"] = {
            "ok": audit_rep["ok"],
            "errorCount": audit_rep["errorCount"],
            "warningCount": audit_rep["warningCount"],
            "sanitizedCount": audit_rep["sanitizedCount"],
        }
    sync_blueprint_qto_elements(spec, spec["blueprint_3d"])
    return spec


def sync_blueprint_qto_elements(
    spec: dict[str, Any],
    bp: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Project `blueprint_3d` exterior/roof/landscape/skylight geometry into QTO `landscape_elements`."""
    from .spec_schema import deterministic_ifc_guid

    if not isinstance(spec, dict):
        return []
    bp_doc = bp or spec.get("blueprint_3d") or {}
    elems = bp_doc.get("elements") or []
    existing = [
        it for it in (spec.get("landscape_elements") or [])
        if isinstance(it, dict) and not str(it.get("id") or "").startswith("BP3D-")
    ]
    if not elems:
        spec["landscape_elements"] = existing
        return existing

    facade_ids = {str(fe.get("id") or "") for fe in (spec.get("facade_elements") or []) if isinstance(fe, dict)}
    has_aa_louver = any(fid.startswith("AA_LOUVER_") for fid in facade_ids) or bool(spec.get("parametric_louvers"))
    has_aa_pergola = any(fid.startswith("AA_ROOF_PERGOLA_") for fid in facade_ids)
    has_smart_roof = bool(spec.get("vn_smart_roof"))

    roof_kind = str(bp_doc.get("roofKind") or (spec.get("exterior") or {}).get("roofKind") or "flat").lower()
    roof_slope_pct = _safe_float(spec.get("roof_slope_pct"), 0.0)
    slope_mult = 1.0 + max(0.0, roof_slope_pct) * 0.004

    pitched_roof_area = 0.0
    flat_roof_area = 0.0
    pool_area = 0.0
    pergola_area = 0.0
    louver_area = 0.0
    skylight_area = 0.0
    tree_clusters: set[tuple[int, int]] = set()

    for el in elems:
        pid = str(el.get("partId") or "")
        kind = str(el.get("kind") or "box")
        tag = str(el.get("tag") or "")
        sz = el.get("size") or [0.0, 0.0, 0.0]
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        sx, sy, sz_z = float(sz[0]), float(sz[1]), float(sz[2])

        if pid == "roof":
            if kind == "hip_roof":
                half_span = max(0.4, min(sx, sz_z) * 0.5)
                sec_a = math.hypot(half_span, sy) / half_span
                pitched_roof_area += sx * sz_z * sec_a
            elif kind == "gable_roof":
                span = sz_z if str(el.get("ridgeAxis") or "x") == "x" else sx
                half_span = max(0.4, span * 0.5)
                sec_a = math.hypot(half_span, sy) / half_span
                pitched_roof_area += sx * sz_z * sec_a
            elif tag == "roof_slab":
                flat_roof_area += sx * sz_z
        elif pid == "water" or tag in ("pool", "infinity_pool", "extra_pool"):
            pool_area += max(0.0, sx * sz_z)
        elif pid == "pergola":
            if tag == "pergola_slat":
                pergola_area += sx * sz_z * 1.45
            else:
                pergola_area += max(sx * sz_z, sx * sy * 0.25)
        elif pid == "louvers":
            louver_area += max(sx * sy, sz_z * sy, sx * sz_z)
        elif pid == "glass" and (tag == "roof_skylight" or int(el.get("floor") or 0) == 99):
            skylight_area += max(0.0, sx * sz_z)
        elif pid == "greenery" and str(el.get("matKind") or "") == "wood":
            tree_clusters.add((int(round(float(pos[0]) * 1.2)), int(round(float(pos[2]) * 1.2))))

    def _mk(el_id: str, work_code: str, name: str, qty: float, unit: str, storey_id: str = "SITE") -> dict[str, Any]:
        return {
            "id": el_id,
            "ifc_guid": deterministic_ifc_guid("BP3D", el_id),
            "storey_id": storey_id,
            "work_code": work_code,
            "name": name,
            "qty": round(float(qty), 2),
            "unit": unit,
            "status": "VERIFIED",
        }

    bp_items: list[dict[str, Any]] = []
    if not has_smart_roof:
        if pitched_roof_area > 1.0:
            bp_items.append(_mk("BP3D-ROOF-COVER", "PITCHED_ROOF_TILE_M2", "Lợp ngói & hệ vì kèo mái 3D", pitched_roof_area, "m2", "ROOF"))
        elif flat_roof_area > 1.0:
            bp_items.append(_mk("BP3D-ROOF-COVER", "WATERPROOF_WC_ROOF_M2", "Chống thấm & hoàn thiện sân thượng mái 3D", flat_roof_area * slope_mult, "m2", "ROOF"))

    if pool_area > 0.5:
        bp_items.append(_mk("BP3D-POOL", "LANDSCAPE_KOI_POND_M2", "Hồ bơi / tiểu cảnh mặt nước 3D", pool_area, "m2", "SITE"))

    if pergola_area > 0.5 and not has_aa_pergola:
        bp_items.append(_mk("BP3D-PERGOLA", "F4_PERGOLA_CANOPY_M2", "Giàn lam Pergola 3D", pergola_area, "m2", "ROOF"))

    if louver_area > 0.5 and not has_aa_louver:
        bp_items.append(_mk("BP3D-LOUVERS", "F4_TIMBER_LOUVER_M2", "Hệ lam che nắng mặt tiền 3D", louver_area, "m2", "F2"))

    spec_sk_m2 = _safe_float(spec.get("skylight_area_m2"), 0.0)
    eff_sk = max(skylight_area, spec_sk_m2) if (skylight_area > 0.1 or spec_sk_m2 > 0.1) else 0.0
    if eff_sk > 0.2:
        bp_items.append(_mk("BP3D-SKYLIGHT", "SKYLIGHT_TEMPERED_GLASS_M2", "Giếng trời kính cường lực mái", eff_sk, "m2", "ROOF"))

    ext_cfg_trees = (spec.get("exterior_config") or {}).get("trees")
    tree_count = len(ext_cfg_trees) if ((spec.get("exterior_config") or {}).get("_trees_user_modified") and isinstance(ext_cfg_trees, list)) else len(tree_clusters)
    if tree_count > 0:
        bp_items.append(_mk("BP3D-TREES", "LANDSCAPE_MATURE_TREE_PC", "Cây xanh cảnh quan sân vườn 3D", float(tree_count), "cây", "SITE"))

    spec["landscape_elements"] = existing + bp_items
    return spec["landscape_elements"]
