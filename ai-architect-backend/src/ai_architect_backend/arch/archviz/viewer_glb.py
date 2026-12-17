"""Prepare local-library and internet 3D assets (`.gltf` or Draco `.glb`) as browser-ready binary `.glb`.

`viewer3d.js` runs strictly offline without a CDN Draco decoder or external multi-file glTF loader,
so approved registry models are exposed as single self-contained uncompressed `.glb` files:
- Non-Draco `.glb`: served directly with zero conversion.
- Non-Draco `.gltf` (e.g. Poly Haven `.gltf` + `.bin` + `textures/*.jpg`): packed in pure Python (~15 ms).
- Draco-compressed `.glb`/`.gltf` (e.g. BlenderKit): unpacked once via headless Blender and cached.
"""
from __future__ import annotations

import base64
import copy
import json
import logging
import os
import struct
import subprocess
import tempfile
import threading
import urllib.parse

_LOG = logging.getLogger(__name__)

GLB_MAGIC = 0x46546C67  # b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
_DRACO_EXT = "KHR_draco_mesh_compression"

_LOCK_GUARD = threading.Lock()
_ASSET_LOCKS: dict[str, threading.Lock] = {}

_MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

_BLENDER_UNPACK_SCRIPT = """import os, sys, bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise RuntimeError("missing src/out args")
src = os.path.abspath(argv[0])
out = os.path.abspath(argv[1])
max_tris = int(argv[2]) if len(argv) > 2 else 45000

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)

meshes = [o for o in bpy.data.objects if o.type == "MESH"]
if not meshes:
    raise RuntimeError("no meshes imported from glTF/GLB")

if max_tris > 0:
    tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)
    if tris > max_tris:
        ratio = max(0.05, min(1.0, float(max_tris) / float(tris)))
        for o in meshes:
            try:
                if not o.data.polygons:
                    continue
                mod = o.modifiers.new("cf_viewer_decimate", "DECIMATE")
                mod.ratio = ratio
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.modifier_apply(modifier=mod.name)
            except Exception:
                pass

bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(
    filepath=out,
    export_format="GLB",
    export_draco_mesh_compression_enable=False,
    export_apply=True,
    export_image_format="AUTO",
)
"""


def _lock_for(asset_id: str) -> threading.Lock:
    with _LOCK_GUARD:
        lk = _ASSET_LOCKS.get(asset_id)
        if lk is None:
            lk = threading.Lock()
            _ASSET_LOCKS[asset_id] = lk
        return lk


def _read_glb_json(path: str) -> dict | None:
    try:
        with open(path, "rb") as f:
            hdr = f.read(12)
            if len(hdr) < 12:
                return None
            magic, ver, _total = struct.unpack("<III", hdr)
            if magic != GLB_MAGIC or ver != 2:
                return None
            c_hdr = f.read(8)
            if len(c_hdr) < 8:
                return None
            c_len, c_type = struct.unpack("<II", c_hdr)
            if c_type != CHUNK_JSON or c_len <= 0 or c_len > 64 * 1024 * 1024:
                return None
            raw = f.read(c_len)
            if len(raw) < c_len:
                return None
            return json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, struct.error):
        return None


def glb_uses_draco(path: str) -> bool:
    """Return True iff `path` is a binary `.glb` referencing `KHR_draco_mesh_compression`."""
    doc = _read_glb_json(path)
    if not isinstance(doc, dict):
        return False
    used = doc.get("extensionsUsed") or []
    req = doc.get("extensionsRequired") or []
    return _DRACO_EXT in used or _DRACO_EXT in req


def _gltf_uses_draco(path: str) -> bool:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            return False
        used = doc.get("extensionsUsed") or []
        req = doc.get("extensionsRequired") or []
        return _DRACO_EXT in used or _DRACO_EXT in req
    except (OSError, ValueError):
        return False


def _safe_read_uri(uri: str, base_dir: str) -> bytes:
    if not isinstance(uri, str) or not uri:
        raise ValueError("empty glTF URI")
    if uri.startswith("data:"):
        head, _, payload = uri.partition(",")
        if ";base64" not in head:
            raise ValueError("unsupported non-base64 data URI")
        return base64.b64decode(payload)
    rel = urllib.parse.unquote(uri)
    if os.path.isabs(rel) or rel.startswith("/") or rel.startswith("\\"):
        raise ValueError(f"absolute URI blocked: {uri}")
    base_real = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(base_real, rel))
    if os.path.commonpath([base_real, target]) != base_real or target == base_real:
        raise ValueError(f"path traversal URI blocked: {uri}")
    with open(target, "rb") as f:
        return f.read()


def _infer_mime(img: dict, uri: str = "") -> str:
    mt = img.get("mimeType")
    if mt:
        return str(mt)
    if uri.startswith("data:"):
        head = uri[5:].split(";", 1)[0].split(",", 1)[0].strip()
        if head:
            return head
    ext = os.path.splitext(uri.split("?", 1)[0])[1].lower()
    return _MIME_BY_EXT.get(ext, "image/png")


def pack_gltf_to_glb(gltf_path: str, out_glb: str) -> str:
    """Pack a non-Draco `.gltf` (+ external `.bin` & textures) into a self-contained binary `.glb`."""
    if _gltf_uses_draco(gltf_path):
        raise ValueError("cannot pure-Python pack Draco-compressed glTF")
    with open(gltf_path, encoding="utf-8") as f:
        raw_doc = json.load(f)
    doc = copy.deepcopy(raw_doc)
    base_dir = os.path.realpath(os.path.dirname(os.path.abspath(gltf_path)))

    blob = bytearray()
    buf_offsets: list[int] = []
    for buf in doc.get("buffers") or []:
        while len(blob) % 4:
            blob.append(0)
        off = len(blob)
        uri = buf.get("uri")
        if not uri:
            raise ValueError("external .gltf buffer missing uri")
        data = _safe_read_uri(uri, base_dir)
        blob.extend(data)
        buf_offsets.append(off)

    buffer_views = list(doc.get("bufferViews") or [])
    for bv in buffer_views:
        bidx = int(bv.get("buffer", 0))
        if bidx < 0 or bidx >= len(buf_offsets):
            raise ValueError(f"invalid bufferView.buffer index {bidx}")
        bv["buffer"] = 0
        bv["byteOffset"] = int(bv.get("byteOffset", 0)) + buf_offsets[bidx]

    # Trim non-diffuse PBR maps (normal/occlusion/metallicRoughness) so packed viewer GLBs stay lightweight
    old_textures = list(doc.get("textures") or [])
    old_images = list(doc.get("images") or [])
    used_tex_indices: list[int] = []
    tex_remap: dict[int, int] = {}

    def _keep_tex(old_idx: int) -> int:
        if old_idx in tex_remap:
            return tex_remap[old_idx]
        new_idx = len(used_tex_indices)
        tex_remap[old_idx] = new_idx
        used_tex_indices.append(old_idx)
        return new_idx

    for mat in doc.get("materials") or []:
        pbr = mat.get("pbrMetallicRoughness") or {}
        had_mr_tex = "metallicRoughnessTexture" in pbr
        pbr.pop("metallicRoughnessTexture", None)
        if had_mr_tex and "metallicFactor" not in pbr:
            pbr["metallicFactor"] = 0.0
        bct = pbr.get("baseColorTexture")
        if isinstance(bct, dict) and "index" in bct:
            idx = int(bct["index"])
            if 0 <= idx < len(old_textures):
                bct["index"] = _keep_tex(idx)
            else:
                pbr.pop("baseColorTexture", None)
        if pbr:
            mat["pbrMetallicRoughness"] = pbr
        mat.pop("normalTexture", None)
        mat.pop("occlusionTexture", None)
        mat.pop("emissiveTexture", None)

    new_textures: list[dict] = []
    used_img_indices: list[int] = []
    img_remap: dict[int, int] = {}

    def _keep_img(old_idx: int) -> int:
        if old_idx in img_remap:
            return img_remap[old_idx]
        new_idx = len(used_img_indices)
        img_remap[old_idx] = new_idx
        used_img_indices.append(old_idx)
        return new_idx

    for old_t_idx in used_tex_indices:
        tex = copy.deepcopy(old_textures[old_t_idx])
        src = tex.get("source")
        if src is None:
            webp_ext = (tex.get("extensions") or {}).get("EXT_texture_webp")
            if isinstance(webp_ext, dict):
                src = webp_ext.get("source")
        if isinstance(src, int) and 0 <= src < len(old_images):
            tex["source"] = _keep_img(src)
            if isinstance(tex.get("extensions"), dict) and "EXT_texture_webp" in tex["extensions"]:
                tex["extensions"]["EXT_texture_webp"]["source"] = tex["source"]
        new_textures.append(tex)

    new_images: list[dict] = []
    for old_i_idx in used_img_indices:
        img = copy.deepcopy(old_images[old_i_idx])
        if "bufferView" not in img:
            uri = img.pop("uri", "")
            raw = _safe_read_uri(uri, base_dir)
            while len(blob) % 4:
                blob.append(0)
            off = len(blob)
            blob.extend(raw)
            bv_idx = len(buffer_views)
            buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw)})
            img["bufferView"] = bv_idx
            img["mimeType"] = _infer_mime(img, uri)
        new_images.append(img)

    if new_textures:
        doc["textures"] = new_textures
    else:
        doc.pop("textures", None)
    if new_images:
        doc["images"] = new_images
    else:
        doc.pop("images", None)
    if buffer_views:
        doc["bufferViews"] = buffer_views
    else:
        doc.pop("bufferViews", None)

    while len(blob) % 4:
        blob.append(0)
    if len(blob) > 0:
        doc["buffers"] = [{"byteLength": len(blob)}]
    else:
        doc.pop("buffers", None)

    has_webp = any(im.get("mimeType") == "image/webp" for im in new_images)
    for key in ("extensionsUsed", "extensionsRequired"):
        if key in doc:
            filtered = [e for e in (doc.get(key) or []) if e == "EXT_texture_webp" and has_webp]
            if filtered:
                doc[key] = filtered
            else:
                doc.pop(key, None)

    json_bytes = bytearray(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    while len(json_bytes) % 4:
        json_bytes.append(0x20)

    total_len = 12 + 8 + len(json_bytes) + ((8 + len(blob)) if len(blob) > 0 else 0)
    out_dir = os.path.dirname(os.path.abspath(out_glb))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".viewer.glb.tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(struct.pack("<III", GLB_MAGIC, 2, total_len))
            f.write(struct.pack("<II", len(json_bytes), CHUNK_JSON))
            f.write(json_bytes)
            if len(blob) > 0:
                f.write(struct.pack("<II", len(blob), CHUNK_BIN))
                f.write(blob)
        os.replace(tmp, out_glb)
    except Exception:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise
    return out_glb


def unpack_draco_glb_via_blender(src_path: str, out_glb: str, max_tris: int = 45000, timeout_s: int = 120) -> str:
    """Decode a Draco-compressed `.glb`/`.gltf` via headless Blender into an uncompressed `.glb`."""
    from ..engine import _resolve_blender
    from ...process_env import NOWIN
    from ...proc import oom_first

    blender = _resolve_blender()
    out_dir = os.path.dirname(os.path.abspath(out_glb))
    os.makedirs(out_dir, exist_ok=True)
    s_fd, script_path = tempfile.mkstemp(dir=out_dir, suffix=".unpack.py")
    o_fd, tmp_glb = tempfile.mkstemp(dir=out_dir, suffix=".tmp.glb")
    os.close(o_fd)
    try:
        with os.fdopen(s_fd, "w", encoding="utf-8") as f:
            f.write(_BLENDER_UNPACK_SCRIPT)
        cmd = oom_first([
            blender, "-b", "--factory-startup", "--disable-autoexec",
            "--python", script_path, "--", os.path.abspath(src_path), tmp_glb, str(int(max_tris)),
        ])
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout_s, **NOWIN)
        if res.returncode != 0 or not os.path.isfile(tmp_glb) or os.path.getsize(tmp_glb) <= 20:
            raise RuntimeError(f"Blender GLB unpack failed (rc={res.returncode}): {(res.stdout or '')[-500:]}")
        if glb_uses_draco(tmp_glb):
            raise RuntimeError("Blender exported GLB still uses Draco compression")
        os.replace(tmp_glb, out_glb)
    finally:
        for p in (script_path, tmp_glb, tmp_glb + ".glb"):
            if p and os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass
    return out_glb


def ensure_proxy_glb(asset_id: str, src_path: str, cache_dir: str, *, max_tris: int = 2500) -> str:
    """Create or return cached low-poly Proxy LOD `.glb` (`<= max_tris`, uncompressed) for 60 FPS WebGL."""
    ap = os.path.abspath(src_path)
    if not os.path.isfile(ap):
        raise FileNotFoundError(ap)
    os.makedirs(cache_dir, exist_ok=True)
    out = os.path.join(os.path.abspath(cache_dir), f"{asset_id}_proxy.glb")
    lk = _lock_for(f"proxy:{asset_id}")
    with lk:
        if (
            os.path.isfile(out)
            and os.path.getsize(out) > 20
            and os.path.getmtime(out) >= os.path.getmtime(ap)
            and not glb_uses_draco(out)
        ):
            return out
        return unpack_draco_glb_via_blender(ap, out, max_tris=max(300, int(max_tris)))


def resolve_asset_glb(asset_id: str, cfg: dict | None = None, *, allow_convert: bool = True, allow_unapproved: bool = False) -> str | None:
    """Resolve a registry `model_3d` asset to a browser-ready uncompressed `.glb` path.

    When `allow_convert=False`, performs an O(1) file-existence check only (safe inside fast listing endpoints).
    When `allow_convert=True`, packs `.gltf` or unpacks Draco `.glb` once to `<local_dir>/<asset_id>.viewer.glb`.
    When `allow_unapproved=True` (preview-only for studio staff), also falls back to unapproved/removed DB rows.
    """
    if not asset_id:
        return None
    try:
        from . import registry
        rec = registry.load_approved_registry(cfg or None, allow_redistribution_only=False).get(asset_id)
        if not rec and allow_unapproved:
            conn = registry.init_registry_db(registry.archviz_cache_dir(cfg or None))
            try:
                row = conn.execute(
                    "SELECT asset_id, kind, entry_file FROM assets WHERE asset_id = ?",
                    (str(asset_id),),
                ).fetchone()
                rec = dict(row) if row else None
            finally:
                conn.close()
    except Exception:  # noqa: BLE001
        return None
    if not rec or rec.get("kind") != "model_3d":
        return None
    entry = rec.get("entry_file") or ""
    if not entry or not os.path.isfile(entry):
        return None
    ext = os.path.splitext(entry)[1].lower()
    if ext not in (".glb", ".gltf"):
        return None
    if not allow_convert:
        return entry
    if ext == ".glb" and not glb_uses_draco(entry):
        return entry

    out = os.path.join(os.path.dirname(entry), f"{asset_id}.viewer.glb")
    lk = _lock_for(str(asset_id))
    with lk:
        try:
            if (
                os.path.isfile(out)
                and os.path.getsize(out) > 20
                and os.path.getmtime(out) >= os.path.getmtime(entry)
                and not glb_uses_draco(out)
            ):
                return out
            if ext == ".gltf" and not _gltf_uses_draco(entry):
                return pack_gltf_to_glb(entry, out)
            return unpack_draco_glb_via_blender(entry, out)
        except Exception as exc:  # noqa: BLE001
            _LOG.warning("resolve_asset_glb failed for %s (%s): %s", asset_id, entry, exc)
            return None


_PREWARM_LOCK = threading.Lock()
_PREWARM_STATE = {"running": False, "total": 0, "done": 0, "failed": 0, "current": ""}


def is_asset_warm(asset_id: str, cfg: dict | None = None, *, _rec: dict | None = None) -> bool:
    """Return True iff `asset_id` already has a viewer-ready non-Draco `.glb` (direct or cached)."""
    if not asset_id:
        return False
    rec = _rec
    if rec is None:
        try:
            from . import registry
            rec = registry.load_approved_registry(cfg or None, allow_redistribution_only=False).get(asset_id)
        except Exception:  # noqa: BLE001
            return False
    if not rec or rec.get("kind") != "model_3d":
        return False
    entry = rec.get("entry_file") or ""
    if not entry or not os.path.isfile(entry):
        return False
    ext = os.path.splitext(entry)[1].lower()
    if ext not in (".glb", ".gltf"):
        return False
    if ext == ".glb" and not glb_uses_draco(entry):
        return True
    out = os.path.join(os.path.dirname(entry), f"{asset_id}.viewer.glb")
    return (
        os.path.isfile(out)
        and os.path.getsize(out) > 20
        and os.path.getmtime(out) >= os.path.getmtime(entry)
        and not glb_uses_draco(out)
    )


def prewarm_status() -> dict:
    """Thread-safe snapshot of background library pre-warming progress."""
    with _PREWARM_LOCK:
        return dict(_PREWARM_STATE)


def start_prewarm(cfg: dict | None = None, asset_ids: list[str] | None = None) -> dict:
    """Warm cold approved `model_3d` assets in a background daemon thread (fast `.gltf` first, then Draco)."""
    from . import registry

    with _PREWARM_LOCK:
        if _PREWARM_STATE["running"]:
            return dict(_PREWARM_STATE)
        try:
            reg = registry.load_approved_registry(cfg or None, allow_redistribution_only=False)
        except Exception:  # noqa: BLE001
            return dict(_PREWARM_STATE)
        wanted = set(str(x) for x in asset_ids) if asset_ids else None
        cold_gltf: list[str] = []
        cold_draco: list[str] = []
        for aid, rec in reg.items():
            if wanted is not None and aid not in wanted:
                continue
            if not rec or rec.get("kind") != "model_3d":
                continue
            entry = rec.get("entry_file") or ""
            if not entry or not os.path.isfile(entry):
                continue
            ext = os.path.splitext(entry)[1].lower()
            if ext not in (".glb", ".gltf"):
                continue
            if is_asset_warm(aid, cfg=cfg, _rec=rec):
                continue
            if ext == ".gltf" and not _gltf_uses_draco(entry):
                cold_gltf.append(aid)
            else:
                cold_draco.append(aid)
        queue = sorted(cold_gltf) + sorted(cold_draco)
        if not queue:
            _PREWARM_STATE.update({"running": False, "total": 0, "done": 0, "failed": 0, "current": ""})
            return dict(_PREWARM_STATE)
        _PREWARM_STATE.update({"running": True, "total": len(queue), "done": 0, "failed": 0, "current": queue[0]})

        def _worker():
            try:
                for aid in queue:
                    with _PREWARM_LOCK:
                        _PREWARM_STATE["current"] = aid
                    ok = False
                    try:
                        ok = bool(resolve_asset_glb(aid, cfg=cfg, allow_convert=True))
                    except Exception:  # noqa: BLE001
                        ok = False
                    with _PREWARM_LOCK:
                        _PREWARM_STATE["done"] += 1
                        if not ok:
                            _PREWARM_STATE["failed"] += 1
            finally:
                with _PREWARM_LOCK:
                    _PREWARM_STATE["running"] = False
                    _PREWARM_STATE["current"] = ""

        threading.Thread(target=_worker, name="cf-viewer-prewarm", daemon=True).start()
        return dict(_PREWARM_STATE)
