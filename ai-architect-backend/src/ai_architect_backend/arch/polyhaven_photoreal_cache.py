"""Reusable CC0 Poly Haven Photoreal Cache (`polyhaven_photoreal_cache.py`).

Downloads and caches CC0 2K HDRI skies, 1K 3D foliage/prop assets (`.blend` + `.gltf`
with full `include` texture manifests), and 1K 5-channel PBR material packs locally
into `<workspace>/ai-architect/.data/polyhaven_cache` (or `AI_ARCHITECT_POLYHAVEN_CACHE`)
so all Blender Gauntlet renders run 100% locally with zero repeated network fetches.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import urllib.request
from typing import Any

USER_AGENT = "ai-architect-backend/1.0"

HDRI_CATALOG: dict[str, tuple[str, str]] = {
    "blue_hour": ("evening_road_01_puresky", "2k"),
    "sunset": ("belfast_sunset_puresky", "2k"),
    "daylight": ("kloofendal_28d_misty_puresky", "2k"),
}

MODEL_CATALOG: dict[str, tuple[str, str, str]] = {
    "tree_hero": ("island_tree_02", "blend", "1k"),
    "fir_tree": ("fir_tree_01", "blend", "1k"),
    "shrub_a": ("shrub_01", "blend", "1k"),
    "shrub_b": ("shrub_02", "blend", "1k"),
    "shrub_c": ("shrub_03", "blend", "1k"),
    "fern": ("fern_02", "blend", "1k"),
    "grass": ("grass_medium_01", "blend", "1k"),
    "potted_a": ("potted_plant_01", "gltf", "1k"),
    "potted_b": ("potted_plant_02", "gltf", "1k"),
    "potted_c": ("potted_plant_04", "gltf", "1k"),
    "indoor_anthurium": ("anthurium_botany_01", "blend", "1k"),
    "indoor_calathea": ("calathea_orbifolia_01", "blend", "1k"),
    "boulder": ("boulder_01", "gltf", "1k"),
    "sofa": ("sofa_03", "blend", "1k"),
    "armchair": ("ArmChair_01", "blend", "1k"),
    "wooden_chair": ("WoodenChair_01", "blend", "1k"),
    "bar_stool": ("bar_chair_round_01", "blend", "1k"),
    "dining_table": ("WoodenTable_01", "blend", "1k"),
    "coffee_table": ("coffee_table_round_01", "blend", "1k"),
    "coffee_table_rect": ("CoffeeTable_01", "blend", "1k"),
    "oak_cabinet": ("modern_wooden_cabinet", "blend", "1k"),
    "vase_a": ("ceramic_vase_01", "blend", "1k"),
    "vase_b": ("ceramic_vase_02", "blend", "1k"),
    "wood_plate": ("carved_wooden_plate", "blend", "1k"),
    "book_set": ("decorative_book_set_01", "blend", "1k"),
}

PBR_CATALOG: dict[str, tuple[str, str]] = {
    "white_stucco": ("painted_plaster_wall", "1k"),
    "clay_plaster": ("clay_plaster", "1k"),
    "dark_slate": ("patterned_slate_tiles", "1k"),
    "warm_teak": ("wood_planks", "1k"),
    "oak_veneer": ("oak_veneer_01", "1k"),
    "oak_floor": ("laminate_floor_02", "1k"),
    "linen_fabric": ("rough_linen", "1k"),
    "terrazzo_tile": ("terrazzo_tiles", "1k"),
    "marble_counter": ("marble_01", "1k"),
    "paver_concrete": ("concrete_tiles_02", "1k"),
    "gravel_yard": ("clean_pebbles", "1k"),
    "lawn_grass": ("grass_ground", "1k"),
}

_PBR_CHANNEL_MAP = (
    ("Diffuse", "albedo.jpg"),
    ("AO", "ao.jpg"),
    ("Rough", "roughness.jpg"),
    ("nor_gl", "normal.jpg"),
    ("Displacement", "height.jpg"),
)


def default_cache_dir() -> str:
    env_dir = os.environ.get("AI_ARCHITECT_POLYHAVEN_CACHE", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    # Locate repo root: .../ai-architect-backend/src/ai_architect_backend/arch/ -> workspace root
    here = os.path.abspath(os.path.dirname(__file__))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    cand = os.path.join(repo_root, "ai-architect", ".data", "polyhaven_cache")
    if os.path.isdir(os.path.join(repo_root, "ai-architect")):
        return cand
    return os.path.join(os.path.expanduser("~"), ".cache", "ai-architect-polyhaven")


def _http_get_json(url: str, timeout: float = 20.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file(url: str, dest_path: str, expected_size: int | None = None, timeout: float = 90.0) -> str:
    if os.path.isfile(dest_path) and os.path.getsize(dest_path) > 0:
        if expected_size is None or os.path.getsize(dest_path) == expected_size:
            return dest_path
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    tmp_path = dest_path + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp_path, "wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
    os.replace(tmp_path, dest_path)
    return dest_path


def _ensure_hdri(root: str, key: str, asset_id: str, res: str, download: bool) -> tuple[str, str | None]:
    hdir = os.path.join(root, "hdris", asset_id)
    done_p = os.path.join(hdir, f"{res}.done.json")
    hdr_p = os.path.join(hdir, f"{asset_id}_{res}.hdr")
    if os.path.isfile(done_p) and os.path.isfile(hdr_p):
        return key, os.path.abspath(hdr_p)
    if not download:
        return key, (os.path.abspath(hdr_p) if os.path.isfile(hdr_p) else None)
    try:
        meta = _http_get_json(f"https://api.polyhaven.com/files/{asset_id}")
        info = ((meta.get("hdri") or {}).get(res) or {}).get("hdr") or {}
        url = info.get("url")
        if not url:
            return key, None
        _download_file(url, hdr_p, info.get("size"))
        with open(done_p, "w", encoding="utf-8") as f:
            json.dump({"asset_id": asset_id, "res": res, "file": os.path.basename(hdr_p)}, f)
        return key, os.path.abspath(hdr_p)
    except Exception:
        return key, (os.path.abspath(hdr_p) if os.path.isfile(hdr_p) else None)


def _ensure_model(root: str, key: str, asset_id: str, fmt: str, res: str, download: bool) -> tuple[str, dict[str, Any] | None]:
    mdir = os.path.join(root, "models", asset_id)
    done_p = os.path.join(mdir, f"{fmt}_{res}.done.json")
    ext = "gltf" if fmt == "gltf" else "blend"
    main_p = os.path.join(mdir, f"{asset_id}_{res}.{ext}")
    if os.path.isfile(done_p) and os.path.isfile(main_p):
        return key, {"key": key, "asset_id": asset_id, "format": fmt, "path": os.path.abspath(main_p)}
    if not download:
        if os.path.isfile(main_p):
            return key, {"key": key, "asset_id": asset_id, "format": fmt, "path": os.path.abspath(main_p)}
        return key, None
    try:
        meta = _http_get_json(f"https://api.polyhaven.com/files/{asset_id}")
        info = ((meta.get(fmt) or {}).get(res) or {}).get(ext) or {}
        url = info.get("url")
        if not url:
            return key, None
        _download_file(url, main_p, info.get("size"), timeout=180.0)
        includes = info.get("include") or {}
        for rel_path, inc_info in includes.items():
            inc_url = (inc_info or {}).get("url")
            if not inc_url:
                continue
            safe_rel = os.path.normpath(rel_path).lstrip(os.sep)
            target = os.path.join(mdir, safe_rel)
            _download_file(inc_url, target, (inc_info or {}).get("size"), timeout=120.0)
        with open(done_p, "w", encoding="utf-8") as f:
            json.dump({"asset_id": asset_id, "format": fmt, "res": res, "includes": len(includes)}, f)
        return key, {"key": key, "asset_id": asset_id, "format": fmt, "path": os.path.abspath(main_p)}
    except Exception:
        if os.path.isfile(main_p):
            return key, {"key": key, "asset_id": asset_id, "format": fmt, "path": os.path.abspath(main_p)}
        return key, None


def _ensure_pbr(root: str, key: str, asset_id: str, res: str, download: bool) -> tuple[str, str | None]:
    pdir = os.path.join(root, "pbr", key)
    done_p = os.path.join(pdir, f"{asset_id}_{res}.done.json")
    expected = [os.path.join(pdir, fname) for _, fname in _PBR_CHANNEL_MAP]
    if os.path.isfile(done_p) and all(os.path.isfile(p) for p in expected):
        return key, os.path.abspath(pdir)
    if not download:
        if all(os.path.isfile(p) for p in expected):
            return key, os.path.abspath(pdir)
        return key, None
    try:
        meta = _http_get_json(f"https://api.polyhaven.com/files/{asset_id}")
        for chan, out_name in _PBR_CHANNEL_MAP:
            cinfo = ((meta.get(chan) or {}).get(res) or {}).get("jpg")
            if not cinfo:
                cinfo = ((meta.get(chan) or {}).get(res) or {}).get("png")
            if not cinfo or not cinfo.get("url"):
                return key, None
            _download_file(cinfo["url"], os.path.join(pdir, out_name), cinfo.get("size"), timeout=60.0)
        with open(done_p, "w", encoding="utf-8") as f:
            json.dump({"asset_id": asset_id, "res": res}, f)
        return key, os.path.abspath(pdir)
    except Exception:
        if all(os.path.isfile(p) for p in expected):
            return key, os.path.abspath(pdir)
        return key, None


def ensure_photoreal_pack(cache_dir: str | None = None, *, download: bool = True) -> dict[str, Any]:
    """Return local cached paths for CC0 HDRIs, 3D foliage/prop models, and 5-channel PBR packs.

    When `download=False`, inspects local disk only (instantaneous, offline-safe for unit tests).
    """
    root = os.path.abspath(cache_dir) if cache_dir else default_cache_dir()
    hdris: dict[str, str] = {}
    models: dict[str, dict[str, Any]] = {}
    pbr_textures: dict[str, str] = {}

    if not download and not os.path.isdir(root):
        return {"cache_dir": root, "hdris": hdris, "models": models, "pbr_textures": pbr_textures}

    if download:
        os.makedirs(root, exist_ok=True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            f_hdr = [pool.submit(_ensure_hdri, root, k, aid, r, True) for k, (aid, r) in HDRI_CATALOG.items()]
            f_mod = [pool.submit(_ensure_model, root, k, aid, fmt, r, True) for k, (aid, fmt, r) in MODEL_CATALOG.items()]
            f_pbr = [pool.submit(_ensure_pbr, root, k, aid, r, True) for k, (aid, r) in PBR_CATALOG.items()]
            for fut in f_hdr:
                k, p = fut.result()
                if p:
                    hdris[k] = p
            for fut in f_mod:
                k, info = fut.result()
                if info:
                    models[k] = info
            for fut in f_pbr:
                k, p = fut.result()
                if p:
                    pbr_textures[k] = p
    else:
        for k, (aid, r) in HDRI_CATALOG.items():
            _, p = _ensure_hdri(root, k, aid, r, False)
            if p:
                hdris[k] = p
        for k, (aid, fmt, r) in MODEL_CATALOG.items():
            _, info = _ensure_model(root, k, aid, fmt, r, False)
            if info:
                models[k] = info
        for k, (aid, r) in PBR_CATALOG.items():
            _, p = _ensure_pbr(root, k, aid, r, False)
            if p:
                pbr_textures[k] = p

    return {
        "cache_dir": root,
        "hdris": hdris,
        "models": models,
        "pbr_textures": pbr_textures,
    }
