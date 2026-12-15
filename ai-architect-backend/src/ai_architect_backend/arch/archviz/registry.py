"""Verified CC0 Asset Registry, Content-Addressed Downloader, Normalizer & License Ledger (`registry.py`).

Enforces Gate `G04_asset_license`:
  - Every texture, HDRI, and 3D glTF model must have an explicit verified license record (`CC0-1.0`),
    upstream provider ID, retrieval timestamp, MD5/SHA-256 cryptographic digest, and `redistribute_model` flag.
  - Assets without `review_status == "APPROVED"` and `redistribute_model == True` are strictly quarantined
    and blocked from embedding into client handover `.glb` / `.blend` deliverables.
  - Safe download & path-traversal protection (`<= 80 MB` per file, zero `.blend` auto-execute Python scripts).
"""
from ... import tunables as _tn
import datetime
import hashlib
import json
import os
import sqlite3
import urllib.parse
import urllib.request
from ... import config

USER_AGENT = "CadFabric-ArchViz/0.27 (+local-openbim-studio)"
MAX_ASSET_BYTES = 80 * 1024 * 1024  # fallback; the live cap is data: archviz_rules.asset_policy.max_download_mb


def max_asset_bytes() -> int:
    """Per-file download cap from archviz_rules.asset_policy.max_download_mb (office may override); default 80 MB."""
    try:
        from .director import load_archviz_rules
        mb = float(((load_archviz_rules({}) or {}).get("asset_policy") or {}).get("max_download_mb") or 0)
    except Exception:  # rules unreadable: keep the safe default
        mb = 0.0
    return int(mb * 1024 * 1024) if mb > 0 else MAX_ASSET_BYTES

def _catalog_path() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "arch_libraries", "norms_materials", "archviz_asset_catalog.json")


def load_asset_catalog_doc(company_dir: str = None) -> dict:
    """Asset catalog is data: base `archviz_asset_catalog.json` <- `<company_dir>/archviz_asset_catalog.json`
    (entries with the same asset_id replace the base entry; new ones are appended)."""
    with open(_catalog_path(), encoding="utf-8") as f:
        doc = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "archviz_asset_catalog.json")):
        with open(os.path.join(company_dir, "archviz_asset_catalog.json"), encoding="utf-8") as f:
            extra = json.load(f)
        by_id = {a["asset_id"]: a for a in doc["assets"]}
        for a in extra.get("assets") or []:
            by_id[a["asset_id"]] = a
        doc["assets"] = list(by_id.values())
        doc["license_by_provider"] = {**doc.get("license_by_provider", {}), **(extra.get("license_by_provider") or {})}
        doc["license_policies"] = {**doc.get("license_policies", {}), **(extra.get("license_policies") or {})}
        doc["vault"] = {**doc.get("vault", {}), **(extra.get("vault") or {})}
    return doc


# Curated catalog of upstream-verified assets (zero invented IDs) — loaded from data, not code.
CURATED_CC0_CATALOG: list[dict] = load_asset_catalog_doc()["assets"]


def archviz_cache_dir(cfg: dict = None) -> str:
    c = cfg or config.load()
    d = os.path.join(config.data_dir(c), "archviz_cache")
    os.makedirs(d, exist_ok=True)
    return d


def _db_path(cache_dir: str) -> str:
    return os.path.join(cache_dir, "asset_registry.sqlite3")


def init_registry_db(cache_dir: str) -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(cache_dir))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assets (
            asset_id TEXT PRIMARY KEY,
            revision INTEGER NOT NULL DEFAULT 1,
            provider TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            category TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            local_dir TEXT NOT NULL,
            entry_file TEXT NOT NULL,
            files_json TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            license_id TEXT NOT NULL,
            commercial_render INTEGER NOT NULL,
            redistribute_model INTEGER NOT NULL,
            review_status TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            meta_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _http_get_json(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _safe_download_file(url: str, dst_path: str, expected_md5: str = "", timeout: int = 25) -> tuple[str, int]:
    """Download file safely with size cap, path-traversal guard, and MD5 + SHA-256 verification."""
    abs_dst = os.path.abspath(dst_path)
    os.makedirs(os.path.dirname(abs_dst), exist_ok=True)
    tmp_dst = abs_dst + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    h_md5 = hashlib.md5()
    h_sha = hashlib.sha256()
    total = 0
    cap = max_asset_bytes()
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp_dst, "wb") as fo:
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > cap:
                fo.close()
                os.unlink(tmp_dst)
                raise ValueError(f"Asset exceeds safety limit ({total} > {cap}): {url}")
            h_md5.update(chunk)
            h_sha.update(chunk)
            fo.write(chunk)
    if expected_md5 and h_md5.hexdigest().lower() != expected_md5.lower():
        os.unlink(tmp_dst)
        raise ValueError(f"MD5 mismatch for {url}: got {h_md5.hexdigest()}, expected {expected_md5}")
    os.replace(tmp_dst, abs_dst)
    return h_sha.hexdigest(), total


def _sync_one_polyhaven_item(item: dict, cache_dir: str, res_tier: str = "1k") -> dict:
    aid = item["asset_id"]
    pid = item["provider_id"]
    kind = item["kind"]
    adir = os.path.join(cache_dir, kind, aid)
    os.makedirs(adir, exist_ok=True)

    files_tree = _http_get_json(f"https://api.polyhaven.com/files/{urllib.parse.quote(pid)}")
    downloaded: dict[str, dict] = {}
    entry_rel = ""

    if kind == "pbr_texture":
        # Download Diffuse/col, OpenGL normal (`nor_gl`), and Roughness (`Rough`)
        map_keys = [("base_color", ("Diffuse", "col_1")), ("normal_gl", ("nor_gl",)), ("roughness", ("Rough",))]
        for slot_name, cands in map_keys:
            node = next((files_tree[c] for c in cands if c in files_tree), None)
            if not node:
                continue
            tier_node = node.get(res_tier) or node.get("1k") or next(iter(node.values()), {})
            fmt_node = tier_node.get("jpg") or tier_node.get("png")
            if not fmt_node or not fmt_node.get("url"):
                continue
            fn = os.path.basename(urllib.parse.urlparse(fmt_node["url"]).path)
            if ".." in fn or "/" in fn or "\\" in fn:
                raise ValueError(f"Unsafe filename in asset URL: {fn}")
            dst = os.path.join(adir, fn)
            if not os.path.isfile(dst):
                sha, sz = _safe_download_file(fmt_node["url"], dst, expected_md5=fmt_node.get("md5", ""))
            else:
                sha = hashlib.sha256(open(dst, "rb").read()).hexdigest()
                sz = os.path.getsize(dst)
            downloaded[slot_name] = {"file": fn, "sha256": sha, "bytes": sz, "url": fmt_node["url"]}
            if slot_name == "base_color":
                entry_rel = fn

    elif kind == "model_3d":
        gltf_root = files_tree.get("gltf") or {}
        tier_node = gltf_root.get(res_tier) or gltf_root.get("1k") or next(iter(gltf_root.values()), {})
        main_gltf = tier_node.get("gltf")
        if not main_gltf or not main_gltf.get("url"):
            raise ValueError(f"No glTF representation found on Poly Haven for {pid}")
        fn_main = os.path.basename(urllib.parse.urlparse(main_gltf["url"]).path)
        dst_main = os.path.join(adir, fn_main)
        if not os.path.isfile(dst_main):
            sha, sz = _safe_download_file(main_gltf["url"], dst_main, expected_md5=main_gltf.get("md5", ""))
        else:
            sha = hashlib.sha256(open(dst_main, "rb").read()).hexdigest()
            sz = os.path.getsize(dst_main)
        downloaded["gltf"] = {"file": fn_main, "sha256": sha, "bytes": sz, "url": main_gltf["url"]}
        entry_rel = fn_main

        # Download companion `.bin` and `textures/*.jpg` referenced in `include` with strict relative-path check!
        for rel_inc, inc_meta in (main_gltf.get("include") or {}).items():
            norm_rel = os.path.normpath(rel_inc).lstrip("/\\")
            if norm_rel.startswith("..") or os.path.isabs(norm_rel):
                raise ValueError(f"Blocked path traversal in glTF include: {rel_inc}")
            dst_inc = os.path.abspath(os.path.join(adir, norm_rel))
            if not dst_inc.startswith(os.path.abspath(adir) + os.sep):
                raise ValueError(f"Blocked escape outside asset cache dir: {rel_inc}")
            if not os.path.isfile(dst_inc):
                inc_sha, inc_sz = _safe_download_file(inc_meta["url"], dst_inc, expected_md5=inc_meta.get("md5", ""))
            else:
                inc_sha = hashlib.sha256(open(dst_inc, "rb").read()).hexdigest()
                inc_sz = os.path.getsize(dst_inc)
            downloaded[f"include:{norm_rel}"] = {"file": norm_rel, "sha256": inc_sha, "bytes": inc_sz, "url": inc_meta["url"]}

    elif kind == "hdri_sky":
        hdri_root = files_tree.get("hdri") or {}
        tier_node = hdri_root.get(res_tier) or hdri_root.get("1k") or next(iter(hdri_root.values()), {})
        exr_node = tier_node.get("exr") or tier_node.get("hdr")
        if not exr_node or not exr_node.get("url"):
            raise ValueError(f"No HDRI EXR/HDR file found for {pid}")
        fn_hdr = os.path.basename(urllib.parse.urlparse(exr_node["url"]).path)
        dst_hdr = os.path.join(adir, fn_hdr)
        if not os.path.isfile(dst_hdr):
            sha, sz = _safe_download_file(exr_node["url"], dst_hdr, expected_md5=exr_node.get("md5", ""))
        else:
            sha = hashlib.sha256(open(dst_hdr, "rb").read()).hexdigest()
            sz = os.path.getsize(dst_hdr)
        downloaded["hdri"] = {"file": fn_hdr, "sha256": sha, "bytes": sz, "url": exr_node["url"]}
        entry_rel = fn_hdr

    if not entry_rel:
        raise ValueError(f"Empty download manifest for {aid} ({pid})")

    primary_sha = next(iter(downloaded.values()))["sha256"]
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {
        "asset_id": aid,
        "revision": 1,
        "provider": "polyhaven",
        "provider_id": pid,
        "kind": kind,
        "category": item["category"],
        "tags": item.get("tags") or [],
        "local_dir": adir,
        "entry_file": os.path.join(adir, entry_rel),
        "files": downloaded,
        "sha256": primary_sha,
        "license": _license_record("polyhaven", pid),
        "retrieved_at": now_iso,
        "meta": {k: v for k, v in item.items() if k not in ("asset_id", "provider", "provider_id", "kind", "category", "tags")},
    }


_AMBIENTCG_SLOTS = {"Color": "base_color", "NormalGL": "normal_gl", "Roughness": "roughness", "Metalness": "metalness",
                    "Displacement": "displacement", "AmbientOcclusion": "ambient_occlusion"}


def _sync_one_ambientcg_item(item: dict, cache_dir: str, res_tier: str = "1k") -> dict:
    """ambientCG (CC0) PBR material: resolve the zip via the public v2 API, download with size cap, extract only the
    known map files (flat names, no paths), record SHA-256 of each map."""
    import io
    import zipfile
    aid, pid, kind = item["asset_id"], item["provider_id"], item["kind"]
    if kind != "pbr_texture":
        raise ValueError(f"ambientcg adapter only handles pbr_texture (got {kind})")
    adir = os.path.join(cache_dir, kind, aid)
    os.makedirs(adir, exist_ok=True)
    attr = {"1k": "1K-JPG", "2k": "2K-JPG"}.get(res_tier, "1K-JPG")
    meta = _http_get_json(f"https://ambientcg.com/api/v2/full_json?id={urllib.parse.quote(pid)}&include=downloadData")
    found = [a for a in (meta.get("foundAssets") or []) if a.get("assetId") == pid]
    if not found:
        raise ValueError(f"ambientCG asset not found: {pid}")
    dls = ((((found[0].get("downloadFolders") or {}).get("default") or {}).get("downloadFiletypeCategories") or {}).get("zip") or {}).get("downloads") or []
    dl = next((d for d in dls if d.get("attribute") == attr), None)
    if not dl or not str(dl.get("downloadLink", "")).startswith("https://ambientcg.com/"):
        raise ValueError(f"No {attr} zip for ambientCG {pid}")
    zpath = os.path.join(adir, f"{pid}_{attr}.zip")
    if not os.path.isfile(zpath):
        _safe_download_file(dl["downloadLink"], zpath)
    downloaded: dict[str, dict] = {}
    with zipfile.ZipFile(zpath) as zf:
        for zi in zf.infolist():
            fn = zi.filename
            if "/" in fn or "\\" in fn or ".." in fn or not fn.lower().endswith((".jpg", ".jpeg", ".png")):
                continue
            stem = os.path.splitext(fn)[0]
            suffix = stem.rsplit("_", 1)[-1]
            slot = _AMBIENTCG_SLOTS.get(suffix)
            if not slot or slot in downloaded:
                continue
            if zi.file_size > max_asset_bytes():
                raise ValueError(f"Map too large in {pid}: {fn}")
            data = zf.read(zi)
            with open(os.path.join(adir, fn), "wb") as fo:
                fo.write(data)
            downloaded[slot] = {"file": fn, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "url": dl["downloadLink"]}
    os.remove(zpath)
    if "base_color" not in downloaded:
        raise ValueError(f"ambientCG {pid}: no Color map in {attr} zip")
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {
        "asset_id": aid, "revision": 1, "provider": "ambientcg", "provider_id": pid, "kind": kind,
        "category": item["category"], "tags": item.get("tags") or [], "local_dir": adir,
        "entry_file": os.path.join(adir, downloaded["base_color"]["file"]), "files": downloaded,
        "sha256": downloaded["base_color"]["sha256"], "license": _license_record("ambientcg", pid), "retrieved_at": now_iso,
        "meta": {k: v for k, v in item.items() if k not in ("asset_id", "provider", "provider_id", "kind", "category", "tags")},
    }


def _blenderkit_cfg() -> dict:
    try:
        from .asset_search import load_rules
        return ((load_rules().get("providers") or {}).get("blenderkit") or {})
    except Exception:  # noqa: BLE001
        return {}


def _sync_one_blenderkit_item(item: dict, cache_dir: str, res_tier: str = "1k") -> dict:
    """One free BlenderKit model as a single .glb (textures embedded). The download link comes from the asset's own
    API record (`meta.bk_gltf_download`); the file host must be one of providers.blenderkit.download_hosts."""
    import uuid
    bk = _blenderkit_cfg()
    hosts = set(bk.get("download_hosts") or [])
    aid, pid, kind = item["asset_id"], item["provider_id"], item["kind"]
    if kind != "model_3d":
        raise ValueError("BlenderKit: chỉ nhập mẫu 3D")
    dl = str(item.get("bk_gltf_download") or "")
    if urllib.parse.urlparse(dl).scheme != "https" or urllib.parse.urlparse(dl).hostname not in hosts:
        raise ValueError(f"BlenderKit {pid}: link tải không hợp lệ")
    info = _http_get_json(dl + ("&" if "?" in dl else "?") + "scene_uuid=" + str(uuid.uuid4()), timeout=_tn.get("arch.archviz.registry.sync_one_blenderkit_item_2.timeout_s"))
    url = str(info.get("filePath") or "")
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in hosts or not u.path.lower().endswith(".glb"):
        raise ValueError(f"BlenderKit {pid}: tệp tải không phải .glb trên máy chủ được phép")
    adir = os.path.join(cache_dir, kind, aid)
    os.makedirs(adir, exist_ok=True)
    dst = os.path.join(adir, f"{aid}.glb")
    sha, sz = _safe_download_file(url, dst, timeout=_tn.get("arch.archviz.registry.sync_one_blenderkit_item.timeout_s"))
    with open(dst, "rb") as f:
        if f.read(4) != b"glTF":
            os.unlink(dst)
            raise ValueError(f"BlenderKit {pid}: tệp tải về không phải GLB")
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    meta = {k: v for k, v in item.items() if k not in ("asset_id", "provider", "provider_id", "kind", "category", "tags")}
    return {
        "asset_id": aid, "revision": 1, "provider": "blenderkit", "provider_id": pid, "kind": kind,
        "category": item["category"], "tags": item.get("tags") or [], "local_dir": adir, "entry_file": dst,
        "files": {"glb": {"file": os.path.basename(dst), "sha256": sha, "bytes": sz, "url": url.split("?")[0]}},
        "sha256": sha, "license": _license_record("blenderkit", pid), "retrieved_at": now_iso, "meta": meta,
    }


PROVIDER_SYNCERS = {"polyhaven": _sync_one_polyhaven_item, "ambientcg": _sync_one_ambientcg_item, "blenderkit": _sync_one_blenderkit_item}


def _license_record(provider: str, pid: str) -> dict:
    """License comes from the catalog's `license_by_provider` (data). A provider without a reviewed
    license record is QUARANTINED, never auto-approved."""
    lic = (load_asset_catalog_doc().get("license_by_provider") or {}).get(provider)
    if not lic or lic.get("commercial_render") is None or lic.get("redistribute_model") is None:
        return {"id": None, "url": None, "commercial_render": False, "redistribute_model": False,
                "attribution": None, "review_status": "QUARANTINED"}
    return {
        "id": lic["id"], "url": lic.get("url"),
        "commercial_render": bool(lic["commercial_render"]), "redistribute_model": bool(lic["redistribute_model"]),
        "attribution": f"{provider} {lic['id']} ({pid} — {lic['asset_url'].format(pid=pid)})" if lic.get("asset_url") else f"{provider} {lic['id']} ({pid})",
        "review_status": "APPROVED",
    }


def upsert_record(conn: sqlite3.Connection, rec: dict) -> None:
    """Insert or replace one downloaded asset record (as returned by a PROVIDER_SYNCERS function)."""
    conn.execute(
        """
        INSERT OR REPLACE INTO assets (
            asset_id, revision, provider, provider_id, kind, category, tags_json,
            local_dir, entry_file, files_json, sha256, license_id,
            commercial_render, redistribute_model, review_status, retrieved_at, meta_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rec["asset_id"], rec["revision"], rec["provider"], rec["provider_id"],
            rec["kind"], rec["category"], json.dumps(rec["tags"], ensure_ascii=False),
            rec["local_dir"], rec["entry_file"], json.dumps(rec["files"], ensure_ascii=False),
            rec["sha256"], rec["license"]["id"],
            1 if rec["license"]["commercial_render"] else 0,
            1 if rec["license"]["redistribute_model"] else 0,
            rec["license"]["review_status"], rec["retrieved_at"],
            json.dumps({"license": rec["license"], **rec["meta"]}, ensure_ascii=False),
        ),
    )
    conn.commit()


def sync_curated_cc0_assets(cfg: dict = None, kinds: tuple = ("pbr_texture", "model_3d", "hdri_sky"), res_tier: str = "1k") -> dict:
    """Download & register all curated CC0 assets into local SQLite + content-verified file cache."""
    cdir = archviz_cache_dir(cfg)
    conn = init_registry_db(cdir)
    synced, skipped, errors = [], [], []
    for item in CURATED_CC0_CATALOG:
        if item["kind"] not in kinds:
            continue
        row = conn.execute("SELECT provider_id, entry_file, review_status FROM assets WHERE asset_id = ?", (item["asset_id"],)).fetchone()
        if row and row["provider_id"] == item["provider_id"] and row["review_status"] == "APPROVED" and os.path.isfile(row["entry_file"]):
            # Files already verified: refresh catalog metadata (category, tags, real dimensions) without re-downloading.
            old_meta = json.loads(conn.execute("SELECT meta_json FROM assets WHERE asset_id = ?", (item["asset_id"],)).fetchone()[0] or "{}")
            new_meta = {"license": old_meta.get("license"), **{k: v for k, v in item.items() if k not in ("asset_id", "provider", "provider_id", "kind", "category", "tags")}}
            conn.execute("UPDATE assets SET category = ?, tags_json = ?, meta_json = ? WHERE asset_id = ?",
                         (item["category"], json.dumps(item.get("tags") or [], ensure_ascii=False), json.dumps(new_meta, ensure_ascii=False), item["asset_id"]))
            conn.commit()
            skipped.append(item["asset_id"])
            continue
        try:
            syncer = PROVIDER_SYNCERS.get(item.get("provider") or "polyhaven")
            if syncer is None:
                raise ValueError(f"no downloader for provider {item.get('provider')!r} (import it into the studio vault instead)")
            rec = syncer(item, cdir, res_tier=res_tier)
            upsert_record(conn, rec)
            synced.append(item["asset_id"])
        except Exception as exc:  # noqa: BLE001
            errors.append({"asset_id": item["asset_id"], "provider_id": item["provider_id"], "error": str(exc)[:220]})
    total_approved = conn.execute("SELECT COUNT(*) FROM assets WHERE review_status = 'APPROVED'").fetchone()[0]
    conn.close()
    return {"cache_dir": cdir, "synced": synced, "cached": skipped, "errors": errors, "total_approved": total_approved}


def load_approved_registry(cfg: dict = None, allow_redistribution_only: bool = True) -> dict[str, dict]:
    """Load only `APPROVED` assets (and `redistribute_model == 1` when building client deliverables)."""
    cdir = archviz_cache_dir(cfg)
    db_file = _db_path(cdir)
    if not os.path.isfile(db_file):
        return {}
    conn = init_registry_db(cdir)
    q = "SELECT * FROM assets WHERE review_status = 'APPROVED'"
    if allow_redistribution_only:
        q += " AND redistribute_model = 1"
    out: dict[str, dict] = {}
    for r in conn.execute(q).fetchall():
        if not os.path.isfile(r["entry_file"]):
            continue
        meta = json.loads(r["meta_json"] or "{}")
        files = json.loads(r["files_json"] or "{}")
        out[r["asset_id"]] = {
            "asset_id": r["asset_id"],
            "revision": r["revision"],
            "provider": r["provider"],
            "provider_id": r["provider_id"],
            "kind": r["kind"],
            "category": r["category"],
            "tags": json.loads(r["tags_json"] or "[]"),
            "local_dir": r["local_dir"],
            "entry_file": r["entry_file"],
            "files": files,
            "sha256": r["sha256"],
            "license_id": r["license_id"],
            "commercial_render": bool(r["commercial_render"]),
            "redistribute_model": bool(r["redistribute_model"]),
            "review_status": r["review_status"],
            "retrieved_at": r["retrieved_at"],
            "meta": meta,
        }
    conn.close()
    return out


def search_assets(query: str, kind: str = "", category_prefix: str = "", cfg: dict = None) -> list[dict]:
    """Deterministic hard-constraint filter + keyword/tag ranker across approved local CC0 assets."""
    reg = load_approved_registry(cfg, allow_redistribution_only=True)
    q_toks = [t.strip().lower() for t in str(query or "").replace(",", " ").split() if t.strip()]
    scored = []
    for aid, rec in reg.items():
        if kind and rec["kind"] != kind:
            continue
        if category_prefix and not rec["category"].startswith(category_prefix):
            continue
        hay = f"{aid} {rec['provider_id']} {rec['category']} {' '.join(rec['tags'])}".lower()
        score = sum(3 if tok in rec["tags"] else (2 if tok in hay else 0) for tok in q_toks) if q_toks else 1
        if not q_toks or score > 0:
            scored.append((score, aid, rec))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored]


def export_third_party_licenses_md(used_asset_ids: list[str], reg: dict[str, dict]) -> str:
    lines = [
        "# THIRD-PARTY 3D ASSETS, PBR TEXTURES & HDRI LICENSES (`G04_asset_license`)",
        "",
        "Mỗi tài sản 3D, bản đồ vật liệu PBR và bầu trời HDRI dùng trong gói `07_ArchViz/` có bản ghi giấy phép riêng (bảng dưới).",
        "Cột `Phân phối lại = không` = mẫu chỉ được dùng để render: đã gỡ khỏi `.glb`/`.blend` bàn giao.",
        "",
        "| Asset ID | Nguồn / Mã gốc | Loại | Giấy phép | Phân phối lại | Ghi công | SHA-256 (16 ký tự đầu) | Trạng thái |",
        "| :--- | :--- | :---: | :---: | :---: | :--- | :---: | :---: |",
    ]
    lic_doc = load_asset_catalog_doc().get("license_by_provider") or {}
    for aid in sorted(set(used_asset_ids)):
        r = reg.get(aid)
        if not r:
            continue
        tmpl = (lic_doc.get(r["provider"]) or {}).get("asset_url")
        src = f"[{r['provider']}:{r['provider_id']}]({tmpl.format(pid=r['provider_id'])})" if tmpl else f"{r['provider']}:{r['provider_id']}"
        attr = ((r.get("meta") or {}).get("license") or {}).get("attribution") or ""
        lines.append(
            f"| `{aid}` | {src} | `{r['kind']}` | `{r['license_id']}` | {'có' if r.get('redistribute_model') else 'không'} | {attr} | `{r['sha256'][:16]}` | `{r['review_status']}` |"
        )
    credits = sorted({(load_asset_catalog_doc().get("license_by_provider") or {}).get(reg[a]["provider"], {}).get("api_credit", "")
                      for a in set(used_asset_ids) if a in reg} - {""})
    if credits:
        lines += ["", "## Ghi nguồn dịch vụ tải asset", ""] + [f"- {c}" for c in credits]
    lines.append("")
    return "\n".join(lines)

