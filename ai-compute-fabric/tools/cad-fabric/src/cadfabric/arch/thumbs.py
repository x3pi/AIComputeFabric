"""Preview picture of a catalog item that has no model file: an isometric SVG built from a few boxes, in the item's REAL proportions.

The shapes are data (arch_libraries/catalog/thumb_shapes.json; the office folder may add/override shapes with a file of the same name:
its shapes are tried first). A shape is a list of boxes [x0,y0,z0,x1,y1,z1,colour] in 0..1 of the item's size. This is an illustration of the
kind of object, not a model of that exact product: the label says so. Models from the asset library keep their own picture."""
from __future__ import annotations

import json
import math
import os
import re

from . import lib_store

FILE = "thumb_shapes.json"
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
W, H, PAD = 160, 120, 8


_CACHE = {}


def _read(path):
    """Shape file, re-read only when it changes (the catalog cards ask for hundreds of shapes per page load)."""
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    hit = _CACHE.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f).get("shapes") or []
    except (OSError, ValueError, AttributeError):
        data = []
    _CACHE[path] = (mt, data)
    return data


def shapes(company_dir=None) -> list:
    od = lib_store.office_dir(company_dir)
    return (_read(os.path.join(od, FILE)) if od else []) + _read(os.path.join(lib_store._base_dir(), "catalog", FILE))


def size_mm(item: dict):
    bb = item.get("bbox_mm")
    if bb and len(bb) >= 3 and all(float(v) > 0 for v in bb[:3]):
        return [float(bb[0]), float(bb[1]), float(bb[2])]
    w, d, h = item.get("width_mm"), item.get("depth_mm") or 100, item.get("height_mm")
    if w and h:
        return [float(w), float(d), float(h)]
    return [600.0, 600.0, 600.0]


def pick(item: dict, company_dir=None) -> dict:
    ident = " ".join(str(item.get(k) or "") for k in ("id", "sku")).lower()
    text = ident + " " + " ".join(str(item.get(k) or "") for k in ("name", "category")).lower()
    lst = shapes(company_dir)
    for sh in lst:                                            # the product code is the reliable signal; names mention other things ("chậu rửa" on a kitchen counter)
        if any(k.lower() in ident for k in sh.get("id_match") or []):
            return sh
    for sh in lst:
        if any(k.lower() in text for k in sh.get("match") or []):
            return sh
    return next((s for s in lst if s.get("id") == "box"), {"id": "box", "parts": [[0, 0, 0, 1, 1, 1, "#b8bfc7"]]})


def parts3d(item: dict, company_dir=None) -> list:
    """The same boxes as the picture, for a 3D preview: [[x0,y0,z0,x1,y1,z1,colour]] in 0..1 of the item's size (front = y max)."""
    out = []
    for p in pick(item, company_dir).get("parts") or []:
        try:
            out.append([round(float(v), 3) for v in p[:6]] + [p[6] if len(p) > 6 and _HEX.fullmatch(str(p[6])) else "#b8bfc7"])
        except (TypeError, ValueError):
            continue
    return out


def _shade(hex_: str, k: float) -> str:
    h = hex_ if _HEX.fullmatch(str(hex_)) else "#b8bfc7"
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(int(h[i:i + 2], 16) * k))) for i in (1, 3, 5))


def svg(item: dict, company_dir=None) -> str:
    """Isometric picture (camera at +x,+y,+z; the item's front is y=max). Pure function of the item and the shape data."""
    sx, sy, sz = size_mm(item)
    sh = pick(item, company_dir)
    boxes = []
    for p in sh.get("parts") or []:
        try:
            x0, y0, z0, x1, y1, z1 = (float(v) for v in p[:6])
        except (TypeError, ValueError):
            continue
        boxes.append((x0 * sx, y0 * sy, z0 * sz, x1 * sx, y1 * sy, z1 * sz, p[6] if len(p) > 6 else "#b8bfc7"))
    c, s = math.cos(math.radians(30)), 0.5
    pr = lambda x, y, z: ((x - y) * c, (x + y) * s - z)          # noqa: E731
    pts = [pr(x, y, z) for b in boxes for x in (b[0], b[3]) for y in (b[1], b[4]) for z in (b[2], b[5])] or [(0, 0)]
    x_min, x_max = min(p[0] for p in pts), max(p[0] for p in pts)
    y_min, y_max = min(p[1] for p in pts), max(p[1] for p in pts)
    k = min((W - 2 * PAD) / max(x_max - x_min, 1e-6), (H - 2 * PAD) / max(y_max - y_min, 1e-6))
    ox = (W - (x_max - x_min) * k) / 2 - x_min * k
    oy = (H - (y_max - y_min) * k) / 2 - y_min * k
    P = lambda x, y, z: "%.1f,%.1f" % (pr(x, y, z)[0] * k + ox, pr(x, y, z)[1] * k + oy)   # noqa: E731
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">' % (W, H, W, H),
           '<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" fill="#000" opacity=".08"/>' % (W / 2, min(H - 6, (y_max - y_min) * k + oy + 4), (x_max - x_min) * k / 2, 6)]
    for x0, y0, z0, x1, y1, z1, col in sorted(boxes, key=lambda b: b[0] + b[1] + b[2] + b[3] + b[4] + b[5]):
        col = col if _HEX.fullmatch(str(col)) else "#b8bfc7"
        for pts_, f in (((P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)), 0.84),        # front (y=max)
                        ((P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)), 0.68),        # right (x=max)
                        ((P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)), 1.0)):        # top
            out.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width=".6" stroke-linejoin="round"/>' % (" ".join(pts_), _shade(col, f), _shade(col, 0.55)))
    out.append("</svg>")
    return "".join(out)
