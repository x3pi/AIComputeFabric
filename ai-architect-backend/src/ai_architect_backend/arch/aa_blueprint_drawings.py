"""Orthographic 2D CAD technical drawings projected 1-to-1 from multi-volume `blueprint_3d`.

Generates:
- 4 Multi-volume SVG Elevations: `MD01_Mat_Dung_Truoc.svg`, `MD02_Mat_Dung_Phai.svg`,
  `MD03_Mat_Dung_Sau.svg`, `MD04_Mat_Dung_Trai.svg`
- Section A-A SVG: `MC01_Mat_Cat_BB.svg`
- Technical A3 PNG Sheets (`1654x1170`): `drawings/sheets/KT_Sheet-1.png` (4 Elevations),
  `drawings/sheets/KT_Sheet-2.png` (Section A-A + Multi-volume Floorplan F1/F2)
- Multi-page A3 PDFs: `KT05_Mat_Dung_4_Huong.pdf`, `KT06_Mat_Cat_Ngang.pdf`,
  and `Ho_So_Ban_Ve_Kien_Truc_A3.pdf`
- AutoCAD R12 ASCII DXF: `A03_Bon_Mat_Dung.dxf`, `A02_Mat_Dung_Va_Mat_Cat_AA.dxf`
"""

from __future__ import annotations

import html
import os
import unicodedata
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas

from . import engine as E
from .dossier import sheet_kit as _sk
from .flow_io import _read_json


_MAT_FILL_COLORS: dict[str, str] = {
    "wall": "#F5F2EB",
    "stone": "#DDD7CD",
    "wood": "#C99F78",
    "soffit": "#B88B63",
    "roof": "#495462",
    "frame": "#343D48",
    "glass": "#B9D7E8",
    "railing_glass": "#CBE2EE",
    "cornice": "#EFECE5",
    "slab": "#CBD2DA",
    "yard": "#DCE7D7",
    "soil": "#D7CCC0",
    "foliage": "#B4CCA8",
    "water": "#A7DCE8",
    "gate": "#5B6470",
    "container": "#5D6976",
    "emissive": "#FFF1BF",
}

_MAT_RGB_COLORS: dict[str, tuple[int, int, int]] = {
    "wall": (245, 242, 235),
    "stone": (221, 215, 205),
    "wood": (201, 159, 120),
    "soffit": (184, 139, 99),
    "roof": (73, 84, 98),
    "frame": (52, 61, 72),
    "glass": (185, 215, 232),
    "railing_glass": (203, 226, 238),
    "cornice": (239, 236, 229),
    "slab": (203, 210, 218),
    "yard": (220, 231, 215),
    "soil": (215, 204, 192),
    "foliage": (180, 204, 168),
    "water": (167, 220, 232),
    "gate": (91, 100, 112),
    "container": (93, 105, 118),
    "emissive": (255, 241, 191),
}


def _ascii_label(text: str) -> str:
    """Transliterate Vietnamese strings to clean ASCII for Pillow's bitmap sheet labels."""
    s = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D").replace("×", "x").replace("·", "|")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")
def _hex_to_rgb(hx: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    s = str(hx or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        return fallback


def _project_element_polys(
    el: dict[str, Any],
    view_kind: str,
    section_cx: float,
    section_half_w: float,
) -> list[dict[str, Any]] | None:
    """Project a `blueprint_3d` element into 2D orthographic `(u, v_up)` polygons + depth sort key."""
    pos = el.get("pos") or [0.0, 0.0, 0.0]
    x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
    kind = str(el.get("kind") or "box")
    raw_part = str(el.get("partId") or "wall")
    tag = str(el.get("tag") or "")
    mk = str(el.get("matKind") or "wall")
    color_hex = str(el.get("colorHex") or "") or None

    # Elevations show only exterior architectural envelope (hide interior furniture/stairs/partitions)
    if view_kind != "section" and (raw_part in ("interior", "stairs") or tag == "interior_partition"):
        return None

    if kind == "cylinder":
        r = max(float(el.get("rTop") or 0.15), float(el.get("rBot") or 0.15))
        h = float(el.get("h") or 0.5)
        sx, sy, sz = r * 2.0, h, r * 2.0
    elif kind in ("hip_roof", "gable_roof"):
        sz_v = el.get("size") or [4.0, 1.4, 4.0]
        sx, sy, sz = float(sz_v[0]), float(sz_v[1]), float(sz_v[2])
    else:
        sz_v = el.get("size") or [1.0, 1.0, 1.0]
        sx, sy, sz = float(sz_v[0]), float(sz_v[1]), float(sz_v[2])

    # Section cut slices around section_cx along X, excluding foreground exterior wall
    if view_kind == "section":
        if raw_part in ("plinth", "greenery", "gate", "water") and abs(x - section_cx) > section_half_w + 1.5:
            return None
        if kind in ("box", "cylinder", "curved_corner_slab"):
            if x + sx * 0.5 < section_cx - section_half_w or x - sx * 0.5 > section_cx + section_half_w:
                return None

    def _map_uv(px: float, pz: float) -> tuple[float, float]:
        if view_kind == "front":
            return px, pz
        if view_kind == "rear":
            return -px, -pz
        if view_kind == "right":
            return -pz, px
        if view_kind == "left":
            return pz, -px
        # section A-A looking left -> right along X toward +X (horizontal axis u = -pz front on left, rear on right)
        return -pz, px

    if kind in ("hip_roof", "gable_roof"):
        # Note for roofs: `el['pos'][1]` is base Y (`y0`), height is `sy`
        y0 = y
        y1 = y + sy
        u_c, depth_c = _map_uv(x, z)
        half_u = (sx if view_kind in ("front", "rear") else sz) * 0.5
        if kind == "gable_roof":
            ridge_axis = str(el.get("ridgeAxis") or "x").lower()
            is_flat_ridge_view = (ridge_axis == "x" and view_kind in ("front", "rear")) or (
                ridge_axis == "z" and view_kind in ("left", "right", "section")
            )
            pts = (
                [(u_c - half_u, y0), (u_c + half_u, y0), (u_c + half_u, y1), (u_c - half_u, y1)]
                if is_flat_ridge_view
                else [(u_c - half_u, y0), (u_c + half_u, y0), (u_c, y1)]
            )
        else:
            top_u = max(0.25, half_u * 0.36)
            pts = [(u_c - half_u, y0), (u_c + half_u, y0), (u_c + top_u, y1), (u_c - top_u, y1)]
        return [{"pts": pts, "depth": depth_c + 2.0, "mk": mk, "partId": raw_part, "colorHex": color_hex}]

    # Standard box/cylinder projected AABB rectangle in `(u, y)`
    u0, _ = _map_uv(x - sx * 0.5, z - sz * 0.5)
    u1, _ = _map_uv(x + sx * 0.5, z + sz * 0.5)
    u2, _ = _map_uv(x - sx * 0.5, z + sz * 0.5)
    u3, _ = _map_uv(x + sx * 0.5, z - sz * 0.5)
    umin, umax = min(u0, u1, u2, u3), max(u0, u1, u2, u3)
    _, depth_c = _map_uv(x, z)
    ymin, ymax = y - sy * 0.5, y + sy * 0.5
    return [{
        "pts": [(umin, ymin), (umax, ymin), (umax, ymax), (umin, ymax)],
        "depth": depth_c + (0.4 if raw_part in ("window", "door", "frame", "interior", "stairs") else 0.0),
        "mk": mk,
        "partId": raw_part,
        "colorHex": color_hex,
    }]


def _collect_view_primitives(
    bp: dict[str, Any],
    view_kind: str,
) -> tuple[list[dict[str, Any]], float, float, float, float]:
    elems = bp.get("elements") or []
    pc = bp.get("primaryCore") or {}
    sec_cx = float(pc.get("cx") or 0.0)
    sec_hw = max(1.6, float(pc.get("sx") or bp.get("width") or 4.5) * 0.44)

    prims: list[dict[str, Any]] = []
    for el in elems:
        p = _project_element_polys(el, view_kind, sec_cx, sec_hw)
        if p:
            prims.extend(p)

    # Also project structural footings / trusses on section cut
    if view_kind == "section":
        ws = bp.get("wingStructure") or {}
        for tr in ws.get("roofTrusses") or []:
            if isinstance(tr, dict):
                p0 = tr.get("a") or [0, 0, 0]
                p1 = tr.get("b") or [0, 0, 0]
            elif isinstance(tr, (list, tuple)) and len(tr) >= 2:
                p0, p1 = tr[0], tr[1]
            else:
                continue
            if abs(float(p0[0]) - sec_cx) <= sec_hw + 0.6:
                u0, u1 = -float(p0[2]), -float(p1[2])
                y0, y1 = float(p0[1]), float(p1[1])
                prims.append({
                    "pts": [(min(u0, u1) - 0.03, min(y0, y1)), (max(u0, u1) + 0.03, max(y0, y1) + 0.04)],
                    "is_line": True,
                    "line_pts": [(u0, y0), (u1, y1)],
                    "depth": 9.0,
                    "mk": "frame",
                    "partId": "truss",
                    "colorHex": "#B45309",
                })

    prims.sort(key=lambda d: (1 if d["partId"] in ("interior", "stairs", "truss") else 0, float(d.get("depth") or 0.0)))
    all_u = [pt[0] for pr in prims for pt in (pr.get("line_pts") or pr["pts"])] or [-5.0, 5.0]
    all_y = [pt[1] for pr in prims for pt in (pr.get("line_pts") or pr["pts"])] or [0.0, 7.0]
    return prims, min(all_u), max(all_u), min(0.0, min(all_y)), max(all_y)


def _render_view_svg(
    prims: list[dict[str, Any]],
    bounds: tuple[float, float, float, float],
    title: str,
    code: str,
    project_name: str,
    floors: int,
    floor_h: float,
    storey_elevs: list[float] | None = None,
) -> str:
    W, H = 1200, 760
    pad_l, pad_r, pad_t, pad_b = 110, 120, 75, 130
    umin, umax, ymin, ymax = bounds
    span_u = max(2.0, umax - umin)
    span_y = max(2.0, ymax - ymin)
    scale = min((W - pad_l - pad_r) / span_u, (H - pad_t - pad_b) / span_y)
    ox = pad_l + ((W - pad_l - pad_r) - span_u * scale) * 0.5 - umin * scale
    gy = H - pad_b + ymin * scale

    def sx(u: float) -> float:
        return round(ox + u * scale, 2)

    def sy(y: float) -> float:
        return round(gy - y * scale, 2)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        '<rect x="0" y="0" width="1200" height="760" fill="#FDFCF9"/>',
        '<rect x="18" y="18" width="1164" height="724" fill="none" stroke="#1E293B" stroke-width="2"/>',
        '<rect x="24" y="24" width="1152" height="712" fill="none" stroke="#64748B" stroke-width="0.75"/>',
        f'<line x1="65" y1="{sy(0.0)}" x2="1125" y2="{sy(0.0)}" stroke="#0F172A" stroke-width="2.2"/>',
    ]

    for pr in prims:
        if pr.get("is_line"):
            (au, ay), (bu, by) = pr["line_pts"]
            parts.append(
                f'<line x1="{sx(au)}" y1="{sy(ay)}" x2="{sx(bu)}" y2="{sy(by)}" stroke="{pr.get("colorHex") or "#B45309"}" stroke-width="1.8"/>'
            )
            continue
        fill = pr.get("colorHex") or _MAT_FILL_COLORS.get(pr["mk"], "#F2EFE9")
        stroke_w = "0.7" if pr["partId"] in ("interior", "stairs", "frame") else "1.15"
        pts_str = " ".join(f"{sx(u)},{sy(y)}" for u, y in pr["pts"])
        parts.append(
            f'<polygon points="{pts_str}" fill="{fill}" fill-opacity="0.92" stroke="#1E293B" stroke-width="{stroke_w}"/>'
        )

    # Elevation / Level Datum markers
    plinth_y = 0.20
    parts.append(f'<line x1="55" y1="{sy(0.0)}" x2="{sx(umin) - 10}" y2="{sy(0.0)}" stroke="#94A3B8" stroke-dasharray="4 4"/>')
    parts.append(f'<text x="34" y="{sy(0.0) - 4}" font-family="sans-serif" font-size="11" fill="#0F172A">±0.000</text>')
    elev_list = storey_elevs if storey_elevs else [plinth_y + f_idx * floor_h for f_idx in range(1, floors + 1)]
    for fy in elev_list:
        parts.append(f'<line x1="{sx(umax) + 8}" y1="{sy(fy)}" x2="1135" y2="{sy(fy)}" stroke="#94A3B8" stroke-dasharray="5 4"/>')
        parts.append(f'<text x="1080" y="{sy(fy) - 4}" font-family="sans-serif" font-size="11" font-weight="600" fill="#1E293B">+{fy:.2f}m</text>')

    # Overall Width Dimension Line
    dim_y = sy(0.0) + 34
    parts.append(f'<line x1="{sx(umin)}" y1="{dim_y}" x2="{sx(umax)}" y2="{dim_y}" stroke="#0F172A" stroke-width="1.1"/>')
    parts.append(f'<line x1="{sx(umin)}" y1="{sy(0.0) + 4}" x2="{sx(umin)}" y2="{dim_y + 8}" stroke="#475569" stroke-width="0.9"/>')
    parts.append(f'<line x1="{sx(umax)}" y1="{sy(0.0) + 4}" x2="{sx(umax)}" y2="{dim_y + 8}" stroke="#475569" stroke-width="0.9"/>')
    parts.append(
        f'<text x="{round((sx(umin) + sx(umax)) * 0.5, 1)}" y="{dim_y - 6}" text-anchor="middle" font-family="sans-serif" font-size="13" font-weight="700" fill="#0F172A">{int(round(span_u * 1000))} mm</text>'
    )

    # TCVN Title Block bottom-right
    parts.append('<rect x="760" y="654" width="416" height="82" fill="#F8FAFC" stroke="#1E293B" stroke-width="1.4"/>')
    parts.append(f'<text x="774" y="678" font-family="sans-serif" font-size="15" font-weight="700" fill="#0F172A">{html.escape(code)} · {html.escape(title)}</text>')
    parts.append(f'<text x="774" y="700" font-family="sans-serif" font-size="12" fill="#334155">Công trình: {html.escape(project_name)} · Đồng bộ 1:1 OpenBIM 3D</text>')
    parts.append('<text x="774" y="721" font-family="sans-serif" font-size="11" fill="#64748B">TCVN 5574 / ISO 19650 · Tỉ lệ: Fit A3 · AI Architect OpenBIM Engine</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _draw_panel_on_sheet(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    prims: list[dict[str, Any]],
    bounds: tuple[float, float, float, float],
    rect: tuple[int, int, int, int],
    label: str,
) -> None:
    x0, y0, x1, y1 = rect
    draw.rectangle((x0, y0, x1, y1), fill=(252, 251, 248), outline=(51, 65, 85), width=2)
    draw.rectangle((x0, y0, x1, y0 + 30), fill=(30, 41, 59))
    draw.text((x0 + 12, y0 + 7), _ascii_label(label), fill=(248, 250, 252), font=font)

    umin, umax, ymin, ymax = bounds
    span_u = max(2.0, umax - umin)
    span_y = max(2.0, ymax - ymin)
    pw, ph = (x1 - x0) - 56, (y1 - y0) - 84
    sc = min(pw / span_u, ph / span_y)
    ox = x0 + 28 + (pw - span_u * sc) * 0.5 - umin * sc
    gy = y1 - 36 + ymin * sc

    # Ground line
    draw.line((x0 + 16, gy, x1 - 16, gy), fill=(15, 23, 42), width=3)

    for pr in prims:
        if pr.get("is_line"):
            (au, ay), (bu, by) = pr["line_pts"]
            draw.line((ox + au * sc, gy - ay * sc, ox + bu * sc, gy - by * sc), fill=(180, 83, 9), width=2)
            continue
        rgb = _hex_to_rgb(pr.get("colorHex"), _MAT_RGB_COLORS.get(pr["mk"], (242, 239, 233)))
        poly = [(round(ox + u * sc), round(gy - y * sc)) for u, y in pr["pts"]]
        if len(poly) >= 3:
            draw.polygon(poly, fill=rgb, outline=(30, 41, 59))

    # Bottom dimension badge
    draw.text(
        (x0 + 16, y1 - 24),
        f"Rong: {int(round(span_u * 1000))} mm | Cao dinh: {ymax:.2f} m",
        fill=(30, 41, 59),
        font=font,
    )


def _draw_floorplan_panel_on_sheet(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    bp: dict[str, Any],
    spec: dict[str, Any],
    rect: tuple[int, int, int, int],
    label: str,
) -> None:
    x0, y0, x1, y1 = rect
    draw.rectangle((x0, y0, x1, y1), fill=(252, 251, 248), outline=(51, 65, 85), width=2)
    draw.rectangle((x0, y0, x1, y0 + 30), fill=(30, 41, 59))
    draw.text((x0 + 12, y0 + 7), _ascii_label(label), fill=(248, 250, 252), font=font)

    site = spec.get("site") or {}
    sw = max(4.0, float(site.get("width_mm") or bp.get("width") * 1000) / 1000.0)
    sd = max(6.0, float(site.get("depth_mm") or bp.get("depth") * 1000) / 1000.0)
    pw, ph = (x1 - x0) - 64, (y1 - y0) - 80
    sc = min(pw / (sw + 2.0), ph / (sd + 2.0))
    ox = x0 + 32 + (pw - sw * sc) * 0.5
    oy = y0 + 46 + (ph - sd * sc) * 0.5

    # Site boundary dashed box
    draw.rectangle((ox, oy, ox + sw * sc, oy + sd * sc), outline=(148, 163, 184), width=2)

    # Blueprint multi-volume floor 1 walls + zones projected top-down
    cx_site, cy_site = sw * 0.5, sd * 0.5
    for zn in bp.get("floorplanZones") or []:
        r = zn.get("rectM")
        if isinstance(r, list) and len(r) >= 4:
            zx, zy, zw, zd = float(r[0]), float(r[1]), float(r[2]), float(r[3])
        else:
            zx = float(zn.get("x") or 0.0)
            zy = float(zn.get("y") or 0.0)
            zw = float(zn.get("w") or 2.0)
            zd = float(zn.get("h") or 2.0)
        fill_c = (186, 230, 253) if zn.get("kind") == "pool" else (241, 245, 249)
        draw.rectangle((ox + zx * sc, oy + zy * sc, ox + (zx + zw) * sc, oy + (zy + zd) * sc), fill=fill_c, outline=(100, 116, 139), width=1)

    for el in bp.get("elements") or []:
        if el.get("floor") != 1:
            continue
        pid = str(el.get("partId") or "")
        if pid not in ("wall", "door", "window", "stairs", "interior"):
            continue
        pos = el.get("pos") or [0, 0, 0]
        sz = el.get("size") or [0.5, 0.5, 0.5]
        px0 = ox + (cx_site + float(pos[0]) - float(sz[0]) * 0.5) * sc
        px1 = ox + (cx_site + float(pos[0]) + float(sz[0]) * 0.5) * sc
        pz0 = oy + (cy_site - (float(pos[2]) + float(sz[2]) * 0.5)) * sc
        pz1 = oy + (cy_site - (float(pos[2]) - float(sz[2]) * 0.5)) * sc
        fill_c = (30, 41, 59) if pid == "wall" else ((14, 165, 233) if pid == "window" else (203, 175, 140))
        draw.rectangle((min(px0, px1), min(pz0, pz1), max(px0, px1), max(pz0, pz1)), fill=fill_c, outline=(51, 65, 85), width=1)

    # Structural columns
    for col in bp.get("structuralColumns2d") or []:
        if len(col) < 2:
            continue
        cx, cy = float(col[0]), float(col[1])
        px = ox + cx * sc
        py = oy + (sd - cy) * sc
        draw.rectangle((px - 4, py - 4, px + 4, py + 4), fill=(220, 38, 38))


def _write_dxf_from_views(path: str, panels: list[tuple[list[dict[str, Any]], float, float]]) -> None:
    lines = ["0", "SECTION", "2", "ENTITIES"]
    for prims, x_off, y_off in panels:
        for pr in prims:
            pts = pr.get("line_pts") or pr["pts"]
            n = len(pts)
            if n < 2:
                continue
            layer = "ROOF" if pr["partId"] == "roof" else ("OPENING" if pr["partId"] in ("window", "door") else "WALL")
            limit = 1 if pr.get("is_line") else n
            for i in range(limit):
                a = pts[i]
                b = pts[(i + 1) % n]
                lines.extend([
                    "0", "LINE", "8", layer,
                    "10", f"{round(a[0] * 1000.0 + x_off, 1)}",
                    "20", f"{round(a[1] * 1000.0 + y_off, 1)}",
                    "30", "0.0",
                    "11", f"{round(b[0] * 1000.0 + x_off, 1)}",
                    "21", f"{round(b[1] * 1000.0 + y_off, 1)}",
                    "31", "0.0",
                ])
    lines.extend(["0", "ENDSEC", "0", "EOF"])
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _save_images_as_a3_pdf(pages: list[tuple[str, str, str]], out_pdf_path: str, spec: dict[str, Any]) -> None:
    """Embed rasterized blueprint sheet PNGs onto true A3 Landscape (1190.55 x 841.89 pt) pages with unified title block."""
    from .drawings_2d import _register_pdf_fonts

    f_reg, f_bld = _register_pdf_fonts()
    c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
    _sk.attach_ledger(c)
    total = max(1, len(pages))
    for idx, (img_path, code, title) in enumerate(pages, start=1):
        meta = _sk.SheetMeta(
            code=code,
            title=title,
            discipline="Kiến trúc",
            scale_str="Theo khung hình",
            sheet_index=idx,
            total_sheets=total,
            stage="TK THI CÔNG",
            spec_notes=[
                "• Chiếu 1:1 từ mô hình 3D OpenBIM.",
                "• Đơn vị kích thước: milimét (mm).",
            ],
            approval_status="PRELIM",
        )
        _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld)
        c.drawImage(
            ImageReader(img_path),
            _sk.WORK_X0,
            _sk.WORK_Y0,
            width=_sk.WORK_W,
            height=_sk.WORK_H,
            preserveAspectRatio=True,
            anchor="c",
        )
        c.showPage()
    c.save()


def export_blueprint_technical_drawings(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Export 1-to-1 SVG, PNG sheets, A3 PDF, and R12 DXF drawings projected from `blueprint_3d`."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spath = os.path.join(rdir, "design_spec.json")
    spec = _read_json(spath, {}) or {}
    bp = spec.get("blueprint_3d")
    if not isinstance(bp, dict) or not (bp.get("elements") or []):
        return {"ok": False, "skipped": True}

    drw_dir = os.path.join(rdir, "drawings")
    sheets_dir = os.path.join(drw_dir, "sheets")
    os.makedirs(drw_dir, exist_ok=True)
    os.makedirs(sheets_dir, exist_ok=True)

    proj_name = str(spec.get("name") or bp.get("archetypeId") or "AI Architect")
    floors = int(bp.get("floors") or 1)
    floor_h = float(bp.get("floorHeight") or 3.4)
    non_roof_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    storey_elevs = [
        round(0.20 + (float(s.get("elevation_mm") or 0) + float(s.get("height_mm") or 3400)) / 1000.0, 2)
        for s in non_roof_storeys
    ] if non_roof_storeys else None

    views_spec = [
        ("front", "MD01_Mat_Dung_Truoc.svg", "MD-01", "MẶT ĐỨNG CHÍNH (TRƯỚC)"),
        ("right", "MD02_Mat_Dung_Phai.svg", "MD-02", "MẶT ĐỨNG BÊN PHẢI"),
        ("rear", "MD03_Mat_Dung_Sau.svg", "MD-03", "MẶT ĐỨNG SAU"),
        ("left", "MD04_Mat_Dung_Trai.svg", "MD-04", "MẶT ĐỨNG BÊN TRÁI"),
        ("section", "MC01_Mat_Cat_BB.svg", "MC-AA", "MẶT CẮT KIẾN TRÚC A-A"),
    ]

    proj_cache: dict[str, tuple[list[dict[str, Any]], tuple[float, float, float, float]]] = {}
    written_files: list[str] = []
    for vk, fname, code, title in views_spec:
        prims, umin, umax, ymin, ymax = _collect_view_primitives(bp, vk)
        bnds = (umin, umax, ymin, ymax)
        proj_cache[vk] = (prims, bnds)
        svg_text = _render_view_svg(prims, bnds, title, code, proj_name, floors, floor_h, storey_elevs=storey_elevs)
        out_svg = os.path.join(drw_dir, fname)
        with open(out_svg, "w", encoding="utf-8") as f:
            f.write(svg_text)
        written_files.append(out_svg)

    font = ImageFont.load_default()
    W, H = 1654, 1170

    # Sheet 1: 4 Multi-Volume Elevations (A3 Landscape)
    s1 = Image.new("RGB", (W, H), (255, 255, 255))
    d1 = ImageDraw.Draw(s1)
    d1.rectangle((24, 24, W - 24, H - 24), outline=(15, 23, 42), width=3)
    d1.text((40, 38), _ascii_label(f"KT-01 | BON MAT DUNG DONG BO 3D OPENBIM | {proj_name.upper()}"), fill=(15, 23, 42), font=font)
    _draw_panel_on_sheet(d1, font, *proj_cache["front"], (40, 74, 815, 570), "MD-01: MAT DUNG CHINH (TRUOC)")
    _draw_panel_on_sheet(d1, font, *proj_cache["rear"], (835, 74, W - 40, 570), "MD-03: MAT DUNG SAU")
    _draw_panel_on_sheet(d1, font, *proj_cache["right"], (40, 590, 815, H - 96), "MD-02: MAT DUNG BEN PHAI")
    _draw_panel_on_sheet(d1, font, *proj_cache["left"], (835, 590, W - 40, H - 96), "MD-04: MAT DUNG BEN TRAI")
    d1.rectangle((40, H - 82, W - 40, H - 36), fill=(241, 245, 249), outline=(15, 23, 42), width=2)
    d1.text((56, H - 66), _ascii_label(f"AI ARCHITECT | {proj_name} | Archetype: {bp.get('archetypeId')} | {floors} tang | OpenBIM v3"), fill=(15, 23, 42), font=font)
    s1_path = os.path.join(sheets_dir, "KT_Sheet-1.png")
    s1.save(s1_path, format="PNG")
    written_files.append(s1_path)

    # Sheet 2: Section A-A + Multi-Volume Floorplan F1
    s2 = Image.new("RGB", (W, H), (255, 255, 255))
    d2 = ImageDraw.Draw(s2)
    d2.rectangle((24, 24, W - 24, H - 24), outline=(15, 23, 42), width=3)
    d2.text((40, 38), _ascii_label(f"KT-02 | MAT CAT A-A & MAT BANG DINH VI DA THE TICH | {proj_name.upper()}"), fill=(15, 23, 42), font=font)
    _draw_panel_on_sheet(d2, font, *proj_cache["section"], (40, 74, 860, H - 96), "MC-AA: MAT CAT KIEN TRUC & VI KEO MAI / NOI THAT")
    _draw_floorplan_panel_on_sheet(d2, font, bp, spec, (880, 74, W - 40, H - 96), "MB-01: MAT BANG TANG 1 & LUOI COT TCVN")
    d2.rectangle((40, H - 82, W - 40, H - 36), fill=(241, 245, 249), outline=(15, 23, 42), width=2)
    d2.text((56, H - 66), _ascii_label(f"AI ARCHITECT | {proj_name} | Tuong rong 220mm / Thang chu U / Ket cau & MEP"), fill=(15, 23, 42), font=font)
    s2_path = os.path.join(sheets_dir, "KT_Sheet-2.png")
    s2.save(s2_path, format="PNG")
    written_files.append(s2_path)

    # A3 PDF deliverables — emit true A3 Landscape (1190.55 x 841.89 pt) via ReportLab
    kt05_pdf = os.path.join(drw_dir, "KT05_Mat_Dung_4_Huong.pdf")
    kt06_pdf = os.path.join(drw_dir, "KT06_Mat_Cat_Ngang.pdf")
    facade_bp_pdf = os.path.join(drw_dir, "Ho_So_Mat_Tien_Blueprint_A3.pdf")
    main_pdf = os.path.join(drw_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
    _save_images_as_a3_pdf(
        [(s1_path, "KT-05", "BỐN MẶT ĐỨNG ĐỒNG BỘ 3D OPENBIM")],
        kt05_pdf,
        spec,
    )
    _save_images_as_a3_pdf(
        [(s2_path, "KT-06", "MẶT CẮT A-A & MẶT BẰNG ĐỊNH VỊ ĐA THỂ TÍCH")],
        kt06_pdf,
        spec,
    )
    _save_images_as_a3_pdf(
        [
            (s1_path, "BP-01", "BỐN MẶT ĐỨNG ĐỒNG BỘ 3D OPENBIM"),
            (s2_path, "BP-02", "MẶT CẮT A-A & MẶT BẰNG ĐỊNH VỊ ĐA THỂ TÍCH"),
        ],
        facade_bp_pdf,
        spec,
    )
    written_files.extend([kt05_pdf, kt06_pdf, facade_bp_pdf])
    if not os.path.isfile(main_pdf):
        _save_images_as_a3_pdf(
            [
                (s1_path, "KT-05", "BỐN MẶT ĐỨNG ĐỒNG BỘ 3D OPENBIM"),
                (s2_path, "KT-06", "MẶT CẮT A-A & MẶT BẰNG ĐỊNH VỊ ĐA THỂ TÍCH"),
            ],
            main_pdf,
            spec,
        )
        written_files.append(main_pdf)

    # AutoCAD R12 DXF deliverables
    a03_dxf = os.path.join(drw_dir, "A03_Bon_Mat_Dung.dxf")
    a02_dxf = os.path.join(drw_dir, "A02_Mat_Dung_Va_Mat_Cat_AA.dxf")
    _write_dxf_from_views(a03_dxf, [
        (proj_cache["front"][0], 0.0, 0.0),
        (proj_cache["rear"][0], 24000.0, 0.0),
        (proj_cache["right"][0], 0.0, -18000.0),
        (proj_cache["left"][0], 24000.0, -18000.0),
    ])
    _write_dxf_from_views(a02_dxf, [
        (proj_cache["front"][0], 0.0, 0.0),
        (proj_cache["section"][0], 24000.0, 0.0),
    ])
    written_files.extend([a03_dxf, a02_dxf])

    return {
        "ok": True,
        "rev": rev,
        "filesCount": len(written_files),
        "mainPdf": main_pdf,
        "sheets": [s1_path, s2_path],
    }
