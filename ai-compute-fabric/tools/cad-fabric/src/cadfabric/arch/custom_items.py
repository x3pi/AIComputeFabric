"""Connects the 3D-model library (approved assets, Poly Haven / BlenderKit search) to the furnishing editor.

A model from the library becomes a catalog item `USR-<asset>` in the OFFICE catalog (`<office_standards>/catalog.json`, the same overlay
`lib_store.load_catalog` already merges), with its real size from the provider as `bbox_mm`. From then on it is an ordinary item: the editor
adds it to the basket, the checks (inside the room, not on a stair, clashes, gates) run as for any other item, and the render uses the model
(`sku:<SKU>` choice in the project). No price is invented: the item has none, so the price difference says "no price yet".
"""
import json
import os
import re
import tempfile
import threading

PREFIX = "USR-"
_LOCK = threading.Lock()
_ASSET = re.compile(r"^[a-z0-9_]{3,80}$")


def sku_for(asset_id: str) -> str:
    return PREFIX + str(asset_id).upper().replace("_", "-")


def _catalog_path(create: bool):
    from .lib_store import office_dir
    d = office_dir(create=create)
    return os.path.join(d, "catalog.json") if d else None


def registered() -> dict:
    """{asset_id: sku} of the library models already in the catalog."""
    from .lib_store import load_catalog
    return {v["asset_id"]: k for k, v in (load_catalog().get("items") or {}).items() if isinstance(v, dict) and v.get("asset_id")}


def _pretty(asset_id: str) -> str:
    s = re.sub(r"^mod_(bk_)?", "", asset_id)
    s = re.sub(r"_[0-9a-f]{8}$", "", s)
    return re.sub(r"_+", " ", s).strip().capitalize()


def find(query: str, cfg: dict, online: bool = False, limit: int = 30) -> list:
    """Models for the editor's search: approved library first, then (online=True) the licensed providers. Each row says whether it
    can be used (it needs a real size) and which SKU it already is."""
    from .archviz import asset_search
    res = asset_search.search(str(query or "")[:200], kind="model_3d", online=online, cfg=cfg, limit=limit)
    reg = registered()
    out = []
    for r in res.get("results") or []:
        dims = r.get("dimensions_mm")
        ok = isinstance(dims, list) and len(dims) == 3 and all(float(x) > 0 for x in dims)
        out.append({"asset_id": r.get("asset_id") or "", "provider": r.get("provider"), "provider_id": r.get("provider_id"), "source": r.get("source"),
                    "name": (r.get("name") if r.get("source") != "local" else _pretty(r.get("asset_id") or "")) or "",
                    "category": r.get("category") or "", "dimensions_mm": dims if ok else None, "usable": ok,
                    "why_not": "" if ok else "nguồn không cho kích thước thật", "sku": reg.get(r.get("asset_id") or "", ""),
                    "in_library": r.get("source") == "local", "thumb": r.get("thumb") or "", "thumbnail_url": r.get("thumbnail_url") or "",
                    "tags": (r.get("tags") or [])[:8], "by": r.get("by") or ""})
    return out[:limit]


def register(asset_id: str, by: str, cfg: dict, project_dir: str = "", name: str = "", suffix: str = " (mẫu 3D từ kho)") -> dict:
    """Make an approved library model a catalog item. Idempotent. -> {sku, name, bbox_mm, existed}."""
    from .archviz import registry
    if not _ASSET.match(str(asset_id or "")):
        raise ValueError("mã mẫu không hợp lệ")
    if not str(by or "").strip():
        raise ValueError("cần tên người chọn mẫu")
    rec = registry.load_approved_registry(cfg, allow_redistribution_only=False).get(asset_id)
    if not rec:
        raise ValueError(f"mẫu {asset_id} chưa có trong kho đã duyệt")
    dims = (rec.get("meta") or {}).get("dimensions_mm")
    if not (isinstance(dims, list) and len(dims) == 3 and all(float(x) > 0 for x in dims)):
        raise ValueError("mẫu không có kích thước thật: không thêm được (sẽ bị scale méo)")
    sku = sku_for(asset_id)
    with _LOCK:
        path = _catalog_path(create=True)
        if not path:
            raise ValueError("chưa có thư mục chuẩn văn phòng để lưu mẫu")
        doc = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        items = doc.setdefault("items", {})
        existed = sku in items
        if not existed:
            base_name = str(name).strip()[:120] or _pretty(asset_id)
            suf = str(suffix or "")
            disp_name = base_name if (not suf or base_name.endswith(suf)) else (base_name + suf)
            items[sku] = {"id": sku, "category": "furniture_loose", "ifc_class": "IfcFurniture",
                          "name": disp_name,
                          "bbox_mm": [int(round(float(x))) for x in dims], "unit": "cái", "status": "USER_ASSET", "scope_default": "owner_loose_furniture",
                          "asset_id": asset_id, "asset_by": str(by).strip()[:80], "asset_license": rec.get("license_id") or "",
                          "asset_category": rec.get("category") or ""}
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
    if project_dir and os.path.isdir(os.path.join(project_dir, "revisions")):
        from .archviz import asset_search
        try:
            asset_search.set_choice(project_dir, "sku:" + sku, str(by).strip(), asset_id=asset_id, cfg=cfg)
        except (ValueError, OSError):
            pass                                                     # the item is usable even if the render choice could not be saved
    it = items[sku]
    return {"sku": sku, "name": it["name"], "bbox_mm": it["bbox_mm"], "existed": existed}


def use_online(provider: str, provider_id: str, category: str, by: str, cfg: dict, project_dir: str = "") -> dict:
    """Download a licensed model (same checks as the studio's import), then register it."""
    from .archviz import asset_search
    res = asset_search.import_online(provider, provider_id, "model_3d", category or "furniture", by, cfg=cfg)
    return register(res["asset_id"], by, cfg, project_dir)
