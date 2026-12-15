"""Stage-2 Geometry-Locked Photoreal Studio Enhancer (`photoreal.py`).

Transforms clean Blender Cycles renders (`renders/cycles_truth/`) into realistic architectural photography
(`renders/photoreal_hero/`) using a local GPU SDXL + Dual ControlNet (Depth + Canny) img2img pass while
strictly preserving structural geometry, window divisions, cladding direction, and signboard typography.

- Never modifies BIM/engineering files (`design.ifc`, `design_spec.json`, `boq.xlsx`, 2D DXF/PDF, or Web GLB).
- Untouched Cycles renders remain archived under `archviz/renders/cycles_truth/`.
- Every enhanced frame is checked by `verify_edge_lock` (Canny Edge IoU, luminance SSIM, and signage region SSIM);
  drifted frames are retried once at low strength (`retry_strength`) and fall back to Cycles truth if still out of bounds.
"""
from ... import tunables as _tn
import json
import os
import shutil
import subprocess
import sys
import tempfile
import numpy as np
from PIL import Image, ImageFilter

from ...process_env import NOWIN


def _ensure_rgb_image(path_or_img) -> Image.Image:
    if isinstance(path_or_img, Image.Image):
        return path_or_img.convert("RGB")
    with Image.open(path_or_img) as im:
        return im.convert("RGB")


def _canny_edges(rgb_arr: np.ndarray, low: int = 80, high: int = 180) -> np.ndarray:
    """Compute binary Canny edges using OpenCV when installed, with a pure-numpy Sobel fallback."""
    try:
        import cv2  # type: ignore

        gray = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2GRAY)
        blurred = cv2.GaussianBlur(gray, (3, 3), 0.8)
        return cv2.Canny(blurred, low, high)
    except ImportError:
        gray = (0.299 * rgb_arr[:, :, 0] + 0.587 * rgb_arr[:, :, 1] + 0.114 * rgb_arr[:, :, 2]).astype(np.float32)
        gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
        gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
        mag = np.hypot(gx, gy)
        return np.where(mag >= 28.0, np.uint8(255), np.uint8(0))


def compute_canny_image(rgb_img: Image.Image, low: int = 80, high: int = 180) -> Image.Image:
    """Return a 3-channel RGB Canny edge control map for SDXL ControlNet."""
    arr = np.asarray(rgb_img.convert("RGB"), dtype=np.uint8)
    edges = _canny_edges(arr, low=low, high=high)
    return Image.fromarray(np.stack([edges, edges, edges], axis=-1), mode="RGB")


def _luminance_ssim(a_gray: np.ndarray, b_gray: np.ndarray) -> float:
    try:
        from skimage.metrics import structural_similarity as ssim_fn  # type: ignore

        return float(ssim_fn(a_gray, b_gray, data_range=255.0))
    except ImportError:
        mu_a = float(np.mean(a_gray))
        mu_b = float(np.mean(b_gray))
        va = float(np.var(a_gray))
        vb = float(np.var(b_gray))
        cov = float(np.mean((a_gray - mu_a) * (b_gray - mu_b)))
        c1, c2 = (0.01 * 255.0) ** 2, (0.03 * 255.0) ** 2
        num = (2.0 * mu_a * mu_b + c1) * (2.0 * cov + c2)
        den = (mu_a * mu_a + mu_b * mu_b + c1) * (va + vb + c2)
        return float(num / den) if den > 1e-8 else 1.0


def build_photoreal_prompt(spec: dict, shot_name: str) -> tuple[str, str]:
    """Build deterministic architectural photography prompt + negative prompt tailored per shot role."""
    bname = os.path.basename(str(shot_name or "")).lower()
    typ = str((spec or {}).get("typology_id") or "").lower()
    style_vi = str(((spec or {}).get("interior_studio") or {}).get("style_id") or "").lower()
    is_fnb = typ == "fnb_shophouse" or "restaurant" in str((spec or {}).get("building_type") or "").lower()

    neg = (
        "blurry, distorted geometry, warped windows, crooked vertical lines, extra floors, melted text, "
        "garbled typography, misspelled sign, fantasy architecture, cgi plastic surfaces, oversaturated colors, "
        "cartoon, anime, watermark, low resolution"
    )
    if bname.startswith(("05_", "06_", "07_", "08_", "09_")):
        subject = "warm Vietnamese boutique dining hall with natural timber slats, rattan lanterns, and ceramic decor" if is_fnb else "modern sunlit interior architectural room"
        prompt = (
            f"Architectural interior editorial photograph of {subject}, {style_vi.replace('_', ' ')}, "
            "natural wood grain texture, honed travertine stone, warm linen fabric, soft indirect LED cove glow, "
            "realistic window daylight bounce, shot on Canon EOS R5 24mm tilt-shift, crisp focus, photorealistic photography"
        )
        return prompt, neg

    if bname.startswith(("10_", "11_")):
        prompt = (
            "Authentic blue hour twilight architectural street photograph of a modern Vietnamese shophouse building, "
            "deep cobalt dusk sky, warm golden interior lighting glowing smoothly through realistic glass windows, "
            "subtle tree reflection on glass, textured concrete sidewalk and wet dark asphalt street, realistic foliage, "
            "shot on full-frame camera 35mm lens, sharp architectural lines, photorealistic photography"
        )
        return prompt, neg

    fnb_detail = (
        "lush overflowing tropical monstera foliage and trailing green vines along upper planter boxes, "
        "warm oak wooden signboard fascia with crisp clean illuminated lettering, woven rattan pendant lamps, "
        if is_fnb else ""
    )
    prompt = (
        "Realistic daytime architectural street photograph of a modern Vietnamese urban shophouse building, "
        f"{fnb_detail}"
        "bright natural diagonal sunlight with soft dappled tree-canopy shadows cast across warm cream stucco wall, "
        "realistic Fresnel sky and tree reflections on dark-framed clear architectural glass with deeper shaded interior and sheer linen curtains behind glass, "
        "detailed neighboring townhouses with real recessed balconies, textured stone tile sidewalk, concrete curb and asphalt street, "
        "crisp natural blue sky, shot on Canon EOS R5 tilt-shift lens, realistic materials, high dynamic range, photorealistic photography"
    )
    return prompt, neg


def composite_signage_mask(
    orig_rgb: Image.Image,
    enhanced_rgb: Image.Image,
    mask_img: Image.Image,
    feather_px: int = 4,
) -> Image.Image:
    """Blend crisp original signage lettering back over enhanced frame so signboard text never hallucinates."""
    orig = orig_rgb.convert("RGB")
    enh = enhanced_rgb.convert("RGB").resize(orig.size, Image.Resampling.LANCZOS)
    mask_l = mask_img.convert("L").resize(orig.size, Image.Resampling.BILINEAR)
    arr_m = np.asarray(mask_l, dtype=np.float32)
    if float(np.max(arr_m)) <= 1.0:
        return enh

    # Dilate slightly so anti-aliased letter edges and subtle rim shadows stay locked.
    dilated = mask_l.filter(ImageFilter.MaxFilter(size=max(3, (feather_px // 2) * 2 + 1)))
    if feather_px > 0:
        dilated = dilated.filter(ImageFilter.GaussianBlur(radius=float(feather_px) * 0.5))

    alpha = np.asarray(dilated, dtype=np.float32) / 255.0
    o_arr = np.asarray(orig, dtype=np.float32)
    e_arr = np.asarray(enh, dtype=np.float32)

    # Match local illumination level on text slightly while preserving sharp typography
    active = alpha > 0.25
    if np.any(active):
        lum_o = float(np.mean(0.299 * o_arr[active, 0] + 0.587 * o_arr[active, 1] + 0.114 * o_arr[active, 2]))
        lum_e = float(np.mean(0.299 * e_arr[active, 0] + 0.587 * e_arr[active, 1] + 0.114 * e_arr[active, 2]))
        if lum_o > 8.0 and lum_e > 8.0:
            gain = max(0.88, min(1.12, lum_e / lum_o))
            o_arr = np.clip(o_arr * gain, 0.0, 255.0)

    a3 = alpha[:, :, None]
    out_arr = np.clip(o_arr * a3 + e_arr * (1.0 - a3), 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out_arr, mode="RGB")


def verify_edge_lock(
    orig_path: str,
    enh_path: str,
    signage_mask_path: str = "",
    rules: dict = None,
) -> dict:
    """Measure geometric structure & typography fidelity between untouched Cycles render and enhanced output."""
    pr_cfg = ((rules or {}).get("photoreal") or {}) if isinstance(rules, dict) else {}
    edge_min = float(pr_cfg.get("edge_iou_min", 0.48))
    ssim_min = float(pr_cfg.get("ssim_min", 0.72))
    sig_min = float(pr_cfg.get("signage_ssim_min", 0.88))

    orig_im = _ensure_rgb_image(orig_path)
    enh_im = _ensure_rgb_image(enh_path).resize(orig_im.size, Image.Resampling.LANCZOS)
    o_arr = np.asarray(orig_im, dtype=np.uint8)
    e_arr = np.asarray(enh_im, dtype=np.uint8)

    o_edge = _canny_edges(o_arr) > 0
    e_edge = _canny_edges(e_arr) > 0
    # Tolerance dilation of 1 pixel (3x3 kernel) allows micro-texture detail while catching structural shifts.
    o_dil = np.asarray(Image.fromarray(o_edge.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
    e_dil = np.asarray(Image.fromarray(e_edge.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
    inter = float(np.sum((o_edge & e_dil) | (e_edge & o_dil)))
    union = float(np.sum(o_edge | e_edge))
    edge_iou = round(inter / max(1.0, union), 4) if union > 0 else 1.0

    o_gray = (0.299 * o_arr[:, :, 0] + 0.587 * o_arr[:, :, 1] + 0.114 * o_arr[:, :, 2]).astype(np.float32)
    e_gray = (0.299 * e_arr[:, :, 0] + 0.587 * e_arr[:, :, 1] + 0.114 * e_arr[:, :, 2]).astype(np.float32)
    ssim_val = round(_luminance_ssim(o_gray, e_gray), 4)

    signage_ssim = None
    if signage_mask_path and os.path.isfile(signage_mask_path):
        with Image.open(signage_mask_path) as m_im:
            m_arr = np.asarray(m_im.convert("L").resize(orig_im.size, Image.Resampling.NEAREST)) > 20
        ys, xs = np.where(m_arr)
        if len(ys) >= 16:
            y0, y1 = max(0, int(ys.min()) - 4), min(o_gray.shape[0], int(ys.max()) + 5)
            x0, x1 = max(0, int(xs.min()) - 4), min(o_gray.shape[1], int(xs.max()) + 5)
            if (y1 - y0) >= 8 and (x1 - x0) >= 8:
                signage_ssim = round(_luminance_ssim(o_gray[y0:y1, x0:x1], e_gray[y0:y1, x0:x1]), 4)

    issues = []
    if edge_iou < edge_min:
        issues.append(f"edge_iou={edge_iou} < {edge_min}")
    if ssim_val < ssim_min:
        issues.append(f"ssim={ssim_val} < {ssim_min}")
    if signage_ssim is not None and signage_ssim < sig_min:
        issues.append(f"signage_ssim={signage_ssim} < {sig_min}")

    return {
        "ok": len(issues) == 0,
        "edge_iou": edge_iou,
        "ssim": ssim_val,
        "signage_ssim": signage_ssim,
        "thresholds": {"edge_iou_min": edge_min, "ssim_min": ssim_min, "signage_ssim_min": sig_min},
        "issues": issues,
    }


def _sdxl_dims(w: int, h: int, max_side: int = 1344) -> tuple[int, int]:
    scale = min(1.0, float(max_side) / float(max(w, h)))
    tw = max(512, int(round((w * scale) / 64.0)) * 64)
    th = max(512, int(round((h * scale) / 64.0)) * 64)
    return tw, th


def _probe_python_gpu(py_bin: str) -> bool:
    if not py_bin or not (os.path.isfile(py_bin) or shutil.which(py_bin)):
        return False
    try:
        r = subprocess.run(
            [py_bin, "-c", "import torch, diffusers, transformers, accelerate; assert torch.cuda.is_available()"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=_tn.get("arch.archviz.photoreal.probe_python_gpu.timeout_s"), **NOWIN,
        )
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def _find_gpu_python() -> str:
    """Locate a Python interpreter in the environment with PyTorch CUDA + Diffusers installed."""
    cands = []
    for p in (sys.executable, shutil.which("python3"), "/usr/bin/python3"):
        if p:
            rp = os.path.realpath(p)
            if rp not in cands:
                cands.append(rp)
    for p in cands:
        if _probe_python_gpu(p):
            return p
    return ""


def _fallback_depth_map(rgb_img: Image.Image) -> Image.Image:
    """Fallback vertical+edge soft proxy depth map if Blender Z pass file is absent."""
    w, h = rgb_img.size
    grad = np.linspace(0.35, 0.75, h, dtype=np.float32)[:, None] * np.ones((1, w), dtype=np.float32)
    return Image.fromarray(np.clip(grad * 255.0, 0, 255).astype(np.uint8), mode="L").convert("RGB")


def _run_worker(job: dict) -> dict:
    """GPU worker executing SDXL + Dual ControlNet (Depth + Canny) img2img over Cycles truth shots."""
    pr_cfg = job.get("photoreal_cfg") or {}
    cache_dir = str(pr_cfg.get("cache_dir") or "").strip()
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        os.environ["HF_HOME"] = cache_dir

    import torch  # type: ignore
    from diffusers import (  # type: ignore
        ControlNetModel,
        DPMSolverMultistepScheduler,
        StableDiffusionXLControlNetImg2ImgPipeline,
    )

    base_model = str(pr_cfg.get("base_model") or "SG161222/RealVisXL_V5.0")
    depth_id = str(pr_cfg.get("depth_controlnet") or "diffusers/controlnet-depth-sdxl-1.0-small")
    canny_id = str(pr_cfg.get("canny_controlnet") or "diffusers/controlnet-canny-sdxl-1.0-small")
    steps = int(pr_cfg.get("steps") or 28)
    guidance = float(pr_cfg.get("guidance_scale") or 5.5)
    strength = float(pr_cfg.get("strength") or 0.34)
    retry_strength = float(pr_cfg.get("retry_strength") or 0.22)
    d_scale = float(pr_cfg.get("depth_scale") or 0.72)
    c_scale = float(pr_cfg.get("canny_scale") or 0.58)
    feather_px = int(pr_cfg.get("signage_blend_feather_px") or 4)
    seed = int(job.get("seed") or 42)
    rules = job.get("rules") or {}

    cn_depth = ControlNetModel.from_pretrained(depth_id, torch_dtype=torch.float16, variant="fp16")
    cn_canny = ControlNetModel.from_pretrained(canny_id, torch_dtype=torch.float16, variant="fp16")
    pipe = StableDiffusionXLControlNetImg2ImgPipeline.from_pretrained(
        base_model,
        controlnet=[cn_depth, cn_canny],
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True)
    pipe.enable_vae_slicing()
    pipe.enable_vae_tiling()
    try:
        pipe.enable_model_cpu_offload()
    except Exception:  # noqa: BLE001
        pipe.to("cuda")

    results = []
    for item in job.get("items") or []:
        shot = item["shot"]
        truth_p = item["truth_path"]
        out_p = item["hero_path"]
        depth_p = item.get("depth_path") or ""
        mask_p = item.get("signage_mask_path") or ""
        prompt = item["prompt"]
        neg_prompt = item["negative_prompt"]

        orig_im = _ensure_rgb_image(truth_p)
        tw, th = _sdxl_dims(*orig_im.size, max_side=int(pr_cfg.get("max_side_px") or 1344))
        init_im = orig_im.resize((tw, th), Image.Resampling.LANCZOS)
        if depth_p and os.path.isfile(depth_p):
            depth_im = _ensure_rgb_image(depth_p).resize((tw, th), Image.Resampling.BILINEAR)
        else:
            depth_im = _fallback_depth_map(init_im)
        canny_im = compute_canny_image(init_im)
        mask_orig = Image.open(mask_p).convert("L") if (mask_p and os.path.isfile(mask_p)) else None

        def _infer(cur_strength: float, cur_scales: list[float], cur_seed: int):
            gen = torch.Generator(device="cpu").manual_seed(cur_seed)
            out = pipe(
                prompt=prompt,
                negative_prompt=neg_prompt,
                image=init_im,
                control_image=[depth_im, canny_im],
                controlnet_conditioning_scale=cur_scales,
                strength=cur_strength,
                num_inference_steps=steps,
                guidance_scale=guidance,
                generator=gen,
            ).images[0]
            enh_full = out.resize(orig_im.size, Image.Resampling.LANCZOS)
            if mask_orig is not None:
                enh_full = composite_signage_mask(orig_im, enh_full, mask_orig, feather_px=feather_px)
            os.makedirs(os.path.dirname(out_p), exist_ok=True)
            enh_full.save(out_p, quality=95)
            return verify_edge_lock(truth_p, out_p, signage_mask_path=mask_p, rules=rules)

        s_first = float(item.get("strength") or strength)
        s_retry = min(retry_strength, s_first) if s_first <= strength else max(retry_strength, s_first - 0.12)
        ver = _infer(s_first, [d_scale, c_scale], seed)
        retried = False
        fallback = False
        used_strength = s_first
        if not ver["ok"]:
            retried = True
            used_strength = s_retry
            ver = _infer(s_retry, [min(0.95, d_scale + 0.13), min(0.95, c_scale + 0.17)], seed + 17)
            if not ver["ok"]:
                fallback = True
                shutil.copy2(truth_p, out_p)

        results.append({
            "shot": shot,
            "truth_path": truth_p,
            "hero_path": out_p,
            "used_strength": used_strength,
            "retried": retried,
            "fallback_to_cycles": fallback,
            **ver,
        })

    return {"ok": True, "model": base_model, "results": results}


def shot_strength(pr_cfg: dict, shot_name: str) -> float:
    """Strength for one shot: the longest matching prefix in `strength_by_shot` (data), else `strength`."""
    base = float((pr_cfg or {}).get("strength") or 0.34)
    by = {str(k): float(v) for k, v in ((pr_cfg or {}).get("strength_by_shot") or {}).items() if not str(k).startswith("_")}
    hits = [k for k in by if os.path.basename(str(shot_name)).startswith(k)]
    return by[max(hits, key=len)] if hits else base


def run_photoreal_pass(
    archviz_dir: str,
    spec: dict,
    rendered_files: list[str],
    passes: dict,
    rules: dict,
    seed: int = 42,
    enabled: bool = None,
) -> dict:
    """Execute Stage-2 geometry-locked photoreal pass over matching shots in `renders/final/`."""
    pr_cfg = dict((rules or {}).get("photoreal") or {})
    is_enabled = bool(pr_cfg.get("enabled", False)) if enabled is None else bool(enabled)
    if not is_enabled:
        return {"skipped": True, "reason": "disabled"}

    renders_final = os.path.join(archviz_dir, "renders", "final")
    cycles_truth = os.path.join(archviz_dir, "renders", "cycles_truth")
    photoreal_hero = os.path.join(archviz_dir, "renders", "photoreal_hero")
    os.makedirs(cycles_truth, exist_ok=True)
    os.makedirs(photoreal_hero, exist_ok=True)

    # Always archive untouched Cycles truth images first.
    for rp in rendered_files or []:
        if os.path.isfile(rp):
            shutil.copy2(rp, os.path.join(cycles_truth, os.path.basename(rp)))

    prefixes = [str(p) for p in (pr_cfg.get("shots") or ["01_", "04_", "04b_", "05_", "10_", "11_"])]
    items = []
    for rp in rendered_files or []:
        bname = os.path.basename(rp)
        if not os.path.isfile(rp) or not any(bname.startswith(pref) for pref in prefixes):
            continue
        p_info = (passes or {}).get(bname) or {}
        p_txt, n_txt = build_photoreal_prompt(spec, bname)
        items.append({
            "shot": bname,
            "truth_path": os.path.join(cycles_truth, bname),
            "hero_path": os.path.join(photoreal_hero, bname),
            "depth_path": p_info.get("depth") or "",
            "signage_mask_path": p_info.get("signage_mask") or "",
            "strength": shot_strength(pr_cfg, bname),
            "prompt": p_txt,
            "negative_prompt": n_txt,
        })

    if not items:
        return {"skipped": True, "reason": "no_matching_shots", "cycles_truth_dir": cycles_truth}

    gpu_py = _find_gpu_python()
    if not gpu_py:
        return {"skipped": True, "reason": "no_cuda_diffusers_runtime", "cycles_truth_dir": cycles_truth}

    with tempfile.TemporaryDirectory(prefix="cf-photoreal-") as tmpd:
        job_p = os.path.join(tmpd, "photoreal_job.json")
        out_p = os.path.join(tmpd, "photoreal_out.json")
        with open(job_p, "w", encoding="utf-8") as fj:
            json.dump({
                "photoreal_cfg": pr_cfg,
                "rules": rules or {},
                "seed": seed,
                "items": items,
            }, fj, ensure_ascii=False, indent=2)

        pkg_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        env = dict(os.environ)
        # Only the cadfabric package, never the whole host site-packages: the app venv's numpy 2.x shadowed the GPU
        # Python's own numpy 1.x and diffusers failed to import ("numpy.dtype size changed") -> photoreal silently skipped.
        from ...warm_kernel import host_package_path
        env["PYTHONPATH"] = host_package_path(pkg_root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        from ...proc import oom_first
        r = subprocess.run(
            oom_first([gpu_py, "-m", "ai_architect_backend.arch.archviz.photoreal", job_p, out_p]),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=_tn.get("arch.archviz.photoreal.run_photoreal_pass.timeout_s"), env=env, **NOWIN,
        )
        if r.returncode != 0 or not os.path.isfile(out_p):
            return {
                "skipped": True,
                "reason": f"worker_failed(rc={r.returncode}): {(r.stdout or '')[-400:]}",
                "cycles_truth_dir": cycles_truth,
            }
        with open(out_p, encoding="utf-8") as fo:
            rep = json.load(fo)

    promote = bool(pr_cfg.get("promote_to_final", True))
    promoted = []
    if promote:
        for row in rep.get("results") or []:
            if row.get("ok") and not row.get("fallback_to_cycles") and os.path.isfile(row["hero_path"]):
                shutil.copy2(row["hero_path"], os.path.join(renders_final, row["shot"]))
                promoted.append(row["shot"])

    return {
        "skipped": False,
        "model": rep.get("model"),
        "cycles_truth_dir": cycles_truth,
        "photoreal_hero_dir": photoreal_hero,
        "promoted_shots": promoted,
        "results": rep.get("results") or [],
    }


def main():
    job_path = sys.argv[1]
    out_path = sys.argv[2]
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    res = _run_worker(job)
    with open(out_path, "w", encoding="utf-8") as fo:
        json.dump(res, fo, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

