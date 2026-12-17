"""Studio asset vault (`local_studio_vault`): import the office's own models / PBR maps into the asset registry.

- Models (.glb/.gltf/.fbx/.obj/.blend) are normalized in headless Blender (`asset_normalizer.py`): real metres,
  uniform scale only, origin by mount type, optional decimation, clean .glb + thumbnail.
- PBR maps (folder or .zip) are matched to slots by file-name suffix rules (data: catalog `vault.pbr_slot_suffixes`).
- License comes from the catalog's `license_policies` (data). Unknown license -> QUARANTINED. Render-only licenses
  (e.g. STUDIO_PROPRIETARY, 3dsky-style) are usable in renders but never embedded in delivered GLB/.blend.
- An asset is APPROVED only when a named person approves it (`approved_by`); otherwise PENDING_REVIEW.
"""
from ... import tunables as _tn
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from . import registry

MODEL_EXTS = (".glb", ".gltf", ".fbx", ".obj", ".blend")
MAP_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".exr")
MOUNT_TYPES = ("floor", "ceiling_hang", "wall_mount", "on_table")


def vault_dir(cfg: dict = None) -> str:
    """<office_dir>/asset_vault when an office standards folder exists, else <cadfabric data dir>/asset_vault."""
    from ..lib_store import office_dir
    od = office_dir()
    if od:
        d = os.path.join(od, "asset_vault")
    else:
        from ... import config
        d = os.path.join(config.data_dir(cfg or config.load()), "asset_vault")
    os.makedirs(d, exist_ok=True)
    return d


def _catalog() -> dict:
    from ..lib_store import office_dir
    return registry.load_asset_catalog_doc(office_dir())


def license_policy(license_id: str) -> dict:
    pol = (_catalog().get("license_policies") or {}).get(license_id or "")
    if not pol:
        return {"known": False, "commercial_render": False, "redistribute_model": False, "requires_attribution": False}
    return {"known": True, **pol}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", s.lower()).strip("_")[:60] or "asset"


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def _match_pbr_slots(names: list) -> dict:
    suf = ((_catalog().get("vault") or {}).get("pbr_slot_suffixes")) or {}
    out = {}
    for n in names:
        stem = os.path.splitext(os.path.basename(n))[0].lower()
        for slot, pats in suf.items():
            if slot not in out and any(stem.endswith(p.lower()) for p in pats):
                out[slot] = n
                break
    return out


def _normalize_model(src: str, out_glb: str, out_thumb: str, phys_size_mm, mount_type: str, max_triangles: int,
                     out_proxy_glb: str = None) -> dict:
    from ..engine import _resolve_blender
    from ...process_env import NOWIN
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asset_normalizer.py")
    with tempfile.TemporaryDirectory(prefix="cf-vault-") as td:
        jp, op = os.path.join(td, "job.json"), os.path.join(td, "out.json")
        job_doc = {"source": os.path.abspath(src), "out_glb": out_glb, "out_thumb": out_thumb, "phys_size_mm": phys_size_mm,
                   "mount_type": mount_type, "max_triangles": max_triangles}
        if out_proxy_glb:
            job_doc["out_proxy_glb"] = out_proxy_glb
            job_doc["proxy_max_triangles"] = 2500
            job_doc["proxy_max_tex_px"] = 512
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(job_doc, f)
        # --disable-autoexec: never run Python embedded in an imported .blend
        from ...proc import oom_first
        r = subprocess.run(oom_first([_resolve_blender(), "-b", "--factory-startup", "--disable-autoexec", "--python", script, "--", jp, op]),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=_tn.get("arch.archviz.vault.normalize_model.timeout_s"), **NOWIN)
        if not os.path.isfile(op):
            raise RuntimeError(f"Blender normalizer failed (rc={r.returncode}): {(r.stdout or '')[-600:]}")
        with open(op, encoding="utf-8") as f:
            res = json.load(f)
    if not res.get("ok"):
        raise RuntimeError(f"normalizer: {res.get('error')}")
    return res


def import_asset(src: str, kind: str, category: str, license_id: str, *, asset_id: str = None, tags: list = None,
                 phys_size_mm: list = None, mount_type: str = "floor", approved_by: str = None, source_note: str = "",
                 max_triangles: int = None, cfg: dict = None) -> dict:
    """Import one asset into the vault + registry. Returns the registry record (plus normalizer report)."""
    if kind not in ("model_3d", "pbr_texture"):
        raise ValueError("kind phải là model_3d hoặc pbr_texture")
    if not category or not re.match(r"^[a-z_]+(\.[a-z0-9_]+)*\.?$", category):
        raise ValueError(f"category không hợp lệ: {category!r} (ví dụ furniture.dining_chair, people.standing)")
    if mount_type not in MOUNT_TYPES:
        raise ValueError(f"mount_type phải thuộc {MOUNT_TYPES}")
    if not os.path.exists(src):
        raise FileNotFoundError(src)
    pol = license_policy(license_id)
    if pol.get("requires_attribution") and not (source_note or "").strip():
        raise ValueError(f"giấy phép {license_id} bắt buộc ghi công: thêm --source 'tác giả, link'")
    aid = asset_id or f"vault_{_slug(category)}_{_slug(os.path.splitext(os.path.basename(src.rstrip('/')))[0])}"
    adir = os.path.join(vault_dir(cfg), kind, aid)
    existed = os.path.isdir(adir)
    os.makedirs(adir, exist_ok=True)
    try:
        return _import_into(src, kind, category, license_id, pol, aid, adir, tags, phys_size_mm, mount_type, approved_by,
                            source_note, max_triangles, cfg)
    except Exception:
        if not existed:
            shutil.rmtree(adir, ignore_errors=True)  # a rejected import leaves nothing behind in the vault
        raise


def _import_into(src, kind, category, license_id, pol, aid, adir, tags, phys_size_mm, mount_type, approved_by,
                 source_note, max_triangles, cfg) -> dict:
    vcfg = _catalog().get("vault") or {}
    files, report = {}, {}

    if kind == "model_3d":
        if not src.lower().endswith(MODEL_EXTS):
            raise ValueError(f"định dạng model hỗ trợ: {MODEL_EXTS}")
        out_glb = os.path.join(adir, f"{aid}.glb")
        out_proxy_glb = os.path.join(adir, f"{aid}_proxy.glb")
        report = _normalize_model(src, out_glb, os.path.join(adir, "thumbnail.png"), phys_size_mm, mount_type,
                                  int(max_triangles if max_triangles is not None else vcfg.get("max_triangles", 0)),
                                  out_proxy_glb=out_proxy_glb)
        dev_max = float(vcfg.get("max_declared_size_deviation", 0.25))
        if report.get("max_dimension_deviation") is not None and report["max_dimension_deviation"] > dev_max:
            raise ValueError(f"kích thước khai báo lệch {report['max_dimension_deviation']:.0%} so với tỉ lệ mẫu (> {dev_max:.0%}): "
                             "không scale méo — kiểm tra lại --phys-size hoặc đơn vị gốc")
        entry = out_glb
        files["glb"] = {"file": os.path.basename(out_glb), "sha256": _sha(out_glb), "bytes": os.path.getsize(out_glb)}
        if os.path.isfile(out_proxy_glb):
            files["proxy_glb"] = {"file": os.path.basename(out_proxy_glb), "sha256": _sha(out_proxy_glb), "bytes": os.path.getsize(out_proxy_glb)}
        dims = report.get("dimensions_mm")
    else:
        with tempfile.TemporaryDirectory(prefix="cf-vault-pbr-") as td:
            if os.path.isfile(src) and src.lower().endswith(".zip"):
                with zipfile.ZipFile(src) as zf:
                    for zi in zf.infolist():
                        fn = os.path.basename(zi.filename)
                        if fn and fn.lower().endswith(MAP_EXTS) and ".." not in zi.filename:
                            with open(os.path.join(td, fn), "wb") as fo:
                                fo.write(zf.read(zi))
                pool = td
            elif os.path.isdir(src):
                pool = src
            else:
                raise ValueError("pbr_texture: đưa vào thư mục hoặc .zip chứa các map")
            names = sorted(n for n in os.listdir(pool) if n.lower().endswith(MAP_EXTS))
            slots = _match_pbr_slots(names)
            if "base_color" not in slots:
                raise ValueError(f"không tìm thấy map màu (BaseColor/Albedo/Color/Diffuse) trong {names}")
            for slot, n in slots.items():
                dst = os.path.join(adir, n)
                shutil.copy2(os.path.join(pool, n), dst)
                files[slot] = {"file": n, "sha256": _sha(dst), "bytes": os.path.getsize(dst)}
        entry = os.path.join(adir, files["base_color"]["file"])
        dims = None

    status = "QUARANTINED" if not pol["known"] else ("APPROVED" if approved_by else "PENDING_REVIEW")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    lic = {"id": license_id, "commercial_render": bool(pol["commercial_render"]), "redistribute_model": bool(pol["redistribute_model"]),
           "requires_attribution": bool(pol.get("requires_attribution")), "attribution": source_note or None,
           "review_status": status, "approved_by": approved_by, "approved_at": now if approved_by else None}
    meta = {"license": lic, "source_file": os.path.basename(src), "source_note": source_note, "mount_type": mount_type,
            "normalizer": report, "physical_scale_m": [1.0, 1.0]}
    if dims:
        meta["dimensions_mm"] = dims
    conn = registry.init_registry_db(registry.archviz_cache_dir(cfg))
    conn.execute(
        """INSERT OR REPLACE INTO assets (asset_id, revision, provider, provider_id, kind, category, tags_json, local_dir, entry_file,
           files_json, sha256, license_id, commercial_render, redistribute_model, review_status, retrieved_at, meta_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (aid, 1, "local_studio_vault", os.path.basename(src), kind, category, json.dumps(tags or [], ensure_ascii=False), adir, entry,
         json.dumps(files, ensure_ascii=False), next(iter(files.values()))["sha256"], license_id,
         1 if lic["commercial_render"] else 0, 1 if lic["redistribute_model"] else 0, status, now, json.dumps(meta, ensure_ascii=False)))
    conn.commit()
    conn.close()
    return {"asset_id": aid, "kind": kind, "category": category, "review_status": status, "license": lic, "entry_file": entry,
            "dimensions_mm": dims, "normalizer": report, "vault_dir": adir}


def approve_asset(asset_id: str, approved_by: str, cfg: dict = None) -> dict:
    """Named human approval of a PENDING_REVIEW vault asset (QUARANTINED = unknown license, cannot be approved)."""
    if not (approved_by or "").strip():
        raise ValueError("cần tên người duyệt")
    conn = registry.init_registry_db(registry.archviz_cache_dir(cfg))
    row = conn.execute("SELECT review_status, meta_json FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(asset_id)
    if row["review_status"] == "QUARANTINED":
        conn.close()
        raise ValueError("asset QUARANTINED (giấy phép không có trong license_policies) — không duyệt được")
    meta = json.loads(row["meta_json"] or "{}")
    lic = dict(meta.get("license") or {}, review_status="APPROVED", approved_by=approved_by,
               approved_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
    meta["license"] = lic
    conn.execute("UPDATE assets SET review_status = 'APPROVED', meta_json = ? WHERE asset_id = ?", (json.dumps(meta, ensure_ascii=False), asset_id))
    conn.commit()
    conn.close()
    return {"asset_id": asset_id, "review_status": "APPROVED", "approved_by": approved_by}
