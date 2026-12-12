"""The user's own collection of downloaded assets (3D models, PBR materials, HDRI): list it, see what it takes on disk,
take an asset out of use and bring it back. Searching and downloading are `asset_search.search` / `import_online`; this
module only manages what is already downloaded.

"Taking out" never deletes files: it sets review_status REMOVED, and every loader (`registry.load_approved_registry`)
only reads APPROVED, so the asset stops being offered to designs at once and can be restored with one call.
Every change is logged to asset_events.jsonl with who did it.
"""
import datetime
import json
import os
import re

from . import asset_search, registry

KINDS = ("model_3d", "pbr_texture", "hdri_sky")
ALLOWED_STATUS = ("APPROVED", "REMOVED")
_ID = re.compile(r"^[a-z0-9_]{3,80}$")


def _dir_bytes(path: str, cap: int = 5000) -> int:
    total, n = 0, 0
    for root, _d, files in os.walk(path or ""):
        for f in files:
            n += 1
            if n > cap:                                   # a runaway folder must not stall the page
                return total
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _row(r) -> dict:
    meta = json.loads(r["meta_json"] or "{}")
    thumb = meta.get("thumbnail_url") or asset_search._known_thumb({"provider": r["provider"], "provider_id": r["provider_id"], "local_dir": r["local_dir"]})
    out = {"asset_id": r["asset_id"], "provider": r["provider"], "provider_id": r["provider_id"], "kind": r["kind"], "category": r["category"],
           "tags": json.loads(r["tags_json"] or "[]"), "license_id": r["license_id"], "commercial_render": bool(r["commercial_render"]),
           "redistribute_model": bool(r["redistribute_model"]), "status": r["review_status"], "retrieved_at": r["retrieved_at"],
           "dimensions_mm": meta.get("dimensions_mm"), "name": meta.get("source_name") or r["asset_id"],
           "imported_by": meta.get("imported_by") or "", "thumbnail_url": thumb, "bytes": _dir_bytes(r["local_dir"]),
           "present": os.path.isfile(r["entry_file"])}
    return out


def list_library(cfg: dict = None, kind: str = "", q: str = "", status: str = "all", limit: int = 200) -> dict:
    """-> {assets, counts, bytes, cache_dir}. status: APPROVED | REMOVED | all."""
    cdir = registry.archviz_cache_dir(cfg)
    if not os.path.isfile(registry._db_path(cdir)):
        return {"assets": [], "counts": {}, "bytes": 0, "cache_dir": cdir}
    conn = registry.init_registry_db(cdir)
    try:
        rows = [_row(r) for r in conn.execute("SELECT * FROM assets ORDER BY retrieved_at DESC, asset_id").fetchall()]
    finally:
        conn.close()
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + (1 if r["status"] == "APPROVED" else 0)
    terms = [t for t in re.split(r"\s+", asset_search._strip_accents(q or "").lower()) if t]
    out = []
    for r in rows:
        if kind and r["kind"] != kind:
            continue
        if status in ALLOWED_STATUS and r["status"] != status:
            continue
        hay = asset_search._strip_accents(" ".join([r["asset_id"], r["name"], r["category"], r["provider"]] + r["tags"])).lower()
        if terms and not all(t in hay for t in terms):
            continue
        out.append(r)
    return {"assets": out[:max(1, min(int(limit), 500))], "total": len(out), "counts": counts, "bytes": sum(r["bytes"] for r in rows if r["status"] == "APPROVED"),
            "removed": sum(1 for r in rows if r["status"] == "REMOVED"), "cache_dir": cdir}


def set_status(asset_id: str, status: str, by: str, cfg: dict = None) -> dict:
    if status not in ALLOWED_STATUS:
        raise ValueError("trạng thái chỉ được APPROVED (dùng) hoặc REMOVED (gỡ khỏi bộ sưu tập)")
    if not _ID.match(str(asset_id or "")):
        raise ValueError("mã mẫu không hợp lệ")
    if not str(by or "").strip():
        raise ValueError("cần tên người thực hiện")
    cdir = registry.archviz_cache_dir(cfg)
    if not os.path.isfile(registry._db_path(cdir)):
        raise ValueError("chưa có bộ sưu tập")
    conn = registry.init_registry_db(cdir)
    try:
        row = conn.execute("SELECT review_status FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
        if not row:
            raise ValueError("không có mẫu " + asset_id)
        if row["review_status"] not in ALLOWED_STATUS:
            raise ValueError(f"mẫu đang ở trạng thái {row['review_status']} (chờ duyệt giấy phép), không đổi ở đây")
        conn.execute("UPDATE assets SET review_status=? WHERE asset_id=?", (status, asset_id))
        conn.commit()
    finally:
        conn.close()
    asset_search._log_event(cfg, {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(), "event": "status", "asset_id": asset_id,
                                  "from": row["review_status"], "to": status, "by": by.strip()})
    return {"asset_id": asset_id, "status": status, "was": row["review_status"]}


def categories(rules: dict = None) -> list:
    rules = rules or asset_search.load_rules()
    return sorted(k for k in (rules.get("category_terms") or {}) if not k.startswith("_"))
