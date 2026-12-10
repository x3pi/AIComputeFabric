"""Still-image post-processing (no AI, geometry and text are never changed): gentle tone curve, saturation, bloom on
light sources, unsharp mask scaled to the image size, soft vignette. Knobs are data (archviz_rules.postfx; `profiles`
per kind of shot: day / night). Output is written NEXT TO the render (`<name>_post.png`); the original is untouched."""
from __future__ import annotations

import json
import os

import numpy as np
from PIL import Image, ImageFilter

DEFAULTS = {
    "contrast": 0.12, "saturation": 1.06, "gamma": 1.0,
    "bloom": {"threshold": 0.92, "radius_frac": 0.012, "strength": 0.14},
    "sharpen": {"radius_frac": 0.0006, "amount": 0.55, "threshold": 2},
    "vignette": 0.12,
}


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def process(src: str, dst: str, cfg: dict = None) -> dict:
    c = _merge(DEFAULTS, cfg or {})
    im = Image.open(src).convert("RGB")
    w, h = im.size
    a = np.asarray(im, np.float32) / 255.0

    # tone: smooth S-curve around mid grey (keeps black and white points), then gamma
    k = float(c["contrast"])
    if k:
        s = a * a * (3.0 - 2.0 * a)           # smoothstep
        a = a * (1.0 - k) + s * k
    g = float(c["gamma"])
    if g != 1.0:
        a = np.power(np.clip(a, 0, 1), 1.0 / g)

    # saturation
    sat = float(c["saturation"])
    if sat != 1.0:
        lum = (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2])[..., None]
        a = lum + (a - lum) * sat

    # bloom: only the brightest sources glow
    b = c["bloom"]
    if float(b["strength"]) > 0:
        lum = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]
        m = np.clip((lum - float(b["threshold"])) / max(1e-3, 1.0 - float(b["threshold"])), 0, 1)[..., None]
        bright = Image.fromarray((np.clip(a * m, 0, 1) * 255).astype(np.uint8))
        glow = np.asarray(bright.filter(ImageFilter.GaussianBlur(max(1.0, float(b["radius_frac"]) * max(w, h)))), np.float32) / 255.0
        a = 1.0 - (1.0 - np.clip(a, 0, 1)) * (1.0 - glow * float(b["strength"]))   # screen blend

    # vignette
    v = float(c["vignette"])
    if v > 0:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 1.4142
        a = a * (1.0 - v * np.clip(r, 0, 1)[..., None] ** 2.2)

    out = Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    sp = c["sharpen"]
    if float(sp["amount"]) > 0:
        out = out.filter(ImageFilter.UnsharpMask(radius=max(0.6, float(sp["radius_frac"]) * max(w, h) * 1.0 + 0.6),
                                                 percent=int(float(sp["amount"]) * 100), threshold=int(sp["threshold"])))
    out.save(dst, optimize=False)
    return {"src": src, "dst": dst, "size": [w, h], "cfg": c}


def load_profiles() -> dict:
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "arch_libraries", "norms_materials", "archviz_rules.json")
    try:
        with open(os.path.normpath(p), encoding="utf-8") as f:
            return (json.load(f).get("postfx") or {}).get("profiles") or {}
    except Exception:  # noqa: BLE001
        return {}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Post-process ArchViz stills (writes <name>_post.png next to each).")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--profile", default="day", help="profile name from archviz_rules.postfx.profiles")
    a = ap.parse_args(argv)
    prof = load_profiles().get(a.profile) or {}
    for f in a.files:
        dst = os.path.splitext(f)[0] + "_post.png"
        r = process(f, dst, prof)
        print("OK", dst, r["size"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
