"""Generate 3D furniture & object `.glb` models from AI prompts/reference images or open-source
multi-view/single-image photo reconstruction, then normalize & save permanently into the Studio
Vault + Office Collection (`USR-*`).

Two selectable creation paths:
  1. ``ai_prompt``: Vietnamese/English natural-language prompt (plus optional reference image for
     automatic color/material extraction and optional configured LLM 3D-part layout) -> clean
     multi-part PBR ``.glb``.
  2. ``multiview_hull`` (built-in offline) & GitHub open-source GPU adapters:
     - ``multiview_hull``: Zero-download 1–4+ angle photo Visual Hull carving (``numpy`` +
       ``scipy`` + ``PIL``) with Laplacian smoothing & embedded multi-view PNG photo atlas.
     - ``hunyuan3d_2mv``: `Tencent-Hunyuan/Hunyuan3D-2` (multi-view 1–4 angle photos -> PBR GLB).
     - ``triposr``: `VAST-AI-Research/TripoSR` (MIT license, single image -> GLB <1s).
     - ``instantmesh``: `TencentARC/InstantMesh` (Apache-2.0, multi-view -> GLB).
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import math
import os
import re
import secrets
import shutil
import struct
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ..cq_backend import NOWIN

_MAX_IMAGE_BYTES = 6_000_000
_VALID_MOUNTS = ("floor", "on_table", "wall_mount", "ceiling_hang")
_GPU_CACHE: dict | None = None

ENGINE_SPECS: dict[str, dict[str, Any]] = {
    "ai_prompt": {
        "id": "ai_prompt",
        "mode": "ai",
        "label": "AI tạo mẫu 3D (Prompt / Ảnh tham chiếu)",
        "description": "Sinh mô hình 3D nội thất/vật thể nhiều chi tiết PBR từ mô tả tiếng Việt/Anh và ảnh tham chiếu màu sắc. Chạy ngay offline.",
        "supports_prompt": True,
        "supports_ref_image": True,
        "supports_multiview": False,
        "views": [],
        "license": "Built-in CADFabric AI",
        "repo_url": "",
        "vram_gb": 0,
        "dir_name": "",
        "env_var": "",
        "install_hint": "",
    },
    "multiview_hull": {
        "id": "multiview_hull",
        "mode": "opensource_image",
        "label": "Dựng 3D từ ảnh nhiều góc (Mã nguồn mở tích hợp — Offline)",
        "description": "Tách nền tự động và dựng khối 3D Visual Hull từ 1–4 góc chụp (Trước, Trái/Phải, Sau, Trên) kèm phủ ảnh thật lên bề mặt. Sẵn sàng ngay không cần tải thêm.",
        "supports_prompt": False,
        "supports_ref_image": False,
        "supports_multiview": True,
        "views": ["front", "left", "right", "back", "top"],
        "license": "Open-Source Python Stack (NumPy/SciPy/PIL/Blender)",
        "repo_url": "",
        "vram_gb": 0,
        "dir_name": "",
        "env_var": "",
        "install_hint": "",
    },
    "hunyuan3d_2mv": {
        "id": "hunyuan3d_2mv",
        "mode": "opensource_image",
        "label": "Hunyuan3D-2mini (GitHub Tencent — 1 ảnh → hình khối chi tiết, GPU)",
        "description": "Mã nguồn mở của Tencent: hình khối sạch và chi tiết hơn TripoSR (đã so trên cùng ảnh ghế), tự động chiếu màu từ ảnh mẫu (0 VRAM phụ); chạy ~2 phút/ảnh trên RTX 3060 12 GB. Giấy phép loại trừ EU, Anh, Hàn Quốc.",
        "supports_prompt": False,
        "supports_ref_image": False,
        "supports_multiview": False,
        "views": ["front"],
        "license": "Tencent Hunyuan Community License (không dùng ở EU/Anh/Hàn Quốc)",
        "repo_url": "https://github.com/Tencent/Hunyuan3D-2",
        "vram_gb": 8,
        "dir_name": "Hunyuan3D-2",
        "env_var": "CADFABRIC_HUNYUAN3D_DIR",
        "install_hint": (
            "git clone https://github.com/Tencent/Hunyuan3D-2 && cd Hunyuan3D-2 && python3 -m venv .venv && "
            ".venv/bin/pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu121 && "
            ".venv/bin/pip install transformers==4.46.3 accelerate==1.1.1 diffusers==0.31.0 'huggingface_hub<1.0' einops omegaconf trimesh pymeshlab xatlas 'rembg[cpu]' onnxruntime opencv-python-headless && "
            "# tải trọng số tencent/Hunyuan3D-2mini (thư mục hunyuan3d-dit-v2-mini-turbo) vào models/tencent/Hunyuan3D-2mini; "
            "# đặt thư mục vào <workspace>/engines/Hunyuan3D-2 hoặc biến CADFABRIC_HUNYUAN3D_DIR"
        ),
    },
    "triposr": {
        "id": "triposr",
        "mode": "opensource_image",
        "label": "TripoSR (GitHub MIT — 1 ảnh → 3D <1s, GPU)",
        "description": "Mã nguồn mở nhẹ (MIT) dựng mesh 3D nhanh dưới 1 giây từ 1 ảnh chụp rõ vật thể (~6 GB VRAM).",
        "supports_prompt": False,
        "supports_ref_image": False,
        "supports_multiview": False,
        "views": ["front"],
        "license": "MIT",
        "repo_url": "https://github.com/VAST-AI-Research/TripoSR",
        "vram_gb": 6,
        "dir_name": "TripoSR",
        "env_var": "CADFABRIC_TRIPOSR_DIR",
        "install_hint": (
            "git clone https://github.com/VAST-AI-Research/TripoSR && "
            "cd TripoSR && pip install -r requirements.txt && "
            "# Đặt thư mục vào <data_dir>/engines/TripoSR hoặc đặt biến CADFABRIC_TRIPOSR_DIR"
        ),
    },
    "instantmesh": {
        "id": "instantmesh",
        "mode": "opensource_image",
        "label": "InstantMesh (GitHub Apache-2.0 — Nhiều góc ảnh, GPU)",
        "description": "Mã nguồn mở tái tạo lưới 3D có texture từ 1 hoặc nhiều góc chụp (~12 GB VRAM).",
        "supports_prompt": False,
        "supports_ref_image": False,
        "supports_multiview": True,
        "views": ["front", "back", "left", "right"],
        "license": "Apache-2.0",
        "repo_url": "https://github.com/TencentARC/InstantMesh",
        "vram_gb": 12,
        "dir_name": "InstantMesh",
        "env_var": "CADFABRIC_INSTANTMESH_DIR",
        "install_hint": (
            "git clone https://github.com/TencentARC/InstantMesh && "
            "cd InstantMesh && pip install -r requirements.txt && "
            "# Cấu hình model_gen.instantmesh_url hoặc biến CADFABRIC_INSTANTMESH_DIR"
        ),
    },
}

# Reusable PBR materials (rgba linear-ish factor, metallic, roughness)
_MATERIALS: dict[str, tuple[list[float], float, float]] = {
    "oak": ([0.68, 0.50, 0.32, 1.0], 0.0, 0.56),
    "walnut": ([0.34, 0.22, 0.14, 1.0], 0.0, 0.50),
    "fabric_cream": ([0.88, 0.85, 0.79, 1.0], 0.0, 0.88),
    "fabric_taupe": ([0.58, 0.53, 0.48, 1.0], 0.0, 0.86),
    "fabric_charcoal": ([0.24, 0.26, 0.30, 1.0], 0.0, 0.85),
    "fabric_sage": ([0.45, 0.56, 0.49, 1.0], 0.0, 0.86),
    "fabric_navy": ([0.16, 0.25, 0.42, 1.0], 0.0, 0.86),
    "leather_cognac": ([0.52, 0.30, 0.16, 1.0], 0.04, 0.42),
    "stone_marble": ([0.91, 0.90, 0.87, 1.0], 0.0, 0.22),
    "dark_metal": ([0.14, 0.15, 0.18, 1.0], 0.82, 0.34),
    "chrome": ([0.84, 0.86, 0.89, 1.0], 0.94, 0.16),
    "brass": ([0.78, 0.62, 0.30, 1.0], 0.88, 0.28),
    "ceramic": ([0.95, 0.95, 0.93, 1.0], 0.02, 0.18),
    "white_matte": ([0.92, 0.92, 0.90, 1.0], 0.0, 0.64),
    "smoked_glass": ([0.20, 0.26, 0.32, 0.58], 0.08, 0.10),
    "lamp_glow": ([0.99, 0.93, 0.75, 1.0], 0.0, 0.40),
    "soil": ([0.22, 0.16, 0.11, 1.0], 0.0, 0.95),
    "foliage": ([0.20, 0.46, 0.24, 1.0], 0.0, 0.72),
    "custom_primary": ([0.55, 0.48, 0.42, 1.0], 0.02, 0.70),
}


def _detect_gpu() -> dict:
    """Return cached local NVIDIA GPU capabilities via `nvidia-smi` (non-blocking best-effort)."""
    global _GPU_CACHE
    if _GPU_CACHE is not None:
        return dict(_GPU_CACHE)
    info = {"available": False, "name": "", "vram_mb": 0}
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            r = subprocess.run(
                [smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, check=False, **NOWIN,
            )
            line = (r.stdout or "").strip().splitlines()[0] if (r.returncode == 0 and r.stdout.strip()) else ""
            if "," in line:
                name, vram = [x.strip() for x in line.split(",", 1)]
                info = {"available": True, "name": name, "vram_mb": int(float(vram))}
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
    _GPU_CACHE = info
    return dict(info)


def _engine_data_dirs(cfg: dict | None, spec: dict) -> list[str]:
    mg = (cfg or {}).get("model_gen") or {}
    from .. import config as _cfg_mod
    base = _cfg_mod.data_dir(cfg or {})
    dirs = []
    if spec.get("env_var") and os.environ.get(spec["env_var"]):
        dirs.append(os.environ[spec["env_var"]])
    if mg.get(spec["id"] + "_dir"):
        dirs.append(str(mg[spec["id"] + "_dir"]))
    if spec.get("dir_name"):
        dirs.append(os.path.join(base, "engines", spec["dir_name"]))
        try:                                                  # <workspace>/engines/<name> next to the checkout (engines are big: kept outside the git tree's tracked files)
            dirs.append(os.path.join(str(Path(__file__).resolve().parents[6]), "engines", spec["dir_name"]))
        except IndexError:
            pass
    return dirs


def _resolve_external_engine(engine_id: str, cfg: dict | None) -> dict | None:
    """Check whether an external open-source engine has a configured URL, CLI command, or local clone."""
    spec = ENGINE_SPECS.get(engine_id)
    if not spec or spec["vram_gb"] == 0:
        return None
    mg = (cfg or {}).get("model_gen") or {}
    url = str(mg.get(f"{engine_id}_url") or os.environ.get(f"CADFABRIC_{engine_id.upper()}_URL") or "").strip()
    if url:
        return {"kind": "http", "url": url}
    cmd = mg.get(f"{engine_id}_cmd")
    if cmd:
        return {"kind": "cmd", "cmd": list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)]}
    for d in _engine_data_dirs(cfg, spec):
        if not d or not os.path.isdir(d):
            continue
        run_py = os.path.join(d, "run.py")
        gradio_py = os.path.join(d, "gradio_app.py")
        if os.path.isfile(run_py):
            py = os.path.join(d, ".venv", "bin", "python")
            if not os.path.isfile(py):
                py = shutil.which("python3") or "python3"
            return {"kind": "repo_cli", "dir": d, "python": py, "script": run_py}
        if engine_id == "hunyuan3d_2mv" and os.path.isdir(os.path.join(d, "hy3dgen")) and os.path.isfile(os.path.join(d, ".venv", "bin", "python")):
            # Hunyuan3D-2mini shape model, driven by our own wrapper (the repo ships no run.py)
            return {"kind": "repo_cli", "dir": d, "python": os.path.join(d, ".venv", "bin", "python"),
                    "script": os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine_scripts", "hunyuan_run.py")}
        if os.path.isfile(gradio_py) or os.path.isdir(os.path.join(d, "hy3dgen")):
            return {"kind": "repo_dir", "dir": d}
    return None


def list_engines(cfg: dict | None = None) -> dict:
    """Describe all available 3D model generation engines and whether each external GPU backend is ready."""
    gpu = _detect_gpu()
    out = []
    for eid, spec in ENGINE_SPECS.items():
        if eid in ("ai_prompt", "multiview_hull"):
            ready = True
            backend = "builtin"
        else:
            ext = _resolve_external_engine(eid, cfg)
            ready = bool(ext and ext["kind"] in ("http", "cmd", "repo_cli"))
            backend = ext["kind"] if ext else "not_installed"
        out.append({
            "id": eid,
            "mode": spec["mode"],
            "label": spec["label"],
            "description": spec["description"],
            "ready": ready,
            "backend": backend,
            "supports_prompt": spec["supports_prompt"],
            "supports_ref_image": spec["supports_ref_image"],
            "supports_multiview": spec["supports_multiview"],
            "views": list(spec["views"]),
            "license": spec["license"],
            "repo_url": spec["repo_url"],
            "vram_gb": spec["vram_gb"],
            "install_hint": spec["install_hint"],
        })
    return {"gpu": gpu, "engines": out}


def _decode_image_b64(data_str: str, max_bytes: int = _MAX_IMAGE_BYTES):
    """Decode base64/data-URI photo safely into an RGBA PIL Image capped at 1024px."""
    from PIL import Image

    if not isinstance(data_str, str) or not data_str.strip():
        raise ValueError("dữ liệu ảnh trống")
    s = data_str.strip()
    if s.startswith("data:"):
        if ";base64," not in s:
            raise ValueError("ảnh phải ở định dạng base64")
        s = s.split(";base64,", 1)[1]
    try:
        raw = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"mã ảnh base64 không hợp lệ: {exc}") from exc
    if len(raw) > max_bytes:
        raise ValueError(f"ảnh quá lớn (tối đa {max_bytes // 1_000_000} MB mỗi góc)")
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        rgba = im.convert("RGBA")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"không đọc được file ảnh: {exc}") from exc
    if max(rgba.size) > 1024:
        rgba.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return rgba


# ---------------------------------------------------------------- GLB binary writer + primitive geometry helpers
def _add_box(parts: dict, mat_key: str, cx: float, y0: float, cz: float, sx: float, sy: float, sz: float) -> None:
    hx, hz = max(1e-4, sx) * 0.5, max(1e-4, sz) * 0.5
    x0, x1 = cx - hx, cx + hx
    y1 = y0 + max(1e-4, sy)
    z0, z1 = cz - hz, cz + hz
    faces = [
        ((0.0, 0.0, 1.0), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0.0, 0.0, -1.0), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
        ((1.0, 0.0, 0.0), [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)]),
        ((-1.0, 0.0, 0.0), [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)]),
        ((0.0, 1.0, 0.0), [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)]),
        ((0.0, -1.0, 0.0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
    ]
    bucket = parts.setdefault(mat_key, {"pos": [], "nrm": [], "uv": [], "idx": []})
    pos, nrm, uv, idx = bucket["pos"], bucket["nrm"], bucket["uv"], bucket["idx"]
    for n, quad in faces:
        base = len(pos)
        for p in quad:
            pos.append(p)
            nrm.append(n)
            uv.append((0.5, 0.5))
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])


def _add_frustum(parts: dict, mat_key: str, cx: float, y0: float, cz: float, r_bot: float, r_top: float, h: float, segs: int = 16) -> None:
    """Append a capped frustum/cylinder along +Y from y0 to y0+h."""
    r_bot = max(1e-4, r_bot)
    r_top = max(1e-4, r_top)
    h = max(1e-4, h)
    y1 = y0 + h
    bucket = parts.setdefault(mat_key, {"pos": [], "nrm": [], "uv": [], "idx": []})
    pos, nrm, uv, idx = bucket["pos"], bucket["nrm"], bucket["uv"], bucket["idx"]
    # Side strip (flat/smooth normals per segment)
    slope = (r_bot - r_top) / h
    ny_base = slope / math.hypot(1.0, slope)
    nr_base = 1.0 / math.hypot(1.0, slope)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        base = len(pos)
        verts = [
            ((cx + r_bot * c0, y0, cz + r_bot * s0), (nr_base * c0, ny_base, nr_base * s0)),
            ((cx + r_bot * c1, y0, cz + r_bot * s1), (nr_base * c1, ny_base, nr_base * s1)),
            ((cx + r_top * c1, y1, cz + r_top * s1), (nr_base * c1, ny_base, nr_base * s1)),
            ((cx + r_top * c0, y1, cz + r_top * s0), (nr_base * c0, ny_base, nr_base * s0)),
        ]
        for p, n in verts:
            pos.append(p)
            nrm.append(n)
            uv.append((0.5, 0.5))
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    # Top & bottom caps
    for cap_y, cap_r, ny, rev in ((y1, r_top, 1.0, False), (y0, r_bot, -1.0, True)):
        c_idx = len(pos)
        pos.append((cx, cap_y, cz))
        nrm.append((0.0, ny, 0.0))
        uv.append((0.5, 0.5))
        ring_base = len(pos)
        for i in range(segs + 1):
            a = 2.0 * math.pi * i / segs
            pos.append((cx + cap_r * math.cos(a), cap_y, cz + cap_r * math.sin(a)))
            nrm.append((0.0, ny, 0.0))
            uv.append((0.5, 0.5))
        for i in range(segs):
            if rev:
                idx.extend([c_idx, ring_base + i, ring_base + i + 1])
            else:
                idx.extend([c_idx, ring_base + i + 1, ring_base + i])


def _add_ellipsoid(parts: dict, mat_key: str, cx: float, cy: float, cz: float, rx: float, ry: float, rz: float, u_segs: int = 14, v_segs: int = 10) -> None:
    bucket = parts.setdefault(mat_key, {"pos": [], "nrm": [], "uv": [], "idx": []})
    pos, nrm, uv, idx = bucket["pos"], bucket["nrm"], bucket["uv"], bucket["idx"]
    base = len(pos)
    for iv in range(v_segs + 1):
        phi = math.pi * iv / v_segs
        sp, cp = math.sin(phi), math.cos(phi)
        for iu in range(u_segs + 1):
            th = 2.0 * math.pi * iu / u_segs
            st, ct = math.sin(th), math.cos(th)
            nx, ny, nz = sp * ct, cp, sp * st
            pos.append((cx + rx * nx, cy + ry * ny, cz + rz * nz))
            l = math.sqrt((nx / max(1e-4, rx)) ** 2 + (ny / max(1e-4, ry)) ** 2 + (nz / max(1e-4, rz)) ** 2) or 1.0
            nrm.append(((nx / rx) / l, (ny / ry) / l, (nz / rz) / l))
            uv.append((0.5, 0.5))
    stride = u_segs + 1
    for iv in range(v_segs):
        for iu in range(u_segs):
            a = base + iv * stride + iu
            b = a + stride
            idx.extend([a, b, a + 1, b, b + 1, a + 1])


def _normalize_parts_bbox(parts: dict, w_m: float, d_m: float, h_m: float) -> None:
    """Shift and rescale all primitives so the combined mesh hits exact `[W, H, D]` bottom-centered."""
    xs = [p[0] for b in parts.values() for p in b["pos"]]
    ys = [p[1] for b in parts.values() for p in b["pos"]]
    zs = [p[2] for b in parts.values() for p in b["pos"]]
    if not xs:
        return
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    minz, maxz = min(zs), max(zs)
    cx = (minx + maxx) * 0.5
    cz = (minz + maxz) * 0.5
    sx = w_m / max(1e-5, maxx - minx)
    sy = h_m / max(1e-5, maxy - miny)
    sz = d_m / max(1e-5, maxz - minz)
    for b in parts.values():
        b["pos"] = [((x - cx) * sx, (y - miny) * sy, (z - cz) * sz) for (x, y, z) in b["pos"]]


def _write_glb(parts: dict, mat_defs: dict, node_name: str, out_path: Path, png_bytes: bytes | None = None) -> bytes:
    """Serialize `parts` ({mat_key: {pos, nrm, uv?, idx}}) into a standard 4-byte-aligned glTF 2.0 GLB."""
    blob = bytearray()
    accessors: list[dict] = []
    buffer_views: list[dict] = []
    materials_gltf: list[dict] = []
    primitives: list[dict] = []

    def _pad4():
        while len(blob) % 4:
            blob.append(0)

    has_tex = bool(png_bytes)
    images_gltf: list[dict] = []
    textures_gltf: list[dict] = []
    samplers_gltf: list[dict] = []
    if png_bytes:
        _pad4()
        t_off = len(blob)
        blob.extend(png_bytes)
        t_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": t_off, "byteLength": len(png_bytes)})
        images_gltf.append({"bufferView": t_bv, "mimeType": "image/png"})
        samplers_gltf.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
        textures_gltf.append({"sampler": 0, "source": 0})

    for mat_idx, (mat_key, geom) in enumerate(parts.items()):
        pts = geom["pos"]
        nrms = geom["nrm"]
        idxs = geom["idx"]
        if not pts or not idxs:
            continue
        rgba, met, rough = mat_defs.get(mat_key, _MATERIALS["custom_primary"])
        pbr: dict[str, Any] = {
            "baseColorFactor": [round(float(c), 4) for c in rgba],
            "metallicFactor": round(float(met), 3),
            "roughnessFactor": round(float(rough), 3),
        }
        if has_tex and geom.get("textured"):
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
            pbr["baseColorTexture"] = {"index": 0}
        mat_obj: dict[str, Any] = {
            "name": mat_key,
            "doubleSided": True,
            "alphaMode": "BLEND" if rgba[3] < 0.99 else "OPAQUE",
            "pbrMetallicRoughness": pbr,
        }
        if mat_key == "lamp_glow":
            mat_obj["emissiveFactor"] = [0.95, 0.84, 0.55]
        m_slot = len(materials_gltf)
        materials_gltf.append(mat_obj)

        def _append_vec(vecs: list[tuple[float, ...]], dims: int, with_minmax: bool) -> int:
            _pad4()
            off = len(blob)
            fmt = "<" + ("3f" if dims == 3 else "2f")
            for v in vecs:
                blob.extend(struct.pack(fmt, *v[:dims]))
            bv = len(buffer_views)
            buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(blob) - off, "target": 34962})
            acc: dict[str, Any] = {
                "bufferView": bv,
                "byteOffset": 0,
                "componentType": 5126,
                "count": len(vecs),
                "type": "VEC3" if dims == 3 else "VEC2",
            }
            if with_minmax:
                acc["min"] = [round(min(v[k] for v in vecs), 6) for k in range(dims)]
                acc["max"] = [round(max(v[k] for v in vecs), 6) for k in range(dims)]
            a_idx = len(accessors)
            accessors.append(acc)
            return a_idx

        pos_acc = _append_vec(pts, 3, True)
        nrm_acc = _append_vec(nrms, 3, False)
        attrs: dict[str, int] = {"POSITION": pos_acc, "NORMAL": nrm_acc}
        uvs = geom.get("uv")
        if uvs and len(uvs) == len(pts):
            attrs["TEXCOORD_0"] = _append_vec(uvs, 2, False)

        _pad4()
        i_off = len(blob)
        for iv in idxs:
            blob.extend(struct.pack("<I", int(iv)))
        i_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": i_off, "byteLength": len(blob) - i_off, "target": 34963})
        i_acc = len(accessors)
        accessors.append({"bufferView": i_bv, "byteOffset": 0, "componentType": 5125, "count": len(idxs), "type": "SCALAR"})
        primitives.append({"attributes": attrs, "indices": i_acc, "material": m_slot})

    if not primitives:
        raise ValueError("mô hình 3D sinh ra không có hình học hợp lệ")
    _pad4()

    gltf_doc: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "CadFabric ModelGen"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": node_name, "mesh": 0}],
        "meshes": [{"name": node_name, "primitives": primitives}],
        "materials": materials_gltf,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(blob)}],
    }
    if images_gltf:
        gltf_doc["images"] = images_gltf
        gltf_doc["textures"] = textures_gltf
        gltf_doc["samplers"] = samplers_gltf

    json_bytes = json.dumps(gltf_doc, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    while len(json_bytes) % 4:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(blob)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    c_json = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    c_bin = struct.pack("<II", len(blob), 0x004E4942) + bytes(blob)
    glb_data = header + c_json + c_bin
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_data)
    return glb_data


# ---------------------------------------------------------------- Engine 1: AI Prompt / Reference Image -> 3D
def _extract_dominant_rgb(pil_rgba) -> list[float] | None:
    """Extract average foreground RGB `[r,g,b,1.0]` normalized to 0..1 from an optional reference photo."""
    import numpy as np

    im = pil_rgba.copy()
    im.thumbnail((96, 96))
    arr = np.asarray(im, dtype=np.float32) / 255.0
    alpha = arr[..., 3]
    # Reject near-white/near-transparent studio borders when estimating item tone
    rgb = arr[..., :3]
    border = np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]], axis=0)
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(rgb - bg[None, None, :], axis=2)
    mask = (alpha > 0.5) & (dist > 0.12)
    if int(mask.sum()) < 24:
        h, w = rgb.shape[:2]
        mask = np.zeros((h, w), dtype=bool)
        mask[h // 4 : (3 * h) // 4, w // 4 : (3 * w) // 4] = True
    mean = rgb[mask].mean(axis=0)
    return [float(mean[0]), float(mean[1]), float(mean[2]), 1.0]


def _pick_materials_from_prompt(prompt_l: str, ref_rgb: list[float] | None) -> tuple[str, str, str, dict]:
    """Choose `(frame_mat, body_mat, accent_mat, mat_defs)` from Vietnamese/English prompt + reference color."""
    mat_defs = {k: (list(v[0]), v[1], v[2]) for k, v in _MATERIALS.items()}

    frame = "oak"
    if any(k in prompt_l for k in ("óc chó", "walnut", "nâu trầm", "gỗ tối")):
        frame = "walnut"
    elif any(k in prompt_l for k in ("sắt", "thép", "kim loại", "iron", "steel", "metal", "khung đen", "chân đen")):
        frame = "dark_metal"
    elif any(k in prompt_l for k in ("inox", "chrome", "mạ bạc")):
        frame = "chrome"
    elif any(k in prompt_l for k in ("đồng", "mạ vàng", "brass", "gold")):
        frame = "brass"

    body = "fabric_cream"
    if any(k in prompt_l for k in ("da bò", "bọc da", "leather", "cognac")):
        body = "leather_cognac"
    elif any(k in prompt_l for k in ("xanh rêu", "xanh lá", "olive", "sage", "rêu")):
        body = "fabric_sage"
    elif any(k in prompt_l for k in ("xanh dương", "navy", "xanh đậm", "blue")):
        body = "fabric_navy"
    elif any(k in prompt_l for k in ("xám", "ghi", "grey", "gray", "than", "charcoal")):
        body = "fabric_charcoal"
    elif any(k in prompt_l for k in ("be", "taupe", "nâu nhạt")):
        body = "fabric_taupe"
    elif any(k in prompt_l for k in ("đá", "marble", "cẩm thạch", "granite", "stone")):
        body = "stone_marble"
    elif any(k in prompt_l for k in ("gốm", "sứ", "ceramic", "trắng")):
        body = "ceramic"
    elif any(k in prompt_l for k in ("kính", "thủy tinh", "glass")):
        body = "smoked_glass"
    elif any(k in prompt_l for k in ("gỗ sồi", "oak")):
        body = "oak"
    elif any(k in prompt_l for k in ("óc chó", "walnut")):
        body = "walnut"

    if ref_rgb is not None:
        mat_defs["custom_primary"] = (ref_rgb, 0.04, 0.62)
        body = "custom_primary"

    accent = "brass" if frame in ("walnut", "dark_metal") else "fabric_sage"
    return frame, body, accent, mat_defs


def _detect_archetype(prompt_l: str, category: str) -> str:
    rules = (
        ("sofa", ("sofa", "salon", "đi văng", "couch", "loveseat", "ghế băng")),
        ("armchair", ("armchair", "ghế bành", "ghế thư giãn", "lounge chair", "ghế đơn")),
        ("chair", ("ghế ăn", "ghế làm việc", "ghế xoay", "ghế đẩu", "ghế", "chair", "stool")),
        ("coffee_table", ("bàn trà", "bàn cà phê", "coffee table", "bàn sofa", "bàn phụ", "side table")),
        ("table", ("bàn ăn", "bàn làm việc", "bàn học", "bàn họp", "bàn", "desk", "table", "dining")),
        ("bed", ("giường", "bed")),
        ("wardrobe", ("tủ quần áo", "tủ áo", "wardrobe", "closet")),
        ("tv_cabinet", ("kệ tivi", "kệ tv", "tủ tivi", "tủ tv", "tv stand", "console", "sideboard")),
        ("bookshelf", ("kệ sách", "giá sách", "tủ sách", "kệ trang trí", "bookshelf", "shelving")),
        ("cabinet", ("tủ đầu giường", "tủ bếp", "tủ giày", "ngăn kéo", "tủ", "cabinet", "nightstand", "drawer")),
        ("lamp", ("đèn cây", "đèn bàn", "đèn thả", "đèn chùm", "đèn ngủ", "đèn", "lamp", "pendant", "chandelier")),
        ("vase", ("bình hoa", "lọ hoa", "bình gốm", "chậu gốm", "vase")),
        ("plant", ("cây xanh", "chậu cây", "cây cảnh", "cây", "plant")),
        ("bathtub", ("bồn tắm", "bathtub", "tub")),
    )
    for kind, words in rules:
        if any(w in prompt_l for w in words):
            return kind
    cat_map = {"seating": "armchair", "table": "coffee_table", "storage": "cabinet", "lighting": "lamp", "decor": "plant", "sanitary": "bathtub"}
    return cat_map.get(category, "generic_object")


def _try_llm_recipe(prompt: str, size_mm: list[float], ref_rgb: list[float] | None, cfg: dict | None) -> list[dict] | None:
    """Optional fast JSON 3D-part layout via configured gateway/OpenAI endpoint (strictly schema-checked, <= 8s).
    Returns `None` when not configured or unavailable so deterministic semantic AI works seamlessly offline."""
    mg = (cfg or {}).get("model_gen") or {}
    endpoint = str(mg.get("llm_url") or os.environ.get("CADFABRIC_MODELGEN_LLM_URL") or "").strip()
    if not endpoint:
        return None
    api_key = str(mg.get("llm_key") or os.environ.get("CADFABRIC_MODELGEN_LLM_KEY") or "").strip()
    model = str(mg.get("llm_model") or "qwen2.5-coder")
    w_m, d_m, h_m = [round(v / 1000.0, 3) for v in size_mm]
    sys_msg = (
        "Output ONLY a JSON array of 3D sub-parts fitting within bottom-center Y-up box "
        f"X in [-{w_m/2:.3f},{w_m/2:.3f}], Y in [0,{h_m:.3f}], Z in [-{d_m/2:.3f},{d_m/2:.3f}] (front -Z). "
        "Each element: {\"shape\":\"box|cyl|ellipsoid\",\"mat\":\"oak|walnut|fabric_cream|fabric_taupe|"
        "fabric_charcoal|leather_cognac|stone_marble|dark_metal|chrome|brass|ceramic|smoked_glass|foliage|"
        "custom_primary\",\"cx\":0,\"y0\":0,\"cz\":0,\"sx\":0.2,\"sy\":0.2,\"sz\":0.2}."
    )
    req_body = json.dumps({
        "model": model,
        "temperature": 0.2,
        "max_tokens": 900,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": f"Furniture prompt: {prompt}. Ref RGB={ref_rgb}"},
        ],
    }).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(endpoint, data=req_body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        txt = ((payload.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        m = re.search(r"\[[\s\S]*\]", txt)
        if not m:
            return None
        arr = json.loads(m.group(0))
        if not isinstance(arr, list) or not arr:
            return None
        valid = []
        for item in arr[:48]:
            if not isinstance(item, dict):
                continue
            sh = str(item.get("shape") or "box")
            mat = str(item.get("mat") or "oak")
            if mat not in _MATERIALS:
                mat = "oak"
            sx, sy, sz = float(item.get("sx", 0.1)), float(item.get("sy", 0.1)), float(item.get("sz", 0.1))
            cx, y0, cz = float(item.get("cx", 0.0)), float(item.get("y0", 0.0)), float(item.get("cz", 0.0))
            if sx > 0 and sy > 0 and sz > 0:
                valid.append({"shape": sh, "mat": mat, "cx": cx, "y0": y0, "cz": cz, "sx": sx, "sy": sy, "sz": sz})
        return valid if len(valid) >= 2 else None
    except Exception:  # noqa: BLE001
        return None


def _build_archetype_parts(kind: str, W: float, D: float, H: float, frame: str, body: str, accent: str, mount_type: str) -> dict:
    parts: dict = {}
    if kind == "sofa":
        leg_h = min(0.16, H * 0.20)
        seat_y = leg_h + 0.08
        for lx in (-W * 0.45, 0.0, W * 0.45):
            for lz in (-D * 0.40, D * 0.40):
                _add_frustum(parts, frame, lx, 0.0, lz, 0.018, 0.028, leg_h, 12)
        _add_box(parts, frame, 0.0, leg_h, 0.0, W * 0.96, 0.08, D * 0.92)
        n_seats = 3 if W >= 1.75 else (2 if W >= 1.15 else 1)
        sw = (W * 0.84) / n_seats
        for i in range(n_seats):
            cx = -W * 0.42 + sw * (i + 0.5)
            _add_box(parts, body, cx, seat_y, -D * 0.04, sw * 0.96, 0.18, D * 0.74)
            _add_box(parts, body, cx, seat_y + 0.18, D * 0.28, sw * 0.92, max(0.22, H - seat_y - 0.20), D * 0.20)
        _add_box(parts, body, 0.0, leg_h + 0.06, D * 0.40, W * 0.98, H - leg_h - 0.06, D * 0.14)
        for sx in (-W * 0.455, W * 0.455):
            _add_box(parts, body, sx, leg_h + 0.08, 0.0, W * 0.09, H * 0.48, D * 0.90)
        _add_ellipsoid(parts, accent, -W * 0.32, seat_y + 0.28, D * 0.10, 0.14, 0.15, 0.06)
        _add_ellipsoid(parts, accent, W * 0.32, seat_y + 0.28, D * 0.10, 0.14, 0.15, 0.06)
    elif kind == "armchair":
        leg_h = min(0.24, H * 0.28)
        for lx in (-W * 0.40, W * 0.40):
            for lz in (-D * 0.38, D * 0.36):
                _add_frustum(parts, frame, lx, 0.0, lz, 0.018, 0.028, leg_h, 12)
        _add_box(parts, frame, 0.0, leg_h, 0.0, W * 0.88, 0.06, D * 0.84)
        _add_box(parts, body, 0.0, leg_h + 0.06, -0.03, W * 0.78, 0.16, D * 0.70)
        _add_box(parts, frame, 0.0, leg_h + 0.06, D * 0.37, W * 0.88, H - leg_h - 0.08, 0.05)
        _add_box(parts, body, 0.0, leg_h + 0.20, D * 0.27, W * 0.76, H - leg_h - 0.22, 0.14)
        for sx in (-W * 0.43, W * 0.43):
            _add_box(parts, frame, sx, leg_h + 0.05, 0.0, 0.055, H * 0.38, D * 0.76)
        _add_ellipsoid(parts, accent, 0.0, leg_h + 0.30, D * 0.12, W * 0.24, 0.13, 0.055)
    elif kind == "chair":
        sh = min(0.46, H * 0.54)
        for lx in (-W * 0.42, W * 0.42):
            for lz in (-D * 0.42, D * 0.42):
                _add_frustum(parts, frame, lx, 0.0, lz, 0.014, 0.022, sh - 0.03, 12)
        _add_box(parts, frame, 0.0, sh - 0.05, 0.0, W * 0.90, 0.03, D * 0.88)
        _add_box(parts, body, 0.0, sh - 0.02, -0.01, W * 0.92, 0.045, D * 0.88)
        for sx in (-W * 0.40, W * 0.40):
            _add_box(parts, frame, sx, sh, D * 0.41, 0.035, H - sh, 0.035)
        _add_box(parts, body, 0.0, sh + (H - sh) * 0.32, D * 0.39, W * 0.86, (H - sh) * 0.62, 0.04)
    elif kind == "coffee_table":
        for lx in (-W * 0.40, W * 0.40):
            for lz in (-D * 0.38, D * 0.38):
                _add_frustum(parts, frame, lx, 0.0, lz, 0.016, 0.024, H - 0.04, 14)
        _add_box(parts, frame, 0.0, H * 0.28, 0.0, W * 0.86, 0.022, D * 0.82)
        _add_box(parts, body, 0.0, H - 0.04, 0.0, W, 0.04, D)
    elif kind == "table":
        top_t = min(0.05, H * 0.08)
        for lx in (-W * 0.44, W * 0.44):
            for lz in (-D * 0.42, D * 0.42):
                _add_box(parts, frame, lx, 0.0, lz, 0.045, H - top_t, 0.045)
        _add_box(parts, frame, 0.0, H - top_t - 0.05, 0.0, W * 0.90, 0.05, D * 0.86)
        _add_box(parts, body if body != "fabric_cream" else frame, 0.0, H - top_t, 0.0, W, top_t, D)
    elif kind == "bed":
        _add_box(parts, frame, 0.0, 0.0, 0.02, W * 0.94, 0.14, D * 0.92)
        _add_box(parts, frame, 0.0, 0.14, 0.02, W * 0.98, 0.16, D * 0.94)
        _add_box(parts, frame, 0.0, 0.14, D * 0.46, W, H - 0.14, 0.08)
        _add_box(parts, body, 0.0, 0.30, -0.02, W * 0.90, 0.22, D * 0.84)
        _add_box(parts, accent, 0.0, 0.31, -D * 0.14, W * 0.92, 0.23, D * 0.54)
        for sx in (-W * 0.22, W * 0.22):
            _add_ellipsoid(parts, "fabric_cream", sx, 0.56, D * 0.26, 0.24, 0.07, 0.16)
    elif kind in ("wardrobe", "tv_cabinet", "bookshelf", "cabinet"):
        leg_h = 0.0 if kind == "wardrobe" else min(0.16, H * 0.18)
        if leg_h > 0:
            for lx in (-W * 0.42, W * 0.42):
                for lz in (-D * 0.38, D * 0.38):
                    _add_frustum(parts, frame, lx, 0.0, lz, 0.015, 0.024, leg_h, 12)
        if kind == "bookshelf":
            _add_box(parts, frame, -W * 0.48, leg_h, 0.0, 0.035, H - leg_h, D)
            _add_box(parts, frame, W * 0.48, leg_h, 0.0, 0.035, H - leg_h, D)
            _add_box(parts, frame, 0.0, leg_h, D * 0.47, W * 0.96, H - leg_h, 0.02)
            rows = 4 if H > 1.3 else 3
            for i in range(rows + 1):
                sy = leg_h + (H - leg_h - 0.03) * (i / rows)
                _add_box(parts, frame, 0.0, sy, 0.0, W * 0.96, 0.03, D * 0.96)
                if i < rows:
                    _add_box(parts, accent, -W * 0.22 + i * 0.06, sy + 0.03, 0.0, 0.16, min(0.22, (H - leg_h) / rows * 0.65), D * 0.62)
        else:
            _add_box(parts, frame, 0.0, leg_h, 0.02, W, H - leg_h - 0.03, D * 0.96)
            _add_box(parts, body if body in ("stone_marble", "oak", "walnut") else frame, 0.0, H - 0.03, 0.0, W, 0.03, D)
            cols = max(2, min(4, int(round(W / 0.55))))
            dw = (W - 0.04) / cols
            for i in range(cols):
                bx = -W * 0.5 + 0.02 + dw * (i + 0.5)
                _add_box(parts, body if kind == "wardrobe" else frame, bx, leg_h + 0.03, -D * 0.48, dw - 0.018, H - leg_h - 0.09, 0.022)
                _add_box(parts, accent, bx + dw * 0.28, leg_h + (H - leg_h) * 0.5, -D * 0.50, 0.018, min(0.16, H * 0.14), 0.02)
    elif kind == "lamp":
        r = min(W, D) * 0.48
        if mount_type == "ceiling_hang":
            _add_frustum(parts, frame, 0.0, H - 0.04, 0.0, r * 0.35, r * 0.35, 0.04, 18)
            _add_frustum(parts, frame, 0.0, H * 0.36, 0.0, 0.012, 0.012, H * 0.60, 12)
            _add_frustum(parts, body, 0.0, 0.0, 0.0, r, r * 0.55, H * 0.38, 22)
            _add_ellipsoid(parts, "lamp_glow", 0.0, H * 0.14, 0.0, r * 0.25, r * 0.25, r * 0.25)
        else:
            _add_frustum(parts, frame, 0.0, 0.0, 0.0, r * 0.65, r * 0.60, 0.035, 20)
            _add_frustum(parts, frame, 0.0, 0.035, 0.0, 0.016, 0.014, H * 0.72, 12)
            _add_frustum(parts, body, 0.0, H * 0.70, 0.0, r, r * 0.76, H * 0.30, 22)
            _add_ellipsoid(parts, "lamp_glow", 0.0, H * 0.80, 0.0, r * 0.28, H * 0.08, r * 0.28)
    elif kind == "vase":
        r = min(W, D) * 0.48
        _add_frustum(parts, body, 0.0, 0.0, 0.0, r * 0.58, r, H * 0.42, 22)
        _add_frustum(parts, body, 0.0, H * 0.42, 0.0, r, r * 0.40, H * 0.38, 22)
        _add_frustum(parts, body, 0.0, H * 0.80, 0.0, r * 0.40, r * 0.52, H * 0.20, 22)
    elif kind == "plant":
        r = min(W, D) * 0.34
        pot_h = H * 0.34
        _add_frustum(parts, body if body in ("ceramic", "dark_metal", "custom_primary") else "ceramic", 0.0, 0.0, 0.0, r * 0.70, r, pot_h, 20)
        _add_frustum(parts, "soil", 0.0, pot_h * 0.90, 0.0, r * 0.92, r * 0.92, 0.02, 16)
        _add_frustum(parts, "walnut", 0.0, pot_h, 0.0, 0.025, 0.016, H * 0.44, 10)
        for ox, oy, oz, sc in ((0.0, H * 0.76, 0.0, 1.0), (-r * 0.55, H * 0.62, r * 0.35, 0.76), (r * 0.55, H * 0.66, -r * 0.30, 0.78), (0.0, H * 0.56, r * 0.52, 0.70)):
            _add_ellipsoid(parts, "foliage", ox, oy, oz, min(W, D) * 0.28 * sc, H * 0.18 * sc, min(W, D) * 0.28 * sc)
    elif kind == "bathtub":
        _add_frustum(parts, "ceramic", 0.0, 0.0, 0.0, min(W, D) * 0.42, min(W, D) * 0.49, H * 0.92, 24)
        _add_box(parts, "ceramic", 0.0, 0.04, 0.0, W * 0.94, H * 0.86, D * 0.88)
        _add_frustum(parts, "chrome", W * 0.42, H * 0.88, 0.0, 0.022, 0.018, 0.14, 12)
    else:  # sculpted architectural centerpiece object
        r = min(W, D) * 0.46
        _add_frustum(parts, frame, 0.0, 0.0, 0.0, r, r * 0.90, H * 0.18, 20)
        _add_box(parts, body, 0.0, H * 0.18, 0.0, W * 0.78, H * 0.52, D * 0.78)
        _add_ellipsoid(parts, accent, 0.0, H * 0.84, 0.0, W * 0.32, H * 0.16, D * 0.32)
    return parts


def generate_ai_glb(prompt: str, size_mm: list[float], category: str, mount_type: str, out_path: Path,
                    ref_image_b64: str = "", cfg: dict | None = None) -> dict:
    """Create a multi-part PBR `.glb` from a text prompt (and optional reference image) with exact `[W, D, H]` bounds."""
    w_m, d_m, h_m = [float(v) / 1000.0 for v in size_mm[:3]]
    ref_rgb = _extract_dominant_rgb(_decode_image_b64(ref_image_b64)) if ref_image_b64.strip() else None
    p_low = (prompt or "").strip().lower()
    frame, body, accent, mat_defs = _pick_materials_from_prompt(p_low, ref_rgb)
    llm_parts = _try_llm_recipe(prompt, size_mm, ref_rgb, cfg)

    parts: dict = {}
    used_llm = False
    if llm_parts:
        for spec in llm_parts:
            sh = spec["shape"]
            mat = spec["mat"]
            if sh == "cyl":
                _add_frustum(parts, mat, spec["cx"], spec["y0"], spec["cz"], spec["sx"] * 0.5, spec["sx"] * 0.5, spec["sy"])
            elif sh == "ellipsoid":
                _add_ellipsoid(parts, mat, spec["cx"], spec["y0"] + spec["sy"] * 0.5, spec["cz"], spec["sx"] * 0.5, spec["sy"] * 0.5, spec["sz"] * 0.5)
            else:
                _add_box(parts, mat, spec["cx"], spec["y0"], spec["cz"], spec["sx"], spec["sy"], spec["sz"])
        used_llm = True
    else:
        archetype = _detect_archetype(p_low, category)
        parts = _build_archetype_parts(archetype, w_m, d_m, h_m, frame, body, accent, mount_type)

    _normalize_parts_bbox(parts, w_m, d_m, h_m)
    _write_glb(parts, mat_defs, "ai_generated_object", out_path)
    return {"mode": "llm_recipe" if used_llm else "ai_semantic", "ref_rgb_used": ref_rgb is not None}


# ---------------------------------------------------------------- Engine 2: Built-in Open-Source Multi-View Visual Hull
def _extract_silhouette(pil_rgba, grid_n: int = 36):
    """Segment foreground object from an angle photo and return `(cropped_rgb_256, fg_mask_grid_n)`."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    work = pil_rgba.copy()
    work.thumbnail((256, 256), Image.Resampling.BILINEAR)
    arr = np.asarray(work, dtype=np.uint8)
    h, w = arr.shape[:2]
    alpha = arr[..., 3]
    border_alpha = float(np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]]).mean())

    if border_alpha < 215.0:
        fg = alpha > 120
    else:
        rgb = arr[..., :3].astype(np.float32)
        border_px = np.concatenate([rgb[0:2, :].reshape(-1, 3), rgb[-2:, :].reshape(-1, 3),
                                    rgb[:, 0:2].reshape(-1, 3), rgb[:, -2:].reshape(-1, 3)], axis=0)
        bg_med = np.median(border_px, axis=0)
        bg_mad = float(np.median(np.linalg.norm(border_px - bg_med[None, :], axis=1)))
        thresh = max(24.0, min(65.0, bg_mad * 2.8 + 20.0))
        dist = np.linalg.norm(rgb - bg_med[None, None, :], axis=2)
        bg_cand = dist <= thresh
        lbl, _ = ndimage.label(bg_cand)
        edge_ids = set(lbl[0, :].tolist()) | set(lbl[-1, :].tolist()) | set(lbl[:, 0].tolist()) | set(lbl[:, -1].tolist())
        edge_ids.discard(0)
        bg_mask = np.isin(lbl, list(edge_ids))
        fg = ~bg_mask

    fg = ndimage.binary_fill_holes(fg)
    fg = ndimage.binary_closing(fg, structure=np.ones((3, 3), dtype=bool))
    if int(fg.sum()) < max(16, int(0.015 * h * w)):
        # Safe central foreground fallback for textureless/full-bleed photos
        yy, xx = np.ogrid[:h, :w]
        cy, cx = h * 0.5, w * 0.5
        fg = ((xx - cx) / max(1.0, w * 0.42)) ** 2 + ((yy - cy) / max(1.0, h * 0.42)) ** 2 <= 1.0

    ys, xs = np.where(fg)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop_rgba = Image.fromarray(arr[y0:y1, x0:x1], mode="RGBA").resize((256, 256), Image.Resampling.BILINEAR)
    mask_u8 = (fg[y0:y1, x0:x1].astype(np.uint8) * 255)
    mask_grid = np.asarray(Image.fromarray(mask_u8, mode="L").resize((grid_n, grid_n), Image.Resampling.BILINEAR), dtype=np.uint8) > 100
    return crop_rgba.convert("RGB"), mask_grid


def _carve_visual_hull(masks: dict[str, Any], n: int = 36):
    """Carve `n×n×n` boolean voxel grid (`ix=width`, `iy=depth [-Z..+Z]`, `iz=height [0..H]`)."""
    import numpy as np
    from scipy import ndimage

    vol = np.ones((n, n, n), dtype=bool)
    # Photo row 0 is top -> flipud so row 0 maps to bottom iz=0
    if "front" in masks:
        f = np.flipud(masks["front"]).T  # [ix, iz]
        vol &= f[:, None, :]
    if "back" in masks:
        b = np.flipud(np.fliplr(masks["back"])).T  # back reversed horizontally relative to front
        vol &= b[:, None, :]

    has_depth_view = any(k in masks for k in ("left", "right", "top"))
    if "left" in masks:
        lf = np.flipud(masks["left"]).T  # [iy, iz], front -Z at left col
        vol &= lf[None, :, :]
    if "right" in masks:
        rt = np.flipud(np.fliplr(masks["right"])).T  # right mirrors horizontal axis
        vol &= rt[None, :, :]
    if "top" in masks:
        tp = masks["top"].T  # [ix, iy]
        vol &= tp[:, :, None]

    if not has_depth_view and "front" in masks:
        # Single-view / front+back smooth sculpted 3D profile from Euclidean distance transform
        f_2d = np.flipud(masks["front"]).T
        edt = ndimage.distance_transform_edt(f_2d)
        mx = float(edt.max()) or 1.0
        half_d = np.sqrt(edt / mx) * (n * 0.46)
        iy_c = np.abs(np.arange(n, dtype=np.float32) - (n - 1) * 0.5)
        vol &= (iy_c[None, :, None] <= half_d[:, None, :])

    note = ""
    if int(vol.sum()) < 8 and "front" in masks:
        # Misaligned multi-view photos left empty intersection: keep front+silhouette core safely
        f = np.flipud(masks["front"]).T
        vol = np.repeat(f[:, None, :], n, axis=1)
        iy_c = np.abs(np.arange(n, dtype=np.float32) - (n - 1) * 0.5)
        vol &= (iy_c[None, :, None] <= (n * 0.38))
        note = "các góc chụp lệch tâm nhiều nên đã giữ khối chính từ mặt trước"
    return vol, note


def _voxel_hull_to_smoothed_mesh(vol, w_m: float, d_m: float, h_m: float) -> tuple[list, list, list]:
    """Extract outward boundary quads of voxel grid, Laplacian-smooth shared vertices, then decouple into
    `(tris_pos, tris_nrm, tris_face_dir)` scaled cleanly to exact `[W, H, D]` bottom-centered."""
    import numpy as np

    nx, ny, nz = vol.shape
    vmap: dict[tuple[int, int, int], int] = {}
    verts: list[list[float]] = []
    quads: list[tuple[tuple[int, int, int, int], str]] = []

    def vid(ix: int, iy: int, iz: int) -> int:
        k = (ix, iy, iz)
        idx = vmap.get(k)
        if idx is None:
            idx = len(verts)
            vmap[k] = idx
            verts.append([float(ix), float(iz), float(iy)])  # map voxel (ix, iz, iy) -> glTF (X, Y, Z)
        return idx

    # Neighbors: (dx, dy, dz, corner offsets matching CCW outward winding, quadrant tag)
    dirs = [
        (-1, 0, 0, ((0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)), "side"),
        (1, 0, 0, ((1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0)), "side"),
        (0, -1, 0, ((0, 0, 0), (0, 0, 1), (1, 0, 1), (1, 0, 0)), "front"),
        (0, 1, 0, ((0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)), "back"),
        (0, 0, -1, ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), "top"),
        (0, 0, 1, ((0, 0, 1), (0, 1, 1), (1, 1, 1), (1, 0, 1)), "top"),
    ]
    occ = np.argwhere(vol)
    for ix, iy, iz in occ:
        ix_i, iy_i, iz_i = int(ix), int(iy), int(iz)
        for dx, dy, dz, corners, tag in dirs:
            nx_i, ny_i, nz_i = ix_i + dx, iy_i + dy, iz_i + dz
            inside = 0 <= nx_i < nx and 0 <= ny_i < ny and 0 <= nz_i < nz and bool(vol[nx_i, ny_i, nz_i])
            if not inside:
                q = tuple(vid(ix_i + cx, iy_i + cy, iz_i + cz) for (cx, cy, cz) in corners)
                quads.append((q, tag))

    # Build vertex adjacency & run 2 Laplacian smoothing passes to turn voxel steps into smooth curves
    adj: list[set[int]] = [set() for _ in verts]
    for q, _ in quads:
        for k in range(4):
            a, b = q[k], q[(k + 1) % 4]
            adj[a].add(b)
            adj[b].add(a)

    arr = np.array(verts, dtype=np.float32)
    for _ in range(2):
        nxt = arr.copy()
        for i, nbrs in enumerate(adj):
            if nbrs:
                mean = arr[list(nbrs)].mean(axis=0)
                nxt[i] = arr[i] + 0.36 * (mean - arr[i])
        arr = nxt

    # Scale to exact bottom-centered [W, H, D]
    mn = arr.min(axis=0)
    mx = arr.max(axis=0)
    cx = (mn[0] + mx[0]) * 0.5
    cz = (mn[2] + mx[2]) * 0.5
    arr[:, 0] = (arr[:, 0] - cx) * (w_m / max(1e-5, mx[0] - mn[0]))
    arr[:, 1] = (arr[:, 1] - mn[1]) * (h_m / max(1e-5, mx[1] - mn[1]))
    arr[:, 2] = (arr[:, 2] - cz) * (d_m / max(1e-5, mx[2] - mn[2]))

    # Emit smooth/flat triangle soup with planar UV tags
    out_tris: list[tuple[tuple, tuple, tuple, str]] = []
    for (a, b, c, d), tag in quads:
        va, vb, vc, vd = tuple(map(float, arr[a])), tuple(map(float, arr[b])), tuple(map(float, arr[c])), tuple(map(float, arr[d]))
        out_tris.append((va, vb, vc, tag))
        out_tris.append((va, vc, vd, tag))
    return out_tris, arr, quads


def generate_multiview_hull_glb(images_b64: dict[str, str], size_mm: list[float], out_path: Path) -> dict:
    """Reconstruct a textured 3D `.glb` from 1–4+ angle photos using silhouette segmentation + Visual Hull carving."""
    from PIL import Image

    if not images_b64.get("front"):
        raise ValueError("cần ít nhất 1 ảnh góc Mặt trước (front)")

    decoded = {k: _decode_image_b64(v) for k, v in images_b64.items() if isinstance(v, str) and v.strip()}
    grid_n = 36
    crops: dict[str, Any] = {}
    masks: dict[str, Any] = {}
    for k, rgba in decoded.items():
        c_rgb, m_grid = _extract_silhouette(rgba, grid_n=grid_n)
        crops[k] = c_rgb
        masks[k] = m_grid

    vol, note = _carve_visual_hull(masks, n=grid_n)
    w_m, d_m, h_m = [float(v) / 1000.0 for v in size_mm[:3]]
    tris, _, _ = _voxel_hull_to_smoothed_mesh(vol, w_m, d_m, h_m)

    # Pack 2×2 512×512 PNG texture atlas: Q0=front, Q1=back, Q2=side, Q3=top
    atlas = Image.new("RGB", (512, 512), (220, 220, 220))
    front_tile = crops["front"]
    back_tile = crops.get("back") or front_tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    side_tile = crops.get("left") or crops.get("right") or front_tile
    top_tile = crops.get("top") or front_tile
    atlas.paste(front_tile, (0, 0))
    atlas.paste(back_tile, (256, 0))
    atlas.paste(side_tile, (0, 256))
    atlas.paste(top_tile, (256, 256))
    png_buf = io.BytesIO()
    atlas.save(png_buf, format="PNG")

    hw = max(1e-5, w_m * 0.5)
    hd = max(1e-5, d_m * 0.5)
    hh = max(1e-5, h_m)
    # Tile UV rectangles (v=0 is TOP of PNG because glTF TEXCOORD_0 uses flipY=false)
    tiles = {
        "front": (0.015, 0.485, 0.015, 0.485),
        "back": (0.515, 0.985, 0.015, 0.485),
        "side": (0.015, 0.485, 0.515, 0.985),
        "top": (0.515, 0.985, 0.515, 0.985),
    }

    def _uv_for(pt: tuple[float, float, float], tag: str) -> tuple[float, float]:
        x, y, z = pt
        u0, u1, v0, v1 = tiles[tag]
        if tag == "front":
            tu = (x + hw) / (2.0 * hw)
            tv = 1.0 - (y / hh)
        elif tag == "back":
            tu = 1.0 - ((x + hw) / (2.0 * hw))
            tv = 1.0 - (y / hh)
        elif tag == "side":
            tu = (z + hd) / (2.0 * hd)
            tv = 1.0 - (y / hh)
        else:  # top / bottom
            tu = (x + hw) / (2.0 * hw)
            tv = (z + hd) / (2.0 * hd)
        tu = max(0.0, min(1.0, tu))
        tv = max(0.0, min(1.0, tv))
        return (u0 + tu * (u1 - u0), v0 + tv * (v1 - v0))

    pos, nrm, uv, idx = [], [], [], []
    for va, vb, vc, tag in tris:
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        vx, vy, vz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        n = (nx / nl, ny / nl, nz / nl)
        base = len(pos)
        for p in (va, vb, vc):
            pos.append(p)
            nrm.append(n)
            uv.append(_uv_for(p, tag))
        idx.extend([base, base + 1, base + 2])

    parts = {"photo_atlas": {"pos": pos, "nrm": nrm, "uv": uv, "idx": idx, "textured": True}}
    mat_defs = {"photo_atlas": ([1.0, 1.0, 1.0, 1.0], 0.04, 0.72)}
    _write_glb(parts, mat_defs, "multiview_reconstructed_object", out_path, png_bytes=png_buf.getvalue())
    return {"views_used": sorted(decoded.keys()), "triangles": len(idx) // 3, "note": note}


# ---------------------------------------------------------------- Engine 3: External GitHub Open-Source Runners
def _run_external_engine(engine_id: str, images_b64: dict[str, str], size_mm: list[float], out_dir: Path, cfg: dict | None) -> Path:
    """Invoke a configured local CLI/HTTP open-source 3D generator (Hunyuan3D-2mv / TripoSR / InstantMesh)."""
    ext = _resolve_external_engine(engine_id, cfg)
    spec = ENGINE_SPECS[engine_id]
    if not ext or ext["kind"] not in ("http", "cmd", "repo_cli"):
        raise ValueError(
            f"Mã nguồn mở {spec['label']} chưa được cài đặt hoặc cấu hình trên máy này. "
            f"Bạn có thể chọn ngay 'Dựng 3D từ ảnh nhiều góc (Mã nguồn mở tích hợp — Offline)' để chạy luôn, "
            f"hoặc cài từ {spec['repo_url']}."
        )
    if not images_b64.get("front"):
        raise ValueError("cần ít nhất 1 ảnh góc Mặt trước (front)")

    # Validate & decode photos to clean PNGs first
    view_paths: dict[str, Path] = {}
    views_clean_b64: dict[str, str] = {}
    for k, v in images_b64.items():
        if not isinstance(v, str) or not v.strip():
            continue
        im = _decode_image_b64(v)
        p = out_dir / f"{k}.png"
        im.save(p, format="PNG")
        view_paths[k] = p
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        views_clean_b64[k] = base64.b64encode(buf.getvalue()).decode("ascii")

    decoded_views = {}
    for k, p in view_paths.items():
        try:
            decoded_views[k] = _decode_image_b64(views_clean_b64[k])
        except Exception:  # noqa: BLE001
            pass
    raw_front = decoded_views.get("front") or _decode_image_b64(images_b64["front"])

    def _finish_glb(path: Path) -> Path:
        if path.suffix.lower() != ".glb":
            return path
        if engine_id == "triposr":
            yup = out_dir / "triposr_yup.glb"
            zup_glb_to_yup(path, yup)
            path = yup
        textured = path.with_name(path.stem + "_textured.glb")
        try:
            if bake_multiview_uv_texture_to_glb(path, textured, decoded_views or {"front": raw_front}):
                return textured
        except Exception:  # noqa: BLE001
            pass
        colored = path.with_name(path.stem + "_colored.glb")
        try:
            if project_photo_colors_to_glb(path, colored, raw_front):
                return colored
        except Exception:  # noqa: BLE001
            pass
        return path

    out_glb = out_dir / f"{engine_id}_out.glb"
    if ext["kind"] == "http":
        req_url = ext["url"].rstrip("/")
        parsed = urllib.parse.urlparse(req_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("URL máy chủ mã nguồn mở không hợp lệ")
        payload = json.dumps({"engine": engine_id, "views": views_clean_b64, "size_mm": size_mm}).encode("utf-8")
        req = urllib.request.Request(req_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=240) as resp:
                raw = resp.read()
        except urllib.error.URLError as exc:
            raise RuntimeError(f"không kết nối được máy chủ {engine_id}: {exc}") from exc
        if raw[:4] == b"glTF":
            out_glb.write_bytes(raw)
            return _finish_glb(out_glb)
        try:
            doc = json.loads(raw.decode("utf-8"))
            if doc.get("glb_base64"):
                out_glb.write_bytes(base64.b64decode(doc["glb_base64"]))
                return _finish_glb(out_glb)
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"máy chủ {engine_id} không trả về tệp .glb hợp lệ")

    sub_out = out_dir / "ext_out"
    sub_out.mkdir(parents=True, exist_ok=True)
    if ext["kind"] == "repo_cli":
        argv = [ext["python"], ext["script"], str(view_paths["front"]), "--output-dir", str(sub_out), "--model-save-format", "glb"]
        cwd = ext["dir"]
    else:
        subs = {
            "{front}": str(view_paths.get("front", "")),
            "{back}": str(view_paths.get("back", "")),
            "{left}": str(view_paths.get("left", "")),
            "{right}": str(view_paths.get("right", "")),
            "{top}": str(view_paths.get("top", "")),
            "{out_dir}": str(sub_out),
            "{out_glb}": str(out_glb),
        }
        argv = [subs.get(str(tok), str(tok)) for tok in ext["cmd"]]
        cwd = str(out_dir)

    env = dict(os.environ)
    if ext["kind"] == "repo_cli":                              # weights / temp files stay inside the engine folder (the home partition is small)
        hf = os.path.join(ext["dir"], ".hf")
        if os.path.isdir(hf):
            env.setdefault("HF_HOME", hf)
        tmp = os.path.join(ext["dir"], ".tmp")
        if os.path.isdir(tmp):
            env.setdefault("TMPDIR", tmp)
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=300, check=False, **NOWIN, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"{engine_id} lỗi (rc={proc.returncode}): {(proc.stderr or proc.stdout or '')[-300:]}")
    if out_glb.is_file():
        return _finish_glb(out_glb)
    for cand in sorted(sub_out.rglob("*.glb")) + sorted(sub_out.rglob("*.obj")):
        return _finish_glb(cand)
    raise RuntimeError(f"{engine_id} chạy xong nhưng không xuất tệp .glb/.obj")


def project_photo_colors_to_glb(src: Path, dst: Path, rgba_img) -> bool:
    """Orthographically project segmented front-photo colors onto untextured `.glb` vertex `COLOR_0`.
    Leaves models that already ship `COLOR_0` vertex colors or `baseColorTexture` materials untouched."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    raw = Path(src).read_bytes()
    if raw[:4] != b"glTF" or len(raw) < 20:
        Path(dst).write_bytes(raw)
        return False
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    if jtype != 0x4E4F534A:
        Path(dst).write_bytes(raw)
        return False
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    off = 20 + jlen
    bin_chunk = None
    if off + 8 <= len(raw):
        blen, btype = struct.unpack_from("<II", raw, off)
        if btype == 0x004E4942:
            bin_chunk = bytearray(raw[off + 8:off + 8 + blen])
    if bin_chunk is None:
        Path(dst).write_bytes(raw)
        return False

    mats = doc.get("materials") or []
    prims_to_paint = []
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            if "COLOR_0" in attrs:
                Path(dst).write_bytes(raw)
                return False
            mi = prim.get("material")
            if mi is not None and 0 <= mi < len(mats):
                btex = ((mats[mi].get("pbrMetallicRoughness") or {}).get("baseColorTexture"))
                if btex is not None:
                    Path(dst).write_bytes(raw)
                    return False
            prims_to_paint.append(prim)

    if not prims_to_paint:
        Path(dst).write_bytes(raw)
        return False

    crop_rgb, mask_grid = _extract_silhouette(rgba_img, grid_n=128)
    arr_rgb = np.asarray(crop_rgb, dtype=np.float32)
    fg_256 = np.asarray(
        Image.fromarray(mask_grid.astype(np.uint8) * 255, mode="L").resize((crop_rgb.width, crop_rgb.height), Image.Resampling.NEAREST),
        dtype=np.uint8,
    ) > 127
    if not np.any(fg_256):
        fg_256 = np.ones((crop_rgb.height, crop_rgb.width), dtype=bool)
    nn_idx = ndimage.distance_transform_edt(~fg_256, return_distances=False, return_indices=True)
    sampled_rgb = arr_rgb[nn_idx[0], nn_idx[1]]

    # Overall mesh bounds across all primitives so multi-primitive models align cohesively
    bmin = [1e30, 1e30, 1e30]
    bmax = [-1e30, -1e30, -1e30]
    accessors = doc.setdefault("accessors", [])
    buffer_views = doc.setdefault("bufferViews", [])
    prim_verts = []
    for prim in prims_to_paint:
        acc = accessors[prim["attributes"]["POSITION"]]
        if acc.get("componentType") != 5126 or acc.get("type") != "VEC3":
            continue
        bv = buffer_views[acc["bufferViewIndex"] if "bufferViewIndex" in acc else acc["bufferView"]]
        base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        stride = int(bv.get("byteStride") or 12)
        cnt = int(acc["count"])
        pts = [struct.unpack_from("<3f", bin_chunk, base + i * stride) for i in range(cnt)]
        for x, y, z in pts:
            if x < bmin[0]: bmin[0] = x
            if y < bmin[1]: bmin[1] = y
            if z < bmin[2]: bmin[2] = z
            if x > bmax[0]: bmax[0] = x
            if y > bmax[1]: bmax[1] = y
            if z > bmax[2]: bmax[2] = z
        prim_verts.append((prim, pts))

    if not prim_verts:
        Path(dst).write_bytes(raw)
        return False

    span_x = max(1e-5, bmax[0] - bmin[0])
    span_y = max(1e-5, bmax[1] - bmin[1])
    span_z = max(1e-5, bmax[2] - bmin[2])
    ih, iw = sampled_rgb.shape[:2]

    # Ensure neutral material so baseColorFactor preserves vertex colors accurately
    neutral_mat = {
        "name": "CADFabric_PhotoProjected",
        "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 0.06, "roughnessFactor": 0.64},
        "doubleSided": True,
    }
    mat_idx = len(mats)
    mats.append(neutral_mat)
    doc["materials"] = mats

    for prim, pts in prim_verts:
        while len(bin_chunk) % 4:
            bin_chunk.append(0)
        bv_off = len(bin_chunk)
        col_bytes = bytearray(len(pts) * 12)
        for i, (x, y, z) in enumerate(pts):
            u = min(1.0, max(0.0, (x - bmin[0]) / span_x))
            v = min(1.0, max(0.0, 1.0 - (y - bmin[1]) / span_y))
            px = min(iw - 1, max(0, int(round(u * (iw - 1)))))
            py = min(ih - 1, max(0, int(round(v * (ih - 1)))))
            r, g, b = sampled_rgb[py, px]
            shade = 0.88 + 0.12 * min(1.0, max(0.0, (z - bmin[2]) / span_z))
            lr = min(1.0, max(0.0, (float(r) / 255.0) ** 2.2 * shade))
            lg = min(1.0, max(0.0, (float(g) / 255.0) ** 2.2 * shade))
            lb = min(1.0, max(0.0, (float(b) / 255.0) ** 2.2 * shade))
            struct.pack_into("<3f", col_bytes, i * 12, lr, lg, lb)
        bin_chunk.extend(col_bytes)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": bv_off, "byteLength": len(col_bytes), "target": 34962})
        acc_idx = len(accessors)
        accessors.append({"bufferView": bv_idx, "componentType": 5126, "count": len(pts), "type": "VEC3"})
        prim.setdefault("attributes", {})["COLOR_0"] = acc_idx
        prim["material"] = mat_idx

    while len(bin_chunk) % 4:
        bin_chunk.append(0)
    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(bin_chunk)
    new_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - len(new_json) % 4) % 4)
    total = 12 + 8 + len(new_json) + 8 + len(bin_chunk)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(new_json), 0x4E4F534A) + new_json + struct.pack("<II", len(bin_chunk), 0x004E4942) + bytes(bin_chunk)
    Path(dst).write_bytes(out)
    return True


def _dilate_view_rgb(rgba_img, tile_px: int):
    """Segment foreground object with `_extract_silhouette` and edge-dilate RGB to `tile_px x tile_px`."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    crop_rgb, mask_grid = _extract_silhouette(rgba_img, grid_n=128)
    arr_rgb = np.asarray(crop_rgb, dtype=np.uint8)
    fg = np.asarray(
        Image.fromarray(mask_grid.astype(np.uint8) * 255, mode="L").resize((crop_rgb.width, crop_rgb.height), Image.Resampling.NEAREST),
        dtype=np.uint8,
    ) > 127
    if not np.any(fg):
        fg = np.ones((crop_rgb.height, crop_rgb.width), dtype=bool)
    nn_idx = ndimage.distance_transform_edt(~fg, return_distances=False, return_indices=True)
    dilated = arr_rgb[nn_idx[0], nn_idx[1]]
    return Image.fromarray(dilated, mode="RGB").resize((tile_px, tile_px), Image.Resampling.LANCZOS)


def bake_multiview_uv_texture_to_glb(src: Path, dst: Path, view_images: dict[str, Any], tile_px: int = 512) -> bool:
    """Bake 1–5 segmented angle photos into a 3x2 PBR PNG texture atlas with planar-orthographic UV projection (`TEXCOORD_0`).
    Leaves models that already ship `COLOR_0` or `baseColorTexture` materials untouched and returns `False`."""
    from PIL import Image

    raw = Path(src).read_bytes()
    if raw[:4] != b"glTF" or len(raw) < 20:
        Path(dst).write_bytes(raw)
        return False
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    if jtype != 0x4E4F534A:
        Path(dst).write_bytes(raw)
        return False
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    off = 20 + jlen
    bin_chunk = None
    if off + 8 <= len(raw):
        blen, btype = struct.unpack_from("<II", raw, off)
        if btype == 0x004E4942:
            bin_chunk = bytearray(raw[off + 8:off + 8 + blen])
    if bin_chunk is None:
        Path(dst).write_bytes(raw)
        return False

    mats = doc.get("materials") or []
    prims_to_bake = []
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            mode = int(prim.get("mode", 4))
            attrs = prim.get("attributes") or {}
            if mode != 4 or "POSITION" not in attrs:
                continue
            if "COLOR_0" in attrs:
                Path(dst).write_bytes(raw)
                return False
            mi = prim.get("material")
            if mi is not None and 0 <= mi < len(mats):
                btex = ((mats[mi].get("pbrMetallicRoughness") or {}).get("baseColorTexture"))
                if btex is not None:
                    Path(dst).write_bytes(raw)
                    return False
            prims_to_bake.append(prim)

    if not prims_to_bake:
        Path(dst).write_bytes(raw)
        return False

    front_src = view_images.get("front")
    if front_src is None:
        front_src = next(iter(view_images.values()), None)
    if front_src is None:
        Path(dst).write_bytes(raw)
        return False

    tiles_img = {}
    tiles_img["front"] = _dilate_view_rgb(front_src, tile_px)
    tiles_img["back"] = _dilate_view_rgb(view_images["back"], tile_px) if view_images.get("back") is not None else tiles_img["front"].transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    tiles_img["left"] = _dilate_view_rgb(view_images["left"], tile_px) if view_images.get("left") is not None else (
        _dilate_view_rgb(view_images["right"], tile_px).transpose(Image.Transpose.FLIP_LEFT_RIGHT) if view_images.get("right") is not None else tiles_img["front"]
    )
    tiles_img["right"] = _dilate_view_rgb(view_images["right"], tile_px) if view_images.get("right") is not None else tiles_img["left"].transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    tiles_img["top"] = _dilate_view_rgb(view_images["top"], tile_px) if view_images.get("top") is not None else tiles_img["front"]
    tiles_img["bottom"] = tiles_img["top"]

    atlas = Image.new("RGB", (tile_px * 3, tile_px * 2), (210, 210, 210))
    slots = {
        "front": (0, 0),
        "back": (1, 0),
        "left": (2, 0),
        "right": (0, 1),
        "top": (1, 1),
        "bottom": (2, 1),
    }
    for sname, (gx, gy) in slots.items():
        atlas.paste(tiles_img[sname], (gx * tile_px, gy * tile_px))
    png_buf = io.BytesIO()
    atlas.save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    accessors = doc.setdefault("accessors", [])
    buffer_views = doc.setdefault("bufferViews", [])

    def _read_vec3(acc_idx: int) -> list[tuple[float, float, float]]:
        acc = accessors[acc_idx]
        if acc.get("componentType") != 5126 or acc.get("type") != "VEC3":
            return []
        bv = buffer_views[acc["bufferViewIndex"] if "bufferViewIndex" in acc else acc["bufferView"]]
        base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        stride = int(bv.get("byteStride") or 12)
        cnt = int(acc["count"])
        return [struct.unpack_from("<3f", bin_chunk, base + i * stride) for i in range(cnt)]

    def _read_tri_indices(prim: dict, vcount: int) -> list[tuple[int, int, int]]:
        ii = prim.get("indices")
        if ii is None:
            return [(i, i + 1, i + 2) for i in range(0, vcount - 2, 3)]
        acc = accessors[ii]
        ct = int(acc.get("componentType", 5123))
        bv = buffer_views[acc["bufferViewIndex"] if "bufferViewIndex" in acc else acc["bufferView"]]
        base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        fmt_map = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4)}
        if ct not in fmt_map:
            return []
        code, sz = fmt_map[ct]
        stride = int(bv.get("byteStride") or sz)
        cnt = int(acc["count"])
        flat = [struct.unpack_from("<" + code, bin_chunk, base + i * stride)[0] for i in range(cnt)]
        return [(flat[i], flat[i + 1], flat[i + 2]) for i in range(0, cnt - 2, 3)]

    bmin = [1e30, 1e30, 1e30]
    bmax = [-1e30, -1e30, -1e30]
    prim_data = []
    for prim in prims_to_bake:
        attrs = prim["attributes"]
        pts = _read_vec3(attrs["POSITION"])
        nrms = _read_vec3(attrs["NORMAL"]) if "NORMAL" in attrs else []
        tris = _read_tri_indices(prim, len(pts))
        if not pts or not tris:
            continue
        for x, y, z in pts:
            if x < bmin[0]: bmin[0] = x
            if y < bmin[1]: bmin[1] = y
            if z < bmin[2]: bmin[2] = z
            if x > bmax[0]: bmax[0] = x
            if y > bmax[1]: bmax[1] = y
            if z > bmax[2]: bmax[2] = z
        prim_data.append((prim, pts, nrms, tris))

    if not prim_data:
        Path(dst).write_bytes(raw)
        return False

    span_x = max(1e-5, bmax[0] - bmin[0])
    span_y = max(1e-5, bmax[1] - bmin[1])
    span_z = max(1e-5, bmax[2] - bmin[2])

    pad_u, pad_v = 0.02 / 3.0, 0.02 / 2.0
    uv_boxes = {
        sname: (
            gx / 3.0 + pad_u,
            (gx + 1) / 3.0 - pad_u,
            gy / 2.0 + pad_v,
            (gy + 1) / 2.0 - pad_v,
        )
        for sname, (gx, gy) in slots.items()
    }

    def _proj_uv(pt: tuple[float, float, float], tag: str) -> tuple[float, float]:
        x, y, z = pt
        nx_u = (x - bmin[0]) / span_x
        ny_u = (y - bmin[1]) / span_y
        nz_u = (z - bmin[2]) / span_z
        if tag == "front":
            tu, tv = nx_u, 1.0 - ny_u
        elif tag == "back":
            tu, tv = 1.0 - nx_u, 1.0 - ny_u
        elif tag == "right":
            tu, tv = 1.0 - nz_u, 1.0 - ny_u
        elif tag == "left":
            tu, tv = nz_u, 1.0 - ny_u
        elif tag == "top":
            tu, tv = nx_u, nz_u
        else:
            tu, tv = nx_u, 1.0 - nz_u
        tu = min(1.0, max(0.0, tu))
        tv = min(1.0, max(0.0, tv))
        u0, u1, v0, v1 = uv_boxes[tag]
        return (u0 + tu * (u1 - u0), v0 + tv * (v1 - v0))

    def _append_bv(data: bytes, target: int | None = None) -> int:
        while len(bin_chunk) % 4:
            bin_chunk.append(0)
        bv_off = len(bin_chunk)
        bin_chunk.extend(data)
        bv_obj: dict[str, Any] = {"buffer": 0, "byteOffset": bv_off, "byteLength": len(data)}
        if target is not None:
            bv_obj["target"] = target
        idx = len(buffer_views)
        buffer_views.append(bv_obj)
        return idx

    img_bv = _append_bv(png_bytes)
    images = doc.setdefault("images", [])
    img_idx = len(images)
    images.append({"bufferView": img_bv, "mimeType": "image/png", "name": "CADFabric_MultiView_Atlas"})
    samplers = doc.setdefault("samplers", [])
    smp_idx = len(samplers)
    samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
    textures = doc.setdefault("textures", [])
    tex_idx = len(textures)
    textures.append({"sampler": smp_idx, "source": img_idx})
    mat_idx = len(mats)
    mats.append({
        "name": "CADFabric_MultiView_PBR",
        "pbrMetallicRoughness": {
            "baseColorTexture": {"index": tex_idx},
            "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
            "metallicFactor": 0.05,
            "roughnessFactor": 0.62,
        },
        "doubleSided": True,
    })
    doc["materials"] = mats

    for prim, pts, nrms, tris in prim_data:
        out_pos = bytearray()
        out_nrm = bytearray()
        out_uv = bytearray()
        out_idx = bytearray()
        p_min = [1e30, 1e30, 1e30]
        p_max = [-1e30, -1e30, -1e30]
        v_seq = 0
        for ia, ib, ic in tris:
            pa, pb, pc = pts[ia], pts[ib], pts[ic]
            ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
            vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            fnx, fny, fnz = nx / nl, ny / nl, nz / nl
            if abs(fny) >= max(abs(fnx), abs(fnz)) * 1.15:
                tag = "top" if fny >= 0.0 else "bottom"
            elif abs(fnx) >= abs(fnz):
                tag = "right" if fnx >= 0.0 else "left"
            else:
                tag = "front" if fnz >= 0.0 else "back"
            for vi, pt in ((ia, pa), (ib, pb), (ic, pc)):
                out_pos.extend(struct.pack("<3f", *pt))
                if len(nrms) == len(pts):
                    out_nrm.extend(struct.pack("<3f", *nrms[vi]))
                else:
                    out_nrm.extend(struct.pack("<3f", fnx, fny, fnz))
                u_c, v_c = _proj_uv(pt, tag)
                out_uv.extend(struct.pack("<2f", u_c, v_c))
                for k in range(3):
                    if pt[k] < p_min[k]: p_min[k] = pt[k]
                    if pt[k] > p_max[k]: p_max[k] = pt[k]
            out_idx.extend(struct.pack("<3I", v_seq, v_seq + 1, v_seq + 2))
            v_seq += 3

        pos_bv = _append_bv(bytes(out_pos), 34962)
        nrm_bv = _append_bv(bytes(out_nrm), 34962)
        uv_bv = _append_bv(bytes(out_uv), 34962)
        idx_bv = _append_bv(bytes(out_idx), 34963)

        pos_acc = len(accessors)
        accessors.append({"bufferView": pos_bv, "componentType": 5126, "count": v_seq, "type": "VEC3", "min": p_min, "max": p_max})
        nrm_acc = len(accessors)
        accessors.append({"bufferView": nrm_bv, "componentType": 5126, "count": v_seq, "type": "VEC3"})
        uv_acc = len(accessors)
        accessors.append({"bufferView": uv_bv, "componentType": 5126, "count": v_seq, "type": "VEC2"})
        idx_acc = len(accessors)
        accessors.append({"bufferView": idx_bv, "componentType": 5125, "count": v_seq, "type": "SCALAR"})

        prim["attributes"] = {"POSITION": pos_acc, "NORMAL": nrm_acc, "TEXCOORD_0": uv_acc}
        prim["indices"] = idx_acc
        prim["material"] = mat_idx

    while len(bin_chunk) % 4:
        bin_chunk.append(0)
    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = len(bin_chunk)
    new_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - len(new_json) % 4) % 4)
    total = 12 + 8 + len(new_json) + 8 + len(bin_chunk)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(new_json), 0x4E4F534A) + new_json + struct.pack("<II", len(bin_chunk), 0x004E4942) + bytes(bin_chunk)
    Path(dst).write_bytes(out)
    return True


# ---------------------------------------------------------------- Unified Save-to-Collection Pipeline
def zup_glb_to_yup(src: Path, dst: Path) -> None:
    """TripoSR writes its mesh with Z up; glTF (and the vault / viewer) want Y up. Bake the quarter turn into the vertex data
    ((x, y, z) -> (x, z, -y), normals too) so no reader has to honour a node rotation. Pure Python; a file that is not a GLB with float VEC3 positions is copied unchanged."""
    raw = Path(src).read_bytes()
    if raw[:4] != b"glTF" or len(raw) < 20:
        Path(dst).write_bytes(raw)
        return
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    if jtype != 0x4E4F534A:
        Path(dst).write_bytes(raw)
        return
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    off = 20 + jlen
    bin_chunk = None
    if off + 8 <= len(raw):
        blen, btype = struct.unpack_from("<II", raw, off)
        if btype == 0x004E4942:
            bin_chunk = bytearray(raw[off + 8:off + 8 + blen])
    if bin_chunk is None:
        Path(dst).write_bytes(raw)
        return
    done = set()
    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            for name in ("POSITION", "NORMAL"):
                ai = (prim.get("attributes") or {}).get(name)
                if ai is None or ai in done:
                    continue
                acc = doc["accessors"][ai]
                if acc.get("componentType") != 5126 or acc.get("type") != "VEC3":
                    continue
                bv = doc["bufferViews"][acc["bufferViewIndex"] if "bufferViewIndex" in acc else acc["bufferView"]]
                base = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
                stride = int(bv.get("byteStride") or 12)
                mn = [1e30] * 3
                mx = [-1e30] * 3
                for i in range(int(acc["count"])):
                    o = base + i * stride
                    x, y, z = struct.unpack_from("<3f", bin_chunk, o)
                    nx, ny, nz = x, z, -y
                    struct.pack_into("<3f", bin_chunk, o, nx, ny, nz)
                    for k, v in enumerate((nx, ny, nz)):
                        mn[k] = min(mn[k], v)
                        mx[k] = max(mx[k], v)
                if name == "POSITION":
                    acc["min"], acc["max"] = mn, mx
                done.add(ai)
    new_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - len(new_json) % 4) % 4)
    bin_bytes = bytes(bin_chunk) + b"\x00" * ((4 - len(bin_chunk) % 4) % 4)
    total = 12 + 8 + len(new_json) + 8 + len(bin_bytes)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(new_json), 0x4E4F534A) + new_json + struct.pack("<II", len(bin_bytes), 0x004E4942) + bin_bytes
    Path(dst).write_bytes(out)


def _slug_vi(s: str) -> str:
    tr = str.maketrans("àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđ"
                       "ÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴĐ",
                       "aaaaaaaaaaaaaaaaaeeeeeeeeeeeiiiiiooooooooooooooooouuuuuuuuuuuyyyyyd"
                       "AAAAAAAAAAAAAAAAAEEEEEEEEEEEIIIIIOOOOOOOOOOOOOOOOOUUUUUUUUUUUYYYYYD")
    low = s.translate(tr).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", low).strip("_")
    return slug or "model"


def generate_and_save(params: dict, by: str, cfg: dict | None, project_dir: str = "") -> dict:
    """Validate inputs, generate a 3D `.glb` via AI or Open-Source Multi-View engine, normalize & approve in Vault,
    and register permanently into the Office Collection (`USR-*`)."""
    from . import custom_items
    from .archviz import vault, viewer_glb

    if not str(by or "").strip():
        raise ValueError("cần điền tên người tạo ở đầu trang")
    if not isinstance(params, dict):
        raise ValueError("dữ liệu yêu cầu không hợp lệ")

    engine = str(params.get("engine") or "ai_prompt").strip()
    if engine not in ENGINE_SPECS:
        raise ValueError(f"công cụ tạo mẫu '{engine}' không hợp lệ")

    prompt = str(params.get("prompt") or "").strip()[:500]
    raw_name = str(params.get("name") or "").strip()[:120]
    if not raw_name:
        if prompt:
            raw_name = prompt[:48].strip()
        else:
            raise ValueError("hãy nhập tên mẫu 3D")

    category = re.sub(r"[^a-z0-9_.]+", "_", str(params.get("category") or "furniture").lower()).strip("_.") or "furniture"
    if not re.match(r"^[a-z_]+(\.[a-z0-9_]+)*$", category):
        category = "furniture"
    mount = str(params.get("mount_type") or "floor").strip()
    if mount not in _VALID_MOUNTS:
        raise ValueError(f"kiểu đặt '{mount}' không hợp lệ")

    raw_size = params.get("size_mm") or [800, 800, 850]
    if not isinstance(raw_size, (list, tuple)) or len(raw_size) != 3:
        raise ValueError("kích thước phải gồm 3 số [Rộng, Sâu, Cao] mm")
    try:
        size_mm = [int(round(float(v))) for v in raw_size]
    except (TypeError, ValueError) as exc:
        raise ValueError("kích thước phải là số") from exc
    if any(v < 50 or v > 10000 for v in size_mm):
        raise ValueError("mỗi chiều kích thước phải từ 50 mm đến 10000 mm (5 cm – 10 m)")

    images = params.get("images") if isinstance(params.get("images"), dict) else {}
    ref_img = str(params.get("ref_image") or "").strip()

    if engine == "ai_prompt" and not prompt and not ref_img:
        raise ValueError("hãy nhập mô tả (prompt) hoặc chọn ảnh tham chiếu để AI tạo mẫu 3D")
    if engine != "ai_prompt" and not (isinstance(images.get("front"), str) and images["front"].strip()):
        raise ValueError("hãy chọn ít nhất ảnh Mặt trước để tạo vật thể 3D")

    slug = _slug_vi(raw_name)[:28]
    aid = f"mod_gen_{slug}_{secrets.token_hex(3)}"
    tags = ["user_generated", engine, _detect_archetype(prompt.lower() + " " + raw_name.lower(), category)]

    with tempfile.TemporaryDirectory(prefix="cf-modelgen-") as td:
        tmp_dir = Path(td)
        raw_model = tmp_dir / f"{aid}.glb"
        gen_note = ""
        if engine == "ai_prompt":
            info = generate_ai_glb(prompt or raw_name, size_mm, category, mount, raw_model, ref_image_b64=ref_img, cfg=cfg)
            phys_vault = size_mm
            suffix = " (AI 3D)"
            source_note = f"CadFabric AI Prompt ({info['mode']}): {(prompt or raw_name)[:80]}"
        elif engine == "multiview_hull":
            info = generate_multiview_hull_glb(images, size_mm, raw_model)
            phys_vault = size_mm
            suffix = " (3D từ ảnh)"
            gen_note = info.get("note") or ""
            source_note = f"CadFabric Visual-Hull Multi-View ({','.join(info['views_used'])})"
        else:
            raw_model = _run_external_engine(engine, images, size_mm, tmp_dir, cfg)
            # External neural meshes use proportional scaling from requested height to prevent aspect distortion
            phys_vault = [0, 0, size_mm[2]]
            suffix = f" ({ENGINE_SPECS[engine]['id']})"
            source_note = f"OpenSource {ENGINE_SPECS[engine]['label']}"

        vrec = vault.import_asset(
            str(raw_model),
            "model_3d",
            category,
            "STUDIO_OWNED",
            asset_id=aid,
            tags=tags,
            phys_size_mm=phys_vault,
            mount_type=mount,
            approved_by=str(by).strip()[:80],
            source_note=source_note,
            cfg=cfg,
        )

    reg = custom_items.register(aid, by, cfg, project_dir, name=raw_name, suffix=suffix)
    try:
        viewer_glb.resolve_asset_glb(aid, cfg=cfg, allow_convert=True)
    except Exception:  # noqa: BLE001
        pass

    thumb_path = os.path.join(vrec.get("vault_dir") or vrec.get("local_dir") or "", "thumbnail.png")
    return {
        "ok": True,
        "asset_id": aid,
        "sku": reg["sku"],
        "name": reg["name"],
        "bbox_mm": reg["bbox_mm"],
        "engine": engine,
        "engine_label": ENGINE_SPECS[engine]["label"],
        "thumb_path": thumb_path if os.path.isfile(thumb_path) else "",
        "note": gen_note,
    }
