"""Architectural 2D Drawing Generator:
  1. Smart SVG Floorplans (`data-guid` + switchable CSS: `technical-tcvn`, `presentation-pastel`, `audit-heatmap`)
  2. Layered AutoCAD DXF (`ezdxf` R2010 UTF-8, `AL2` standard layers)
  3. Multi-Sheet A3 Construction Drawing Set PDF (`ReportLab` + Vietnamese `NotoSans` TTF) + High-DPI Sheet PNGs.
"""
import datetime
import html
import json
import math
import os
import ezdxf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas
from .cad_symbols_2d import (
    door_hinge_frame,
    chair_polygons_mm,
    draw_3tier_dimensions_pdf,
    draw_door_swing_pdf,
    draw_fixture_symbol_pdf,
    draw_level_marker_pdf,
    find_clear_label_pos_pdf,
    svg_fixture_symbol,
    wrap_text_lines_pdf,
)
from .drawings_mep_struct import append_mep_and_struct_pdf_sheets, generate_mep_and_struct_dxfs
from .glazing import opening_bays
from .lib_store import load_catalog, load_templates
from .sheet_scale import denom_of, draw_scale_bar, scale_label, snap_scale
from .stair_studio import stair_plan_parts, stair_solid_boxes_mm


def _find_ttf(bold=False):
    candidates = (
        ["/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def _register_pdf_fonts():
    reg = _find_ttf(False)
    bld = _find_ttf(True)
    if reg and "VNRegular" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("VNRegular", reg))
    if bld and "VNBold" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("VNBold", bld))
    return ("VNRegular" if reg else "Helvetica", "VNBold" if bld else "Helvetica-Bold")


def _fmt_elev(elev_mm: int) -> str:
    if elev_mm == 0:
        return "±0.000"
    sign = "+" if elev_mm > 0 else "-"
    return f"{sign}{abs(elev_mm)/1000.0:.3f}"


def street_wall_openings(spec: dict, storey_id: str, max_y_mm: float = 400.0) -> list:
    """(x0, x1) in mm of openings on the horizontal wall(s) along the street edge (y ≈ 0) of one storey."""
    walls = {w["id"]: w for w in spec.get("walls") or [] if w.get("storey_id") == storey_id}
    out = []
    for o in spec.get("openings") or []:
        w = walls.get(o.get("host_wall_id"))
        if not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        if abs(float(y1) - float(y2)) > 1 or float(y1) > max_y_mm:
            continue
        off, wd = float(o.get("offset_mm") or 0), float(o.get("width_mm") or 0)
        a = float(x1) + off if x2 >= x1 else float(x1) - off - wd
        out.append((a, a + wd))
    return sorted(out)


def opening_schedule_rows(spec: dict, catalog_items: dict) -> list:
    """Door/window schedule grouped by type (kind, sku, W, H, sill): mark Đn (cửa đi) / Sn (cửa sổ), storeys, count."""
    st_name = {s["id"]: s.get("short_name") or s["id"] for s in spec.get("storeys") or []}
    groups = {}
    for o in spec.get("openings") or []:
        kind = "door" if o.get("kind") == "door" else "window"
        key = (kind, o.get("sku") or "", int(o.get("width_mm") or 0), int(o.get("height_mm") or 0),
               int(o.get("sill_height_mm") or 0) if kind == "window" else 0)
        g = groups.setdefault(key, {"ids": [], "storeys": []})
        g["ids"].append(o["id"])
        if o.get("storey_id") not in g["storeys"]:
            g["storeys"].append(o.get("storey_id"))
    rows, n = [], {"door": 0, "window": 0}
    for key in sorted(groups, key=lambda k: (k[0] != "door", -k[2] * k[3], k[1])):
        kind, sku, w, h, sill = key
        n[kind] += 1
        it = catalog_items.get(sku) or {}
        rows.append({"mark": ("Đ" if kind == "door" else "S") + str(n[kind]), "kind": kind, "sku": sku,
                     "name": it.get("name") or sku, "width_mm": w, "height_mm": h, "sill_mm": sill if kind == "window" else None,
                     "storeys": [st_name.get(s, s) for s in groups[key]["storeys"]], "count": len(groups[key]["ids"]),
                     "ids": groups[key]["ids"], "interior_glazing": bool(it.get("interior_glazing"))})
    return rows


def write_opening_schedule_csv(spec: dict, catalog_items: dict, path: str) -> str:
    """Full door/window schedule as CSV (UTF-8 BOM so Excel shows Vietnamese correctly)."""
    import csv
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["ky_hieu", "loai", "sku", "ten", "rong_mm", "cao_mm", "bau_mm", "tang", "so_luong", "kinh_trong_nha", "ma_cau_kien"])
        for r in opening_schedule_rows(spec, catalog_items):
            wr.writerow([r["mark"], "cua_di" if r["kind"] == "door" else "cua_so", r["sku"], r["name"], r["width_mm"], r["height_mm"],
                         "" if r["sill_mm"] is None else r["sill_mm"], " ".join(r["storeys"]), r["count"],
                         1 if r["interior_glazing"] else 0, " ".join(r["ids"])])
    return path


def generate_smart_svg_floorplans(spec: dict, out_dir: str, company_dir: str = None) -> list:
    """Export Smart SVG floorplans for each storey, with `data-guid` on every BIM element and 3 CSS stylesheet themes."""
    os.makedirs(out_dir, exist_ok=True)
    cat = load_catalog(company_dir)["items"]
    tpl = load_templates()
    themes = tpl["themes"]

    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    scale = 0.045  # 1mm = 0.045px -> 5000x18000mm = 225x810px + margins
    pad_x, pad_y = 115.0, 95.0
    svg_w = W * scale + pad_x * 2.0
    svg_h = D * scale + pad_y * 2.0

    # Map screen coordinates: Y=0 is street front (bottom of plan!), Y=D is rear (top of plan!)
    def sx(x_mm):
        return pad_x + x_mm * scale

    def sy(y_mm):
        return pad_y + (D - y_mm) * scale

    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    saved_svgs = []

    for st in spec.get("storeys") or []:
        sid = st["id"]
        st_spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid]
        st_walls = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
        st_cols = [c for c in (spec.get("columns") or []) if c.get("storey_id") == sid]
        st_ops = [op for op in (spec.get("openings") or []) if op.get("storey_id") == sid]
        st_stairs = [s for s in (spec.get("stairs") or []) if s.get("storey_id") == sid]
        st_fx = [fx for fx in (spec.get("fixtures") or []) if fx.get("storey_id") == sid]

        for theme_name, css_text in themes.items():
            # Save primary pastel + technical per storey, heatmap for F1
            if theme_name == "audit-heatmap" and sid != "F1":
                continue
            lines = [
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" width="{svg_w:.0f}" height="{svg_h:.0f}" data-storey="{sid}" data-theme="{theme_name}">',
                f"<style>{css_text}</style>",
                f'<text x="{svg_w/2:.1f}" y="28" text-anchor="middle" class="room-label" style="font-size:13px">{html.escape(st.get("name", sid))} ({_fmt_elev(st["elevation_mm"])})</text>',
            ]

            # Grid lines X & Y
            grids = spec.get("grids") or {}
            for gx in grids.get("x_axes") or []:
                xp = sx(gx["coord_mm"])
                lines.append(f'<line x1="{xp:.1f}" y1="{pad_y-28:.1f}" x2="{xp:.1f}" y2="{svg_h-pad_y+28:.1f}" class="grid-line"/>')
                lines.append(f'<circle cx="{xp:.1f}" cy="{svg_h-pad_y+42:.1f}" r="10" class="grid-bubble"/>')
                lines.append(f'<text x="{xp:.1f}" y="{svg_h-pad_y+46:.1f}" text-anchor="middle" class="dim-text" font-weight="bold">{html.escape(gx["label"])}</text>')
            for gy in grids.get("y_axes") or []:
                yp = sy(gy["coord_mm"])
                lines.append(f'<line x1="{pad_x-28:.1f}" y1="{yp:.1f}" x2="{svg_w-pad_x+28:.1f}" y2="{yp:.1f}" class="grid-line"/>')
                lines.append(f'<circle cx="{pad_x-44:.1f}" cy="{yp:.1f}" r="10" class="grid-bubble"/>')
                lines.append(f'<text x="{pad_x-44:.1f}" y="{yp+4:.1f}" text-anchor="middle" class="dim-text" font-weight="bold">{html.escape(gy["label"])}</text>')

            # Spaces
            for sp in st_spaces:
                k = sp.get("kind", "room")
                cls_extra = (
                    "space-wet" if k in ("wc", "bathroom", "laundry") else
                    "space-void" if k == "void" else
                    "space-terrace" if k in ("terrace", "balcony", "courtyard") else
                    "space-shop" if k == "dining_shop" else
                    f"space-{k}"
                )
                status_cls = f"status-{sp.get('status', 'USER_CONFIRMED')}"
                x, y, w, d = sp["rect_mm"]
                rx, ry = sx(x), sy(y + d)
                rw, rh = w * scale, d * scale
                area_m2 = (w * d) / 1e6
                lines.append(
                    f'<g data-guid="{sp["ifc_guid"]}" data-element-id="{sp["id"]}" data-ifc-class="IfcSpace">'
                    f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" class="space-poly {cls_extra} {status_cls}"/>'
                    f'<text x="{rx+rw/2:.1f}" y="{ry+rh/2-3:.1f}" text-anchor="middle" class="room-label">{html.escape(sp.get("name", sp["id"]))}</text>'
                    f'<text x="{rx+rw/2:.1f}" y="{ry+rh/2+10:.1f}" text-anchor="middle" class="room-area">{area_m2:.1f} m²</text>'
                    f"</g>"
                )

            # Stairs (both departure stairs on `sid` and arrival stairwell from storey below!)
            occ_sids = [s_o["id"] for s_o in (spec.get("storeys") or []) if not s_o.get("is_roof")]
            prev_sid_svg = occ_sids[occ_sids.index(sid) - 1] if (sid in occ_sids and occ_sids.index(sid) > 0) else None
            all_vis_stairs = [(st_i, True) for st_i in st_stairs] + [
                (st_i, False) for st_i in (spec.get("stairs") or []) if prev_sid_svg and st_i.get("storey_id") == prev_sid_svg
            ]
            for st_it, is_dep in all_vis_stairs:
                x, y, w, d = st_it["rect_mm"]
                rx, ry, rw, rh = sx(x), sy(y + d), w * scale, d * scale
                lines.append(f'<g data-guid="{st_it["ifc_guid"]}" data-element-id="{st_it["id"]}" data-ifc-class="IfcStairFlight">')
                lines.append(f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" class="stair-line"/>')
                # Treads + landings exactly as built (same geometry as the 3D model)
                _pp = stair_plan_parts(st_it, float((spec.get("site") or {}).get("width_mm") or 0) or None)
                for (lx0, ly0, lx1, ly1) in _pp["landings"]:
                    lines.append(f'<rect x="{sx(lx0):.1f}" y="{sy(ly1):.1f}" width="{(lx1 - lx0) * scale:.1f}" height="{(ly1 - ly0) * scale:.1f}" class="stair-line stair-landing"/>')
                for (tx0, ty0, tx1, ty1) in _pp["treads"]:
                    lines.append(f'<rect x="{sx(tx0):.1f}" y="{sy(ty1):.1f}" width="{(tx1 - tx0) * scale:.1f}" height="{(ty1 - ty0) * scale:.1f}" class="stair-line stair-tread"/>')
                lbl_st = "LÊN ↑" if is_dep else "XUỐNG ↓ (Ô thang)"
                lines.append(f'<text x="{rx + rw * 0.45:.1f}" y="{ry + rh * 0.52:.1f}" text-anchor="middle" class="room-area">{lbl_st}</text>')
                lines.append("</g>")

            # Fixtures & Furniture (LOD 350 Parametric CAD Symbols)
            for fx in st_fx:
                citem = cat.get(fx["sku"], {})
                if citem.get("category") == "lighting":
                    continue
                bb = citem.get("bbox_mm", [600, 600, 750])
                rot = int(fx.get("rot_deg", 0)) % 180
                fw = bb[1] if rot == 90 else bb[0]
                fd = bb[0] if rot == 90 else bb[1]
                px, py, _ = fx["pos_mm"]
                _cp = chair_polygons_mm(fx, citem)
                lines.append(
                    svg_fixture_symbol(
                        fx["ifc_guid"], fx["id"], fx["sku"], citem,
                        sx(px), sy(py), fw * scale, fd * scale,
                        chair_polys_px=[[(sx(x), sy(y)) for x, y in poly] for poly in _cp] if _cp else None,
                    )
                )

            # Walls
            for w in st_walls:
                x1, y1 = w["start_mm"]
                x2, y2 = w["end_mm"]
                t = w.get("thickness_mm", 100)
                yaw = math.atan2(y2 - y1, x2 - x1)
                nx, ny = -math.sin(yaw) * (t / 2.0), math.cos(yaw) * (t / 2.0)
                pts = [
                    (sx(x1 + nx), sy(y1 + ny)),
                    (sx(x2 + nx), sy(y2 + ny)),
                    (sx(x2 - nx), sy(y2 - ny)),
                    (sx(x1 - nx), sy(y1 - ny)),
                ]
                p_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
                st_cls = f"status-{w.get('status', 'USER_CONFIRMED')}"
                lines.append(f'<polygon data-guid="{w["ifc_guid"]}" data-element-id="{w["id"]}" data-ifc-class="IfcWall" points="{p_str}" class="wall-cut {st_cls}"/>')

            # Columns
            for col in st_cols:
                cx, cy = col["center_mm"]
                cw, cd = col["size_mm"]
                lines.append(
                    f'<rect data-guid="{col["ifc_guid"]}" data-element-id="{col["id"]}" data-ifc-class="IfcColumn" '
                    f'x="{sx(cx-cw/2):.1f}" y="{sy(cy+cd/2):.1f}" width="{cw*scale:.1f}" height="{cd*scale:.1f}" class="col-cut"/>'
                )

            # Doors & Windows
            for op in st_ops:
                hw = walls_by_id.get(op["host_wall_id"])
                if not hw:
                    continue
                sku_d = cat.get(op["sku"], {})
                ow = float(op.get("width_mm") or sku_d.get("width_mm") or 900)
                x1, y1 = hw["start_mm"]
                x2, y2 = hw["end_mm"]
                yaw = math.atan2(y2 - y1, x2 - x1)
                ux, uy = math.cos(yaw), math.sin(yaw)
                ox1, oy1 = x1 + ux * op["offset_mm"], y1 + uy * op["offset_mm"]
                ox2, oy2 = ox1 + ux * ow, oy1 + uy * ow
                if op["kind"] == "window":
                    lines.append(
                        f'<line data-guid="{op["ifc_guid"]}" data-element-id="{op["id"]}" '
                        f'x1="{sx(ox1):.1f}" y1="{sy(oy1):.1f}" x2="{sx(ox2):.1f}" y2="{sy(oy2):.1f}" class="win-frame" stroke-width="5"/>'
                    )
                else:
                    leaf = float(op.get("swing_leaf_width_mm") if "swing_leaf_width_mm" in op else sku_d.get("swing_leaf_width_mm", 0))
                    lines.append(f'<g data-guid="{op["ifc_guid"]}" data-element-id="{op["id"]}" data-ifc-class="IfcDoor">')
                    lines.append(f'<line x1="{sx(ox1):.1f}" y1="{sy(oy1):.1f}" x2="{sx(ox2):.1f}" y2="{sy(oy2):.1f}" stroke="#ffffff" stroke-width="5"/>')
                    if leaf > 50:
                        (hx_, hy_), _fp, hux, huy, hsw = door_hinge_frame(op, (ox1, oy1), (ox2, oy2), ux, uy)
                        nx_d, ny_d = (-huy, hux) if hsw == "in_pos" else (huy, -hux)
                        lx, ly = hx_ + nx_d * leaf, hy_ + ny_d * leaf
                        tx, ty = hx_ + hux * leaf, hy_ + huy * leaf
                        lines.append(f'<line x1="{sx(hx_):.1f}" y1="{sy(hy_):.1f}" x2="{sx(lx):.1f}" y2="{sy(ly):.1f}" class="door-leaf"/>')
                        r_px = leaf * scale
                        # world CCW from open leaf to closed leaf = clockwise on screen (y flipped) -> sweep 1
                        sweep = 1 if (lx - hx_) * (ty - hy_) - (ly - hy_) * (tx - hx_) > 0 else 0
                        lines.append(f'<path d="M {sx(lx):.1f} {sy(ly):.1f} A {r_px:.1f} {r_px:.1f} 0 0 {sweep} {sx(tx):.1f} {sy(ty):.1f}" class="door-arc"/>')
                    else:
                        lines.append(f'<line x1="{sx(ox1):.1f}" y1="{sy(oy1):.1f}" x2="{sx(ox2):.1f}" y2="{sy(oy2):.1f}" class="door-leaf"/>')
                    lines.append("</g>")

            # Overall Dimensions
            dx_y = svg_h - pad_y + 18
            lines.append(f'<line x1="{sx(0):.1f}" y1="{dx_y:.1f}" x2="{sx(W):.1f}" y2="{dx_y:.1f}" class="dim-line"/>')
            lines.append(f'<text x="{sx(W/2):.1f}" y="{dx_y-4:.1f}" text-anchor="middle" class="dim-text">{int(W)} mm (Mặt tiền phố)</text>')

            dy_x = svg_w - pad_x + 22
            lines.append(f'<line x1="{dy_x:.1f}" y1="{sy(0):.1f}" x2="{dy_x:.1f}" y2="{sy(D):.1f}" class="dim-line"/>')
            lines.append(f'<text x="{dy_x+12:.1f}" y="{sy(D/2):.1f}" text-anchor="middle" transform="rotate(-90 {dy_x+12:.1f} {sy(D/2):.1f})" class="dim-text">Tổng dài lô đất {int(D)} mm</text>')

            lines.append("</svg>")
            fname = f"plan_{sid}_{theme_name}.svg"
            fpath = os.path.join(out_dir, fname)
            with open(fpath, "w", encoding="utf-8") as fsvg:
                fsvg.write("\n".join(lines))
            saved_svgs.append(fpath)

    return saved_svgs


def generate_dxf_drawings(spec: dict, out_dir: str, company_dir: str = None) -> list:
    """Export layered 1:1 millimeter AutoCAD `R2010` `.dxf` files (`A01_Mat_Bang_Cac_Tang.dxf` & `A02_Mat_Dung_Mat_Cat.dxf`)."""
    os.makedirs(out_dir, exist_ok=True)
    cat = load_catalog(company_dir)["items"]
    tpl = load_templates()

    def _init_doc():
        doc = ezdxf.new("R2010")
        doc.units = ezdxf.units.MM
        for ly in tpl["layers"]:
            if ly["name"] not in doc.layers:
                doc.layers.add(name=ly["name"], color=int(ly["color_aci"]))
        if "A-ROOF" not in doc.layers:
            doc.layers.add(name="A-ROOF", color=1)
        if "A-SITE-SETBACK" not in doc.layers:
            doc.layers.add(name="A-SITE-SETBACK", color=1)
        return doc

    # ---- File 1: All Storey Floorplans side-by-side in millimeters ----
    doc1 = _init_doc()
    msp1 = doc1.modelspace()
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    site_poly = site.get("polygon_mm") or [[0, 0], [W, 0], [W, D], [0, D]]
    buildable_poly = site.get("buildable_polygon_mm")
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    grids = spec.get("grids") or {}

    for s_idx, st in enumerate(spec.get("storeys") or []):
        sid = st["id"]
        ox = s_idx * (W + 3500.0)
        # Lot boundary (supports polygonal/VN-2000 lots)
        msp1.add_lwpolyline([(ox + pt[0], pt[1]) for pt in site_poly], close=True, dxfattribs={"layer": "A-SITE"})
        if buildable_poly and site.get("is_irregular_lot"):
            msp1.add_lwpolyline([(ox + pt[0], pt[1]) for pt in buildable_poly], close=True, dxfattribs={"layer": "A-SITE-SETBACK"})
        msp1.add_text(f"{st.get('name', sid)} ({_fmt_elev(st['elevation_mm'])})", dxfattribs={"layer": "A-TITL", "height": 260}).set_placement((ox + 200, -900))

        # Grids
        for gx in grids.get("x_axes") or []:
            x = ox + gx["coord_mm"]
            msp1.add_line((x, -500), (x, D + 500), dxfattribs={"layer": "A-GRID"})
            msp1.add_circle((x, -750), 220, dxfattribs={"layer": "A-GRID"})
            msp1.add_text(gx["label"], dxfattribs={"layer": "A-GRID", "height": 180}).set_placement((x - 60, -830))
        for gy in grids.get("y_axes") or []:
            y = gy["coord_mm"]
            msp1.add_line((ox - 500, y), (ox + W + 500, y), dxfattribs={"layer": "A-GRID"})
            msp1.add_circle((ox - 750, y), 220, dxfattribs={"layer": "A-GRID"})
            msp1.add_text(gy["label"], dxfattribs={"layer": "A-GRID", "height": 180}).set_placement((ox - 820, y - 70))

        # Walls
        for w in (spec.get("walls") or []):
            if w["storey_id"] != sid:
                continue
            x1, y1 = w["start_mm"]
            x2, y2 = w["end_mm"]
            t = w.get("thickness_mm", 100)
            yaw = math.atan2(y2 - y1, x2 - x1)
            nx, ny = -math.sin(yaw) * (t / 2.0), math.cos(yaw) * (t / 2.0)
            pts = [(ox + x1 + nx, y1 + ny), (ox + x2 + nx, y2 + ny), (ox + x2 - nx, y2 - ny), (ox + x1 - nx, y1 - ny)]
            msp1.add_lwpolyline(pts, close=True, dxfattribs={"layer": "A-WALL-CUT"})

        # Columns
        for col in (spec.get("columns") or []):
            if col["storey_id"] != sid:
                continue
            cx, cy = col["center_mm"]
            cw, cd = col["size_mm"]
            msp1.add_lwpolyline([
                (ox + cx - cw / 2, cy - cd / 2), (ox + cx + cw / 2, cy - cd / 2),
                (ox + cx + cw / 2, cy + cd / 2), (ox + cx - cw / 2, cy + cd / 2),
            ], close=True, dxfattribs={"layer": "A-COLS"})

        # Openings (Doors + 90 deg arcs / Windows)
        for op in (spec.get("openings") or []):
            if op["storey_id"] != sid:
                continue
            hw = walls_by_id.get(op["host_wall_id"])
            if not hw:
                continue
            sku_d = cat.get(op["sku"], {})
            ow = float(op.get("width_mm") or sku_d.get("width_mm") or 900)
            x1, y1 = hw["start_mm"]
            x2, y2 = hw["end_mm"]
            yaw = math.atan2(y2 - y1, x2 - x1)
            ux, uy = math.cos(yaw), math.sin(yaw)
            px1, py1 = ox + x1 + ux * op["offset_mm"], y1 + uy * op["offset_mm"]
            px2, py2 = px1 + ux * ow, py1 + uy * ow
            lyr = "A-DOOR" if op["kind"] == "door" else "A-WIND"
            msp1.add_line((px1, py1), (px2, py2), dxfattribs={"layer": lyr})
            leaf = float(op.get("swing_leaf_width_mm") if "swing_leaf_width_mm" in op else sku_d.get("swing_leaf_width_mm", 0))
            if op["kind"] == "door" and leaf > 50:
                deg0 = math.degrees(yaw)
                msp1.add_arc((px1, py1), radius=leaf, start_angle=deg0, end_angle=deg0 + 90.0, dxfattribs={"layer": "A-DOOR"})

        # Stairs
        for st_it in (spec.get("stairs") or []):
            if st_it["storey_id"] != sid:
                continue
            sx0, sy0, sw, sd = st_it["rect_mm"]
            msp1.add_lwpolyline([(ox + sx0, sy0), (ox + sx0 + sw, sy0), (ox + sx0 + sw, sy0 + sd), (ox + sx0, sy0 + sd)], close=True, dxfattribs={"layer": "A-STRS"})
            # treads + landings as built (same geometry as the 3D model and the PDF/SVG plans)
            _pp = stair_plan_parts(st_it, float((spec.get("site") or {}).get("width_mm") or 0) or None)
            for (x0, y0, x1, y1) in _pp["treads"] + _pp["landings"]:
                msp1.add_lwpolyline([(ox + x0, y0), (ox + x1, y0), (ox + x1, y1), (ox + x0, y1)], close=True, dxfattribs={"layer": "A-STRS"})

        # Room annotations
        for sp in (spec.get("spaces") or []):
            if sp["storey_id"] != sid:
                continue
            rx, ry, rw, rd = sp["rect_mm"]
            area_m2 = (rw * rd) / 1e6
            msp1.add_text(f"{sp.get('name', sp['id'])} ({area_m2:.1f}m2)", dxfattribs={"layer": "A-ANNO-ROOM", "height": 140}).set_placement((ox + rx + 180, ry + rd / 2.0))

        # Overall dimensions
        msp1.add_line((ox, -300), (ox + W, -300), dxfattribs={"layer": "A-DIMS"})
        msp1.add_text(f"{int(W)}", dxfattribs={"layer": "A-DIMS", "height": 150}).set_placement((ox + W / 2 - 200, -260))
        msp1.add_line((ox + W + 300, 0), (ox + W + 300, D), dxfattribs={"layer": "A-DIMS"})
        msp1.add_text(f"{int(D)}", dxfattribs={"layer": "A-DIMS", "height": 150}).set_placement((ox + W + 360, D / 2))

        if st.get("is_roof"):
            ext_m = spec.get("exterior") or {}
            rk = str(ext_m.get("roofKind") or (spec.get("blueprint_3d") or {}).get("roofKind") or spec.get("roof_type") or "flat").lower()
            ov = 500.0 if any(k in rk for k in ("nhật", "japanese", "hip", "thái", "thai", "ngói", "gable", "mansard")) else 150.0
            rx0, ry0 = ox - ov, float(site.get("front_setback_mm") or 0.0) - ov
            rx1, ry1 = ox + W + ov, D - float(site.get("rear_setback_mm") or 1500.0) + ov
            msp1.add_lwpolyline([(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)], close=True, dxfattribs={"layer": "A-ROOF"})
            if any(k in rk for k in ("nhật", "japanese", "hip", "thái", "thai", "ngói", "gable")):
                cy_mid = (ry0 + ry1) * 0.5
                inset = min((rx1 - rx0) * 0.35, (ry1 - ry0) * 0.35) if any(k in rk for k in ("nhật", "japanese", "hip")) else 0.0
                msp1.add_line((rx0 + inset, cy_mid), (rx1 - inset, cy_mid), dxfattribs={"layer": "A-ROOF"})
                if inset > 50.0:
                    for cx_e in (rx0, rx1):
                        rx_in = rx0 + inset if cx_e == rx0 else rx1 - inset
                        msp1.add_line((cx_e, ry0), (rx_in, cy_mid), dxfattribs={"layer": "A-ROOF"})
                        msp1.add_line((cx_e, ry1), (rx_in, cy_mid), dxfattribs={"layer": "A-ROOF"})

    dxf1_path = os.path.join(out_dir, "A01_Mat_Bang_Cac_Tang.dxf")
    doc1.saveas(dxf1_path)

    # ---- File 2: Front Elevation & Section A-A in 1:1 mm (100% Spec-Driven via elevations_2d) ----
    from . import elevations_2d as _e2d
    doc2 = _init_doc()
    msp2 = doc2.modelspace()
    elev_front = _e2d.elevation_scene(spec, "front")
    sec_planes = _e2d.section_planes(spec)
    sec_y = sec_planes[0][1] if sec_planes else (D * 0.5)
    sec_aa = _e2d.section_scene(spec, sec_y, "A-A")
    sec_ox = W + 6500.0

    def _emit_scene_dxf(scene_dict: dict, ox_shift: float) -> None:
        layer_colors = {
            "A-WALL": 7, "A-WALL-CUT": 7, "A-SLAB-CUT": 7, "A-BEYOND": 9,
            "A-WIND": 5, "A-DOOR": 30, "A-ROOF": 1, "A-FACADE": 40,
            "A-GRID": 8, "A-DIMS": 3, "A-TEXT": 7, "A-TITL": 7,
            "A-GRND": 8, "A-COLS": 8, "A-BEAM": 8, "A-STRS": 30, "A-RAIL": 4,
        }
        for prim in scene_dict.get("prims") or []:
            lyr = prim.get("layer") or "A-WALL"
            if lyr not in doc2.layers:
                doc2.layers.add(name=lyr, color=layer_colors.get(lyr, 7))
            if prim["t"] == "poly":
                pts = [(a + ox_shift, b) for a, b in prim["pts"]]
                if len(pts) >= 2:
                    msp2.add_lwpolyline(pts, close=bool(prim.get("closed", True)), dxfattribs={"layer": lyr})
            elif prim["t"] == "line":
                a, b = prim["a"], prim["b"]
                msp2.add_line((a[0] + ox_shift, a[1]), (b[0] + ox_shift, b[1]), dxfattribs={"layer": lyr})
            elif prim["t"] == "text":
                t_ent = msp2.add_text(str(prim["s"]), dxfattribs={"layer": lyr, "height": float(prim["size"])})
                t_ent.set_placement((prim["p"][0] + ox_shift, prim["p"][1]))

    _emit_scene_dxf(elev_front, 0.0)
    _emit_scene_dxf(sec_aa, sec_ox)
    msp2.add_text("MAT DUNG CHINH (TRUC 1)", dxfattribs={"layer": "A-TITL", "height": 240}).set_placement((400, -1250))
    msp2.add_text("MAT CAT DOC A-A (QUA CUNG THANG & GIENG TROI)", dxfattribs={"layer": "A-TITL", "height": 240}).set_placement((sec_ox + 400, -1250))

    dxf2_path = os.path.join(out_dir, "A02_Mat_Dung_Va_Mat_Cat_AA.dxf")
    doc2.saveas(dxf2_path)
    extra_dxfs = generate_mep_and_struct_dxfs(spec, out_dir, _init_doc)
    all_dxfs = [dxf1_path, dxf2_path] + list(extra_dxfs or [])

    audit_records = []
    for p_dxf in all_dxfs:
        if not os.path.isfile(p_dxf):
            continue
        checked = ezdxf.readfile(p_dxf)
        aud = checked.audit()
        audit_records.append({
            "file": os.path.basename(p_dxf),
            "entities": len(checked.modelspace()),
            "layers": len(checked.layers),
            "errors": len(aud.errors),
            "fixes": len(aud.fixes),
        })
    with open(os.path.join(out_dir, "dxf_audit.json"), "w", encoding="utf-8") as af:
        json.dump(
            {
                "files_checked": len(audit_records),
                "total_errors": sum(r["errors"] for r in audit_records),
                "files": audit_records,
            },
            af,
            ensure_ascii=False,
            indent=2,
        )
    return all_dxfs


def _draw_built_stair_pdf(c, st_it: dict, spec: dict, sc: float, ox_pt: float, oy_pt: float) -> None:
    """Landings (grey) and every tread outline exactly as built — stair_plan_parts, the geometry the 3D model uses."""
    from reportlab.lib import colors
    pp = stair_plan_parts(st_it, float((spec.get("site") or {}).get("width_mm") or 0) or None)
    c.setFillColor(colors.HexColor("#E2E8F0"))
    for (x0, y0, x1, y1) in pp["landings"]:
        c.rect(ox_pt + x0 * sc, oy_pt + y0 * sc, (x1 - x0) * sc, (y1 - y0) * sc, fill=1, stroke=1)
    c.setLineWidth(0.45)
    for (x0, y0, x1, y1) in pp["treads"]:
        c.rect(ox_pt + x0 * sc, oy_pt + y0 * sc, (x1 - x0) * sc, (y1 - y0) * sc, fill=0, stroke=1)


def generate_pdf_and_png_sheets(spec: dict, qto_data: dict, est_data: dict, check_data: dict, out_dir: str, company_dir: str = None) -> dict:
    """Generate a 4-sheet A3 Architectural Construction Drawing Package (`Ho_So_Ban_Ve_Kien_Truc_A3.pdf`)
    plus crisp high-resolution PNG sheet images (`drawings/sheets/KT01..KT04.png`) for visual inspection.
    """
    os.makedirs(out_dir, exist_ok=True)
    sheets_png_dir = os.path.join(out_dir, "sheets")
    os.makedirs(sheets_png_dir, exist_ok=True)

    f_reg, f_bld = _register_pdf_fonts()
    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
    pw, ph = landscape(A3)  # 1190.55 x 841.89 pt
    tb_x_pt = pw - 253  # left edge of the right-hand title-block column
    c = pdf_canvas.Canvas(pdf_path, pagesize=(pw, ph))

    cat = load_catalog(company_dir)["items"]
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    rear_sb = float(site.get("rear_setback_mm", 1500))
    write_opening_schedule_csv(spec, cat, os.path.join(out_dir, "opening_schedule.csv"))
    build_d = D - rear_sb
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}

    # Every sheet records the label it prints and every scale it really draws with, so tests can prove they match.
    sheet_scale_log = []

    def _record_scale(sc_used: float):
        if sheet_scale_log:
            sheet_scale_log[-1]["drawn_denoms"].append(round(denom_of(sc_used), 3))

    def _draw_title_block(sheet_code: str, sheet_title: str, scale_str: str):
        sheet_scale_log.append({"sheet": sheet_code, "label": scale_str, "drawn_denoms": []})
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.6)
        c.rect(24, 24, pw - 48, ph - 48)
        c.setLineWidth(0.7)
        c.rect(28, 28, pw - 56, ph - 56)

        # Right-hand vertical Vietnamese architectural title block (width 225pt)
        tb_x = pw - 253
        c.setLineWidth(1.2)
        c.line(tb_x, 28, tb_x, ph - 28)

        # Warning stamp banner inside title block
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.rect(tb_x + 4, ph - 108, 221, 76, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#92400E"))
        wf_prof = str(spec.get("workflow_profile") or "studio_pro").upper()
        stamp_t = f"HỒ SƠ BIM CHUẨN KTS ({wf_prof} · LOD 350)"
        stamp_fs = 7.3  # shrink to the 221pt banner: INTERNATIONAL_HIGHRISE ran past the sheet frame
        while stamp_fs > 5.0 and c.stringWidth(stamp_t, f_bld, stamp_fs) > 207:
            stamp_fs -= 0.1
        c.setFont(f_bld, stamp_fs)
        c.drawString(tb_x + 10, ph - 44, stamp_t)
        c.setFont(f_reg, 6.7)
        c.drawString(tb_x + 10, ph - 56, f"• Kiểm định hình học & IDS: {check_data['passed']}/{check_data['total']} cổng ĐẠT")
        c.drawString(tb_x + 10, ph - 67, "• Chưa gồm thẩm tra kết cấu thép (BBS)")
        c.drawString(tb_x + 10, ph - 78, "  & khảo sát địa chất cọc móng sâu.")
        c.drawString(tb_x + 10, ph - 89, "• Kích thước đơn vị chuẩn: milimét (mm).")

        y_lines = [ph - 112, ph - 195, ph - 302, 220, 130, 75]
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.8)
        for yl in y_lines:
            c.line(tb_x, yl, pw - 28, yl)

        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 10.5)
        c.drawString(tb_x + 10, ph - 130, "AI ARCHITECT — OPENBIM")
        c.setFont(f_reg, 8.0)
        c.drawString(tb_x + 10, ph - 145, "Hệ thống Thiết kế Kiến trúc Tham số")
        c.drawString(tb_x + 10, ph - 158, "Nguồn sự thật: DesignSpec -> IFC4")
        c.drawString(tb_x + 10, ph - 172, f"Mã dự án: {spec['project_id']}")

        c.setFont(f_bld, 9.2)
        c.drawString(tb_x + 10, ph - 212, "CÔNG TRÌNH:")
        proj_lines = wrap_text_lines_pdf(spec.get("name", "CÔNG TRÌNH KIẾN TRÚC"), f_bld, 8.2, 206.0, max_lines=3)
        c.setFont(f_bld, 8.2)
        for idx_pl, pl_txt in enumerate(proj_lines):
            c.drawString(tb_x + 10, ph - 226 - idx_pl * 11.5, pl_txt)
        y_meta_start = ph - 228 - len(proj_lines) * 11.5 - 4
        c.setFont(f_reg, 7.8)
        est_tb = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None
        n_occ_tb = sum(1 for s in (spec.get("storeys") or []) if not s.get("is_roof"))
        if est_tb:
            c.drawString(tb_x + 10, y_meta_start, f"Khu đất: {est_tb['lot_area_m2']:,.0f} m² (Nhà {W/1000:.1f}×{D/1000:.1f}m)")
            c.drawString(tb_x + 10, y_meta_start - 13, f"Quy mô: {n_occ_tb} tầng + mái (Mật độ {est_tb['building_coverage_pct']:.1f}%)")
        else:
            c.drawString(tb_x + 10, y_meta_start, f"Khu đất: {W/1000:.1f}m × {D/1000:.1f}m ({W*D/1e6:.1f} m²)")
            c.drawString(tb_x + 10, y_meta_start - 13, f"Quy mô: {n_occ_tb} tầng + mái (Sân sau {rear_sb/1000:.1f}m)")
        c.drawString(tb_x + 10, y_meta_start - 26, f"Kiểm định: {check_data['passed']}/{check_data['total']} cổng ĐẠT")

        c.setFont(f_bld, 9.0)
        c.drawString(tb_x + 10, 202, "TÊN BẢN VẼ:")
        c.setFont(f_bld, 8.8)
        y_st_cur = 185
        for part_raw in sheet_title.split("\n"):
            for part_t in wrap_text_lines_pdf(part_raw, f_bld, 8.8, 206.0, max_lines=2):
                c.drawString(tb_x + 10, y_st_cur, part_t)
                y_st_cur -= 12.5

        c.setFont(f_reg, 8.0)
        c.drawString(tb_x + 10, 112, f"Tỷ lệ: {scale_str}")
        c.drawString(tb_x + 120, 112, "Đơn vị: mm")
        c.drawString(tb_x + 10, 94, f"Ngày xuất: {datetime.date.today().strftime('%d/%m/%Y')}")
        c.drawString(tb_x + 120, 94, f"Phiên bản: {spec.get('revision', 'rev1')}")

        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(tb_x + 125, 34, 96, 36, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 14)
        c.drawCentredString(tb_x + 173, 47, sheet_code)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 8.5)
        c.drawString(tb_x + 10, 48, "KÝ HIỆU BẢN VẼ:")

    _draw_title_block.record_scale = _record_scale

    def _draw_plan_on_pdf(st: dict, ox_pt: float, oy_pt: float, sc: float, scale_bar: bool = True):
        sid = st["id"]
        _record_scale(sc)
        if scale_bar:
            draw_scale_bar(c, ox_pt, oy_pt - 60, int(round(denom_of(sc))), f_reg, max_len_pt=max(60.0, min(120.0, W * sc)))
        # Plan oriented horizontally or vertically: let's draw vertically (width W horizontal, depth D vertical)!
        # Wait: D=18000mm * 0.032 = 576pt fits beautifully in 842pt height! W=5000mm * 0.032 = 160pt!
        # That means TWO or THREE full 5x18m floorplans fit side-by-side in crystal-clear 1:100 / 1:90 scale on A3 landscape!!
        st_lbl = st.get("name", sid).upper()
        if len(st_lbl) > 34:
            st_lbl = st_lbl[:33].rstrip() + "…"
        el_tag = _fmt_elev(st["elevation_mm"])
        hdr_plan = st_lbl if el_tag in st_lbl else f"{st_lbl} ({el_tag})"
        c.setFont(f_bld, 7.6)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawCentredString(ox_pt + (W * sc) / 2.0, oy_pt - 42, hdr_plan)

        # Lot boundary polygon (for irregular/VN-2000 lots + buildable setback outline)
        site_poly = site.get("polygon_mm") or [[0, 0], [W, 0], [W, D], [0, D]]
        if len(site_poly) >= 3:
            c.saveState()
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.95 if site.get("is_irregular_lot") else 0.55)
            p_site = c.beginPath()
            p_site.moveTo(ox_pt + site_poly[0][0] * sc, oy_pt + site_poly[0][1] * sc)
            for spt in site_poly[1:]:
                p_site.lineTo(ox_pt + spt[0] * sc, oy_pt + spt[1] * sc)
            p_site.close()
            c.drawPath(p_site, fill=0, stroke=1)
            bld_poly = site.get("buildable_polygon_mm") or []
            if len(bld_poly) >= 3 and site.get("is_irregular_lot"):
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(0.75)
                c.setDash(4, 2)
                p_bld = c.beginPath()
                p_bld.moveTo(ox_pt + bld_poly[0][0] * sc, oy_pt + bld_poly[0][1] * sc)
                for bpt in bld_poly[1:]:
                    p_bld.lineTo(ox_pt + bpt[0] * sc, oy_pt + bpt[1] * sc)
                p_bld.close()
                c.drawPath(p_bld, fill=0, stroke=1)
                c.setDash()
            c.restoreState()

        # Grids
        grids = spec.get("grids") or {}
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.45)
        c.setDash(5, 3)
        for gx in grids.get("x_axes") or []:
            xp = ox_pt + gx["coord_mm"] * sc
            c.line(xp, oy_pt - 14, xp, oy_pt + D * sc + 16)
            c.setDash()
            c.circle(xp, oy_pt + D * sc + 25, 7, stroke=1, fill=0)
            c.setFont(f_bld, 7.5)
            c.drawCentredString(xp, oy_pt + D * sc + 22.5, gx["label"])
            c.setDash(5, 3)
        for gy in grids.get("y_axes") or []:
            yp = oy_pt + gy["coord_mm"] * sc
            c.line(ox_pt - 16, yp, ox_pt + W * sc + 14, yp)
            c.setDash()
            c.circle(ox_pt - 25, yp, 7, stroke=1, fill=0)
            c.setFont(f_bld, 7.5)
            c.drawCentredString(ox_pt - 25, yp - 2.5, gy["label"])
            c.setDash(5, 3)
        c.setDash()

        # Spaces background fill + labels
        for sp in (spec.get("spaces") or []):
            if sp["storey_id"] != sid:
                continue
            rx, ry, rw, rd = [v * sc for v in sp["rect_mm"]]
            k = sp.get("kind", "room")
            fill_hex = (
                "#E0F2FE" if k in ("wc", "bathroom", "laundry") else
                "#ECFDF5" if k in ("terrace", "balcony", "courtyard") else
                "#FFFBEB" if k == "dining_shop" else
                "#F8FAFC"
            )
            c.setFillColor(colors.HexColor(fill_hex))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.4)
            c.rect(ox_pt + rx, oy_pt + ry, rw, rd, fill=1, stroke=1)
            if k == "void":
                c.line(ox_pt + rx, oy_pt + ry, ox_pt + rx + rw, oy_pt + ry + rd)
                c.line(ox_pt + rx + rw, oy_pt + ry, ox_pt + rx, oy_pt + ry + rd)

        # Stairs (draw both departure U-staircase on `sid` AND arrival stairwell + glass guardrail on upper floor!)
        occ_ids_pdf = [s_p["id"] for s_p in (spec.get("storeys") or []) if not s_p.get("is_roof")]
        prev_sid_pdf = occ_ids_pdf[occ_ids_pdf.index(sid) - 1] if (sid in occ_ids_pdf and occ_ids_pdf.index(sid) > 0) else None
        pdf_stairs = [(st_i, True) for st_i in (spec.get("stairs") or []) if st_i["storey_id"] == sid] + [
            (st_i, False) for st_i in (spec.get("stairs") or []) if prev_sid_pdf and st_i["storey_id"] == prev_sid_pdf
        ]
        # A shared stairwell (flight leaving + flight arriving) gets one combined label, not two on top of each other
        dep_rects = {tuple(st_i["rect_mm"]) for st_i, dep_i in pdf_stairs if dep_i}
        arr_rects = {tuple(st_i["rect_mm"]) for st_i, dep_i in pdf_stairs if not dep_i}
        stair_labels = []
        block_boxes_pdf = []
        for st_it, is_dep in pdf_stairs:
            sx0, sy0, sw, sd = [v * sc for v in st_it["rect_mm"]]
            block_boxes_pdf.append((ox_pt + sx0, oy_pt + sy0, ox_pt + sx0 + sw, oy_pt + sy0 + sd))
            shared_well = tuple(st_it["rect_mm"]) in (arr_rects if is_dep else dep_rects)
            draw_label = is_dep or not shared_well
            layout_p = st_it.get("layout") or ("u_turn_x" if st_it["rect_mm"][2] > st_it["rect_mm"][3] * 1.15 else "u_turn_y")
            c.setStrokeColor(colors.HexColor("#334155" if is_dep else "#0284C7"))
            c.setFillColor(colors.HexColor("#F8FAFC" if is_dep else "#EFF6FF"))
            c.setLineWidth(0.75 if is_dep else 0.9)
            c.rect(ox_pt + sx0, oy_pt + sy0, sw, sd, fill=1, stroke=1)
            if layout_p == "u_turn_x":
                ld_p = float(st_it.get("landing_depth_mm") or 1200.0) * sc
                wg_p = float(st_it.get("well_gap_mm") or 220.0) * sc
                fw_p = (sd - wg_p) * 0.5
                run_p = max(10.0, sw - ld_p)
                _draw_built_stair_pdf(c, st_it, spec, sc, ox_pt, oy_pt)
                # U-turn directional walking path arrow (`LÊN` on F1 -> East -> U-turn -> West; `XUỐNG` on F2)
                c.setStrokeColor(colors.HexColor("#DC2626" if is_dep else "#0284C7"))
                c.setLineWidth(0.85)
                y_w1 = oy_pt + sy0 + fw_p * 0.5
                y_w2 = oy_pt + sy0 + fw_p + wg_p + fw_p * 0.5
                x_mid_l = ox_pt + sx0 + run_p + ld_p * 0.5
                c.line(ox_pt + sx0 + 4, y_w1, x_mid_l, y_w1)
                c.line(x_mid_l, y_w1, x_mid_l, y_w2)
                c.line(x_mid_l, y_w2, ox_pt + sx0 + 6, y_w2)
                if draw_label:
                    # Fit the label to the stair width (it used to run over walls / past the building edge);
                    # the UI font has no arrow glyphs, so words only.
                    ux_lbl = (
                        (f"THANG CHỮ U {st_it['num_risers']} BẬC · LÊN/XUỐNG" if shared_well else f"THANG CHỮ U {st_it['num_risers']} BẬC · LÊN")
                        if is_dep else "Ô THÔNG TẦNG · LAN CAN KÍNH · XUỐNG"
                    )
                    ux_fs = 4.8
                    while ux_fs > 3.0 and c.stringWidth(ux_lbl, f_bld, ux_fs) > sw - 2.0:
                        ux_fs -= 0.2
                    c.setFillColor(colors.HexColor("#991B1B" if is_dep else "#0369A1"))
                    c.setFont(f_bld, ux_fs)
                    c.drawCentredString(ox_pt + sx0 + sw * 0.5, oy_pt + sy0 + sd + 3.2, ux_lbl)
            else:
                ld_p = float(st_it.get("landing_depth_mm") or 1000.0) * sc
                wg_p = float(st_it.get("well_gap_mm") or 160.0) * sc
                fw_p = (sw - wg_p) * 0.5
                run_p = max(10.0, sd - ld_p)
                _draw_built_stair_pdf(c, st_it, spec, sc, ox_pt, oy_pt)
                if draw_label:
                    # Inside the first-tread strip on a white plate: below the rect it sat on the wall / grid line
                    # and under door bubbles. The UI font has no arrow glyphs, so words only.
                    lbl_st = ("LÊN · XUỐNG" if shared_well else "THANG LÊN") if is_dep else "Ô THANG XUỐNG"
                    # Deferred: the arrival flight drawn next fills the same rect and would hide it
                    stair_labels.append((ox_pt + sx0 + sw * 0.5, oy_pt + sy0, lbl_st))

        for lx_c, ly_b, lbl_st in stair_labels:
            lbl_w = c.stringWidth(lbl_st, f_bld, 4.6) + 3.0
            c.setFillColor(colors.white)
            c.rect(lx_c - lbl_w * 0.5, ly_b + 1.2, lbl_w, 6.0, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_bld, 4.6)
            c.drawCentredString(lx_c, ly_b + 2.8, lbl_st)

        # Fixtures & Furniture (LOD 350 Parametric CAD Symbols — skip ceiling pendant lights on floorplan)
        for fx in (spec.get("fixtures") or []):
            if fx["storey_id"] != sid:
                continue
            citem = cat.get(fx["sku"], {})
            if citem.get("category") == "lighting":
                continue
            bb = citem.get("bbox_mm", [600, 600, 750])
            rot = int(fx.get("rot_deg", 0)) % 180
            fw = (bb[1] if rot == 90 else bb[0]) * sc
            fd = (bb[0] if rot == 90 else bb[1]) * sc
            px, py = fx["pos_mm"][0] * sc, fx["pos_mm"][1] * sc
            _cp = chair_polygons_mm(fx, citem)
            if _cp:  # design chairs at real product size (catalog seating), same as the 3D model and ArchViz
                _xs = [p[0] for poly in _cp for p in poly]
                _ys = [p[1] for poly in _cp for p in poly]
                block_boxes_pdf.append((ox_pt + min(_xs) * sc, oy_pt + min(_ys) * sc, ox_pt + max(_xs) * sc, oy_pt + max(_ys) * sc))
                c.saveState()
                c.setFillColor(colors.HexColor("#FDE68A"))
                c.setStrokeColor(colors.HexColor("#78350F"))
                c.setLineWidth(0.4)
                for poly in _cp:
                    pth = c.beginPath()
                    pth.moveTo(ox_pt + poly[0][0] * sc, oy_pt + poly[0][1] * sc)
                    for x_, y_ in poly[1:]:
                        pth.lineTo(ox_pt + x_ * sc, oy_pt + y_ * sc)
                    pth.close()
                    c.drawPath(pth, fill=1, stroke=1)
                c.restoreState()
            else:
                block_boxes_pdf.append((ox_pt + px - fw * 0.5, oy_pt + py - fd * 0.5, ox_pt + px + fw * 0.5, oy_pt + py + fd * 0.5))
            draw_fixture_symbol_pdf(
                c, fx["sku"], citem,
                ox_pt + px, oy_pt + py, fw, fd,
                rot_deg=float(fx.get("rot_deg", 0)), f_reg=f_reg, f_bld=f_bld, draw_chairs=not _cp,
            )

        # MEP Wet Shaft
        for sh in (spec.get("mep_shafts") or []):
            sx0, sy0, sw, sd = [v * sc for v in sh["rect_mm"]]
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.7)
            c.rect(ox_pt + sx0, oy_pt + sy0, sw, sd, fill=1, stroke=1)
            c.line(ox_pt + sx0, oy_pt + sy0, ox_pt + sx0 + sw, oy_pt + sy0 + sd)

        # Walls
        c.setFillColor(colors.HexColor("#334155"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.1)
        for w in (spec.get("walls") or []):
            if w["storey_id"] != sid:
                continue
            x1, y1 = w["start_mm"][0] * sc, w["start_mm"][1] * sc
            x2, y2 = w["end_mm"][0] * sc, w["end_mm"][1] * sc
            t = w.get("thickness_mm", 100) * sc
            yaw = math.atan2(y2 - y1, x2 - x1)
            nx, ny = -math.sin(yaw) * (t / 2.0), math.cos(yaw) * (t / 2.0)
            p = c.beginPath()
            p.moveTo(ox_pt + x1 + nx, oy_pt + y1 + ny)
            p.lineTo(ox_pt + x2 + nx, oy_pt + y2 + ny)
            p.lineTo(ox_pt + x2 - nx, oy_pt + y2 - ny)
            p.lineTo(ox_pt + x1 - nx, oy_pt + y1 - ny)
            p.close()
            c.drawPath(p, fill=1, stroke=1)

        # Columns
        c.setFillColor(colors.HexColor("#0F172A"))
        for col in (spec.get("columns") or []):
            if col["storey_id"] != sid:
                continue
            cx, cy = col["center_mm"][0] * sc, col["center_mm"][1] * sc
            cw, cd = col["size_mm"][0] * sc, col["size_mm"][1] * sc
            c.rect(ox_pt + cx - cw / 2.0, oy_pt + cy - cd / 2.0, cw, cd, fill=1, stroke=1)

        # Openings (LOD 350 Door swings + tag bubbles + windows)
        d_seq, w_seq = 0, 0
        mark_of = {oid: r["mark"] for r in opening_schedule_rows(spec, cat) for oid in r["ids"]}  # same marks as the schedule
        for op in (spec.get("openings") or []):
            if op["storey_id"] != sid:
                continue
            hw = walls_by_id.get(op["host_wall_id"])
            if not hw:
                continue
            sku_d = cat.get(op["sku"], {})
            ow = float(op.get("width_mm") or sku_d.get("width_mm") or 900) * sc
            x1, y1 = hw["start_mm"][0] * sc, hw["start_mm"][1] * sc
            x2, y2 = hw["end_mm"][0] * sc, hw["end_mm"][1] * sc
            yaw = math.atan2(y2 - y1, x2 - x1)
            ux, uy = math.cos(yaw), math.sin(yaw)
            px1, py1 = ox_pt + x1 + ux * (op["offset_mm"] * sc), oy_pt + y1 + uy * (op["offset_mm"] * sc)
            px2, py2 = px1 + ux * ow, py1 + uy * ow
            if op["kind"] == "door":
                d_seq += 1
                leaf = float(op.get("swing_leaf_width_mm") if "swing_leaf_width_mm" in op else sku_d.get("swing_leaf_width_mm", 0)) * sc
                (hp, fp, hux, huy, hsw) = door_hinge_frame(op, (px1, py1), (px2, py2), ux, uy)
                draw_door_swing_pdf(
                    c, hp[0], hp[1], fp[0], fp[1], hux, huy, ow, leaf,
                    hsw,
                    code_tag=mark_of.get(op["id"], f"D{d_seq}") if ow >= 20.0 else "", f_bld=f_bld,
                )
            else:
                w_seq += 1
                c.setStrokeColor(colors.white)
                c.setLineWidth(3.6)
                c.line(px1, py1, px2, py2)
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setLineWidth(1.2)
                c.line(px1, py1, px2, py2)
                if ow >= 24.0:
                    mx_w, my_w = 0.5 * (px1 + px2), 0.5 * (py1 + py2)
                    c.setFillColor(colors.white)
                    c.setStrokeColor(colors.HexColor("#0284C7"))
                    c.setLineWidth(0.45)
                    c.circle(mx_w, my_w, 4.1, stroke=1, fill=1)
                    c.setFillColor(colors.HexColor("#0284C7"))
                    c.setFont(f_bld, 3.8)
                    c.drawCentredString(mx_w, my_w - 1.3, mark_of.get(op["id"], f"W{w_seq}"))

        # Room Labels on top + TCVN Level Markers (wrapped strictly within room width, collision-aware)
        drawn_main_lvl = False
        for sp in (spec.get("spaces") or []):
            if sp["storey_id"] != sid:
                continue
            rx, ry, rw, rd = [v * sc for v in sp["rect_mm"]]
            area_m2 = (sp["rect_mm"][2] * sp["rect_mm"][3]) / 1e6
            nm = sp.get("name", sp["id"])
            f_sz = 5.0 if rw < 55 else (5.7 if rw < 78 else 6.4)
            wrapped = wrap_text_lines_pdf(nm, f_bld, f_sz, max(24.0, rw - 6.0), max_lines=3)
            line_h = f_sz + 1.4
            area_fs = max(4.8, f_sz - 0.5)
            area_txt = f"{area_m2:.1f} m²"
            lbl_w = max([pdfmetrics.stringWidth(ln, f_bld, f_sz) for ln in wrapped] + [pdfmetrics.stringWidth(area_txt, f_reg, area_fs)])
            lbl_h = (len(wrapped) + 1) * line_h
            rx_pt, ry_pt = ox_pt + rx, oy_pt + ry
            room_blocks = [
                b for b in block_boxes_pdf
                if min(b[2], rx_pt + rw) > max(b[0], rx_pt) and min(b[3], ry_pt + rd) > max(b[1], ry_pt)
            ]
            cx_lbl, cy_lbl, has_overlap = find_clear_label_pos_pdf(rx_pt, ry_pt, rw, rd, room_blocks, lbl_w + 4.0, lbl_h + 2.0)
            top_y = cy_lbl + (len(wrapped) * line_h) * 0.5 - 1.0
            if has_overlap or sp.get("kind") in ("lift_lobby", "stair_hall"):
                c.saveState()
                c.setFillColor(colors.white)
                c.roundRect(cx_lbl - lbl_w * 0.5 - 2.2, top_y - len(wrapped) * line_h - 2.2, lbl_w + 4.4, lbl_h + 3.2, 2.0, fill=1, stroke=0)
                c.restoreState()
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, f_sz)
            for idx_ln, ln_txt in enumerate(wrapped):
                c.drawCentredString(cx_lbl, top_y - idx_ln * line_h, ln_txt)
            y_area = top_y - len(wrapped) * line_h
            c.setFont(f_reg, area_fs)
            c.setFillColor(colors.HexColor("#334155"))
            c.drawCentredString(cx_lbl, y_area, area_txt)

            # Level markers: main slab datum on primary front/living space & sunken -0.050 on WC
            if not st.get("is_roof"):
                if sp.get("kind") == "wc" and rw >= 26.0 and rd >= 24.0:
                    wc_lvl_str = _fmt_elev(int(st["elevation_mm"]) - 50)
                    draw_level_marker_pdf(c, ox_pt + rx + 9.0, oy_pt + ry + 9.0, wc_lvl_str, f_bld, size_pt=3.2)
                elif not drawn_main_lvl and sp.get("kind") in ("dining_shop", "living", "bedroom") and rw >= 45.0:
                    drawn_main_lvl = True
                    draw_level_marker_pdf(c, ox_pt + rx + 12.0, oy_pt + ry + 11.0, _fmt_elev(int(st["elevation_mm"])), f_bld, size_pt=3.8)

        if st.get("is_roof"):
            # Show skylight glass & rooftop tank annotations on Roof Plan
            c.setFillColor(colors.HexColor("#BAE6FD"))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.rect(ox_pt + min(W * 0.45, 2250) * sc, oy_pt + min(D * 0.42, 7300) * sc, 1200 * sc, 2200 * sc, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 6.0)
            c.drawCentredString(ox_pt + W * 0.5 * sc, oy_pt + D * 0.48 * sc, "Mái kính / Kỹ thuật mái")
            c.drawCentredString(ox_pt + W * 0.45 * sc, oy_pt + D * 0.65 * sc, "Bồn nước Inox + NLMT")

        # 3-Tier TCVN Dimensions (X grid spans + overall; Y grid intervals + built/setback + overall)
        draw_3tier_dimensions_pdf(
            c, ox_pt, oy_pt, W, D, build_d, rear_sb, sc,
            grids.get("x_axes") or [], grids.get("y_axes") or [], f_reg,
            front_openings=street_wall_openings(spec, sid),
        )

    storeys = spec.get("storeys") or []
    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None

    # ==================== OPTIONAL SHEET KT-00: TỔNG MẶT BẰNG KHU ĐẤT & CẢNH QUAN SÂN VƯỜN ====================
    if estate and estate.get("boundary_polygon_mm"):
        poly_mm = estate["boundary_polygon_mm"]
        min_x, min_y, max_x, max_y = estate["bbox_mm"]
        span_x = max(10000.0, max_x - min_x)
        span_y = max(10000.0, max_y - min_y)
        sc_mp, den_mp = snap_scale(min(500.0 / (span_x + 7000.0), 635.0 / (span_y + 8000.0)))
        _draw_title_block("KT-00", "TỔNG MẶT BẰNG QUY HOẠCH KHU ĐẤT\n& CẢNH QUAN SÂN VƯỜN NGHỈ DƯỠNG", scale_label(den_mp) + " / Tổng mặt bằng")
        _record_scale(sc_mp)
        mp_ox = 72.0 - (min_x - 3500.0) * sc_mp
        mp_oy = 105.0 - (min_y - 4500.0) * sc_mp

        def mpx(xm):
            return mp_ox + float(xm) * sc_mp

        def mpy(ym):
            # Keep front road (min_y) near top of masterplan matching aerial satellite orientation!
            return (105.0 + 640.0) - (float(ym) - (min_y - 4500.0)) * sc_mp

        # 0. Rural access road along front road edge
        rseg = estate.get("road_segment_mm") or [poly_mm[0], poly_mm[1]]
        rx1, ry1 = rseg[0]
        rx2, ry2 = rseg[1]
        r_ang = math.atan2(ry2 - ry1, rx2 - rx1)
        nx_r, ny_r = math.sin(r_ang) * 4800.0, -math.cos(r_ang) * 4800.0
        # Ensure road normal points outward (away from villa center)
        if (0.5 * (rx1 + rx2) + nx_r - W * 0.5) ** 2 + (0.5 * (ry1 + ry2) + ny_r - D * 0.5) ** 2 < (0.5 * (rx1 + rx2) - W * 0.5) ** 2 + (0.5 * (ry1 + ry2) - D * 0.5) ** 2:
            nx_r, ny_r = -nx_r, -ny_r
        p_road = c.beginPath()
        p_road.moveTo(mpx(rx1), mpy(ry1))
        p_road.lineTo(mpx(rx2), mpy(ry2))
        p_road.lineTo(mpx(rx2 + nx_r), mpy(ry2 + ny_r))
        p_road.lineTo(mpx(rx1 + nx_r), mpy(ry1 + ny_r))
        p_road.close()
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setLineWidth(0.8)
        c.drawPath(p_road, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont(f_bld, 7.2)
        c.drawCentredString(mpx(0.5 * (rx1 + rx2) + nx_r * 0.5), mpy(0.5 * (ry1 + ry2) + ny_r * 0.5) - 2, "ĐƯỜNG GIAO THÔNG HIỆN HỮU")

        # 1. Green Lawn Parcel Fill
        p_lot = c.beginPath()
        p_lot.moveTo(mpx(poly_mm[0][0]), mpy(poly_mm[0][1]))
        for pt in poly_mm[1:]:
            p_lot.lineTo(mpx(pt[0]), mpy(pt[1]))
        p_lot.close()
        c.setFillColor(colors.HexColor("#DCFCE7"))
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(2.2)
        c.drawPath(p_lot, fill=1, stroke=1)

        # Label each parcel boundary edge length in meters (matching red-outlined land survey!)
        c.setFont(f_bld, 6.8)
        c.setFillColor(colors.HexColor("#B91C1C"))
        for idx_e in range(len(poly_mm)):
            pa = poly_mm[idx_e]
            pb = poly_mm[(idx_e + 1) % len(poly_mm)]
            elen_m = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) / 1000.0
            mx_e, my_e = mpx(0.5 * (pa[0] + pb[0])), mpy(0.5 * (pa[1] + pb[1]))
            c.drawCentredString(mx_e, my_e + 4, f"{elen_m:.1f}m")

        # 2. Landscape Elements (Driveway, Walking Path Loop, Koi Pond, Tea Pavilion, Ramp, Gate, Trees)
        ls_by_id = {x["id"]: x for x in (spec.get("landscape_elements") or [])}
        drv = ls_by_id.get("LS-DRIVEWAY-PARKING")
        if drv and drv.get("path_mm"):
            c.setStrokeColor(colors.HexColor("#94A3B8"))
            c.setLineWidth(3800.0 * sc_mp)
            pts_d = drv["path_mm"]
            for i_d in range(len(pts_d) - 1):
                c.line(mpx(pts_d[i_d][0]), mpy(pts_d[i_d][1]), mpx(pts_d[i_d + 1][0]), mpy(pts_d[i_d + 1][1]))
            px_d, py_d = drv["pos_mm"][0], drv["pos_mm"][1]
            c.setLineWidth(0.7)
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(mpx(px_d - 3000), mpy(py_d + 3000), 6000 * sc_mp, 6000 * sc_mp, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_bld, 6.4)
            c.drawCentredString(mpx(px_d), mpy(py_d), "Sân đỗ xe")

        walk = ls_by_id.get("LS-WALK-PATH")
        if walk and walk.get("loop_mm"):
            lp = walk["loop_mm"]
            p_wk = c.beginPath()
            p_wk.moveTo(mpx(lp[0][0]), mpy(lp[0][1]))
            for pt_w in lp[1:]:
                p_wk.lineTo(mpx(pt_w[0]), mpy(pt_w[1]))
            p_wk.close()
            c.setStrokeColor(colors.HexColor("#F59E0B"))
            c.setLineWidth(max(2.2, 1500.0 * sc_mp))
            c.setDash(4, 2)
            c.drawPath(p_wk, fill=0, stroke=1)
            c.setDash()

        koi = ls_by_id.get("LS-KOI-POND")
        if koi:
            kx0, ky0 = koi["pos_mm"][0], koi["pos_mm"][1]
            kw0, kd0 = koi["size_mm"][0], koi["size_mm"][1]
            c.setFillColor(colors.HexColor("#38BDF8"))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(1.0)
            c.roundRect(mpx(kx0 - kw0 * 0.5), mpy(ky0 + kd0 * 0.5), kw0 * sc_mp, kd0 * sc_mp, 8, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0C4A6E"))
            c.setFont(f_bld, 6.8)
            c.drawCentredString(mpx(kx0), mpy(ky0) - 2, "Hồ cá Koi & Sàn ngắm")

        pav = ls_by_id.get("LS-TEA-PAVILION")
        if pav:
            vx0, vy0 = pav["pos_mm"][0], pav["pos_mm"][1]
            c.setFillColor(colors.HexColor("#FDE68A"))
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(1.0)
            c.rect(mpx(vx0 - 2000), mpy(vy0 + 2000), 4000 * sc_mp, 4000 * sc_mp, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#78350F"))
            c.setFont(f_bld, 6.4)
            c.drawCentredString(mpx(vx0), mpy(vy0) + 18, "Chòi thưởng trà")

        trees = ls_by_id.get("LS-TREES-ORCHARD")
        if trees and trees.get("trees_mm"):
            for tx_m, ty_m, tr_m in trees["trees_mm"]:
                rad_pt = max(5.5, (tr_m * 0.46) * sc_mp)
                c.setFillColor(colors.HexColor("#4ADE80"))
                c.setStrokeColor(colors.HexColor("#15803D"))
                c.setLineWidth(0.7)
                c.circle(mpx(tx_m), mpy(ty_m), rad_pt, fill=1, stroke=1)
                c.circle(mpx(tx_m), mpy(ty_m), 1.4, fill=1, stroke=0)

        # 3. Villa Building Footprint [0..W] x [0..D] + Elderly Ramp 1:12 + Main Gate
        c.setFillColor(colors.HexColor("#FFFBEB"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.8)
        c.rect(mpx(0), mpy(D), W * sc_mp, D * sc_mp, fill=1, stroke=1)
        c.line(mpx(0), mpy(0), mpx(W * 0.5), mpy(D * 0.35))
        c.line(mpx(W), mpy(0), mpx(W * 0.5), mpy(D * 0.35))
        c.line(mpx(W * 0.5), mpy(D * 0.35), mpx(W * 0.5), mpy(D * 0.65))
        c.line(mpx(0), mpy(D), mpx(W * 0.5), mpy(D * 0.65))
        c.line(mpx(W), mpy(D), mpx(W * 0.5), mpy(D * 0.65))
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.6)
        c.drawCentredString(mpx(W * 0.5), mpy(D * 0.5) + 4, f"KHỐI BIỆT THỰ CHÍNH ({W/1000:.1f}×{D/1000:.1f}m)")
        c.setFont(f_reg, 6.4)
        c.drawCentredString(mpx(W * 0.5), mpy(D * 0.5) - 6, f"Quy mô {sum(1 for s in storeys if not s.get('is_roof'))} tầng · Phòng Ông Bà T1")

        rmp = ls_by_id.get("LS-RAMP-ELDERLY")
        if rmp:
            rx_m, ry_m = rmp["pos_mm"][0], rmp["pos_mm"][1]
            c.setFillColor(colors.HexColor("#A7F3D0"))
            c.setStrokeColor(colors.HexColor("#047857"))
            c.setLineWidth(0.9)
            c.rect(mpx(rx_m - 2700), mpy(ry_m + 700), 5400 * sc_mp, 1350 * sc_mp, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#065F46"))
            c.setFont(f_bld, 6.2)
            c.drawCentredString(mpx(rx_m), mpy(ry_m) + 9, "Ram dốc 1:12 (Người cao tuổi)")

        gt = ls_by_id.get("LS-GATE-MAIN")
        if gt:
            gx_m, gy_m = gt["pos_mm"][0], gt["pos_mm"][1]
            c.setFillColor(colors.HexColor("#DC2626"))
            c.circle(mpx(gx_m), mpy(gy_m), 4.5, fill=1, stroke=0)
            c.setFont(f_bld, 6.8)
            c.drawString(mpx(gx_m) + 6, mpy(gy_m) - 2, "CỔNG CHÍNH (4.8m)")

        # 4. Estate Masterplan Balance Table & Legend on Right Panel
        kx0, ky0 = 605, 725
        c.setFillColor(colors.HexColor("#14532D"))
        c.rect(kx0, ky0, 305, 24, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 8.6)
        c.drawString(kx0 + 8, ky0 + 8, "BẢNG CÂN BẰNG ĐẤT ĐAI & CẢNH QUAN SÂN VƯỜN")
        mp_rows = [
            ("Tổng diện tích thửa đất (Ranh đỏ)", f"{estate['lot_area_m2']:,.1f} m²"),
            ("Chu vi tường rào cảnh quan khu đất", f"{estate['perimeter_m']:.1f} md"),
            (f"Diện tích xây dựng biệt thự ({W/1000:.1f}×{D/1000:.1f}m)", f"{estate['building_footprint_m2']:.1f} m²"),
            ("Mật độ xây dựng toàn khu (QCVN 01)", f"{estate['building_coverage_pct']:.1f} %"),
            ("Diện tích thảm cỏ, vườn cây & hồ cá Koi", f"{estate['green_and_water_area_m2']:,.1f} m²"),
            ("Tỷ lệ không gian xanh - mặt nước", f"{estate['green_ratio_pct']:.1f} %"),
            ("Đường dạo bộ dưỡng sinh không bậc (1.5m)", f"{walk['qty']:.1f} m²" if walk else "Có"),
            ("Hồ cá Koi lọc vi sinh & Sàn ngắm cảnh", f"{koi['qty']:.1f} m²" if koi else "Có"),
            ("Chòi nghỉ thưởng trà - cờ tướng sân vườn", "16.0 m² (4.0×4.0m)"),
            ("Đường dốc không rào cản QCVN 10:2014", "Độ dốc 1:12 (8.3%), tay vịn đôi"),
        ]
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        for ir, (rl, rv) in enumerate(mp_rows):
            ry_t = ky0 - (ir + 1) * 21
            c.setFillColor(colors.HexColor("#F0FDF4" if ir % 2 == 0 else "#FFFFFF"))
            c.rect(kx0, ry_t, 305, 21, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 7.5)
            c.drawString(kx0 + 8, ry_t + 6, rl)
            c.setFont(f_bld, 7.5)
            c.drawRightString(kx0 + 297, ry_t + 6, rv)

        # Notes box for elderly-friendly landscape design
        ny0 = ky0 - len(mp_rows) * 21 - 150
        c.setFillColor(colors.HexColor("#FFFBEB"))
        c.setStrokeColor(colors.HexColor("#F59E0B"))
        c.roundRect(kx0, ny0, 305, 132, 5, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#92400E"))
        c.setFont(f_bld, 8.2)
        c.drawString(kx0 + 10, ny0 + 114, "GIẢI PHÁP NGHỈ DƯỠNG CHO NGƯỜI CAO TUỔI:")
        c.setFillColor(colors.HexColor("#1E293B"))
        c.setFont(f_reg, 7.2)
        notes_el = [
            "• Phòng ngủ Ông Bà bố trí ngay Tầng 1, mở cửa kính trượt",
            "  ra hiên nhìn thẳng Hồ Koi & vườn cây (0 bậc thang).",
            "• Lối vào chính có Ram dốc 1:12 tay vịn đôi Inox 304.",
            "• Đường dạo vòng quanh vườn rộng 1.5m không bậc cấp,",
            "  lát đá nhám R11 chống rêu trượt + đèn nấm 2700K chống chói.",
            "• Bồn rau sạch & thảo dược sau nhà nâng cao +0.65m",
            "  giúp ông bà chăm cây thư giãn không phải cúi lưng.",
        ]
        for idx_n, n_ln in enumerate(notes_el):
            c.drawString(kx0 + 10, ny0 + 96 - idx_n * 13, n_ln)
        c.showPage()

    # ==================== SHEET KT-01: TẦNG 1 & TẦNG 2 + BẢNG CHỈ TIÊU ====================
    # Layout A (narrow lots): two plans + KPI table at right. Layout B (wide/deep buildings where layout A would
    # need a scale smaller than 1:100): plans use the full drawing width and the KPI table moves to the empty
    # middle of the title-block column. Either way the plans are drawn at a true standard scale.
    sc_plan, den_plan = snap_scale(min(215.0 / max(4000.0, W), 605.0 / max(10000.0, D)), 0.034)
    kpi_in_title_col = den_plan > 100
    if kpi_in_title_col:
        sc_plan, den_plan = snap_scale(min(((tb_x_pt - 20.0) - 82.0 - 175.0) / 2.0 / max(4000.0, W), 605.0 / max(10000.0, D)), 0.034)
    _draw_title_block("KT-01", "MẶT BẰNG KIẾN TRÚC\nTẦNG 1 (±0.000) & TẦNG 2", scale_label(den_plan))
    plan2_x = max(362.0, 82.0 + W * sc_plan + 110.0) if kpi_in_title_col else max(362.0, 82.0 + W * sc_plan + 56.0)
    if len(storeys) >= 1:
        _draw_plan_on_pdf(storeys[0], 82, 120, sc_plan)
    if len(storeys) >= 2:
        _draw_plan_on_pdf(storeys[1], plan2_x, 120, sc_plan)

    # Summary KPI table on Sheet KT-01
    kpi_w = 221 if kpi_in_title_col else 285
    kpi_rh = 19 if kpi_in_title_col else 20
    kx, ky = (tb_x_pt + 2, ph - 302 - 26) if kpi_in_title_col else (625, 680)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(kx, ky, kpi_w, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    kpi_head = "BẢNG TỔNG HỢP CHỈ TIÊU KIẾN TRÚC - QUY HOẠCH"
    kpi_hfs = 8.5
    while kpi_hfs > 5.5 and c.stringWidth(kpi_head, f_bld, kpi_hfs) > kpi_w - 14:
        kpi_hfs -= 0.1
    c.setFont(f_bld, kpi_hfs)
    c.drawString(kx + 7, ky + 7, kpi_head)
    ar = qto_data["areas"]
    st_list = spec.get("stairs") or []
    st1_txt = f"{st_list[0]['num_risers']} bậc, h={st_list[0]['riser_height_mm']:.1f}mm" if st_list else "Không có cầu thang (1 tầng)"
    st2_txt = f"{st_list[1]['num_risers']} bậc, h={st_list[1]['riser_height_mm']:.1f}mm" if len(st_list) >= 2 else "Tiếp cận thuận tiện T1–T2"
    lot_lbl = f"Tổng diện tích khu đất ({estate['lot_area_m2']:,.0f} m²)" if estate else f"Diện tích khu đất ({W/1000:.1f} × {D/1000:.1f}m)"
    yard_lbl = "Diện tích sân vườn - cảnh quan" if estate else "Sân sau thông thoáng & lấy sáng"
    yard_val = f"{ar.get('garden_landscape_area_m2', ar['rear_courtyard_m2']):,.1f} m²"
    a5_res = next((g for g in ((check_data or {}).get("results") or []) if str(g.get("gate", "")).startswith("A5")), None)
    a5_txt = "Chưa kiểm" if a5_res is None else ("ĐẠT (0 phòng mù)" if a5_res.get("ok") else f"KHÔNG ĐẠT ({len(a5_res.get('issues') or [])} lỗi)")
    kpi_rows = [
        (lot_lbl, f"{ar['site_area_m2']:,.1f} m²"),
        (f"Diện tích xây dựng T1 ({W/1000:.1f} × {build_d/1000:.1f}m)", f"{ar['building_footprint_m2']:.1f} m²"),
        (yard_lbl, yard_val),
        ("Mật độ xây dựng", f"{ar['building_density_pct']:.1f} %"),
        ("Tổng diện tích sàn xây dựng (GFA)", f"{ar['gross_floor_area_m2']:.1f} m²"),
        ("Tổng diện tích thông thủy trong nhà", f"{ar['net_usable_indoor_m2']:.1f} m²"),
        ("Tổng diện tích quy đổi hợp đồng", f"{ar['contract_equivalent_breakdown_m2']['total_contract_equiv_m2']:.1f} m²"),
        ("Cầu thang bộ Tầng 1", st1_txt),
        ("Lưu thông các tầng trên", st2_txt),
        ("Chiếu sáng & thông gió tự nhiên", a5_txt),
    ]
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    for idx_r, (k_lbl, k_val) in enumerate(kpi_rows):
        ry = ky - (idx_r + 1) * kpi_rh
        c.setFillColor(colors.HexColor("#F8FAFC" if idx_r % 2 == 0 else "#FFFFFF"))
        c.rect(kx, ry, kpi_w, kpi_rh, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        # Label left, value right: shrink fonts so the two never overlap (was clipping long values)
        lbl_fs = 7.6 if not kpi_in_title_col else 6.4
        while lbl_fs > 5.0 and c.stringWidth(k_lbl, f_reg, lbl_fs) > (kpi_w - 16) * 0.64:
            lbl_fs -= 0.1
        lbl_w = c.stringWidth(k_lbl, f_reg, lbl_fs)
        val_room = (kpi_w - 8) - 8 - lbl_w - 8
        val_fs = lbl_fs
        while val_fs > 5.0 and c.stringWidth(k_val, f_bld, val_fs) > val_room:
            val_fs -= 0.2
        c.setFont(f_reg, lbl_fs)
        c.drawString(kx + 8, ry + 6, k_lbl)
        c.setFont(f_bld, val_fs)
        c.drawRightString(kx + kpi_w - 8, ry + 6, k_val)

    # Polygonal / VN-2000 & QCVN 01:2021 Planning Compliance Sub-Box on KT-01 (when irregular or planning metadata present)
    pc_site = site.get("planning_compliance") or {}
    if not kpi_in_title_col and (site.get("is_irregular_lot") or pc_site):
        py_box = ky - (len(kpi_rows) + 1) * kpi_rh - 96
        if py_box >= 68:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setLineWidth(0.75)
            c.rect(kx, py_box, kpi_w, 86, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#1E293B"))
            c.setFont(f_bld, 7.2)
            c.drawString(kx + 8, py_box + 72, "CHỈ TIÊU QUY HOẠCH & RANH ĐẤT (QCVN 01:2021)")
            c.setFont(f_reg, 6.6)
            lot_kind = "Lô đa giác / VN-2000" if site.get("cadastral") else ("Lô đất không vuông" if site.get("is_irregular_lot") else "Lô chữ nhật chuẩn")
            c.drawString(kx + 8, py_box + 56, f"• Hình dạng thửa: {lot_kind} ({len(site.get('polygon_mm') or [])} đỉnh)")
            c.drawString(kx + 8, py_box + 42, f"• Mật độ tối đa QCVN: {pc_site.get('max_density_pct', 100):.0f}%  |  Thực tế: {ar['building_density_pct']:.1f}%")
            c.drawString(kx + 8, py_box + 28, f"• Lộ giới: {pc_site.get('road_width_m', 6.0):.1f}m  |  Vươn ban công tối đa: {pc_site.get('max_balcony_overhang_m', 0.0):.1f}m")
            edges_m = site.get("edge_lengths_m") or []
            edge_str = " - ".join(f"{e:.2f}m" for e in edges_m[:5])
            c.drawString(kx + 8, py_box + 14, f"• Kích thước các cạnh: {edge_str}")
    c.showPage()

    # ==================== SHEET KT-02: CÁC TẦNG TRÊN & TẦNG MÁI ====================
    rem_storeys = storeys[2:] if len(storeys) > 2 else storeys[-1:]
    if len(storeys) > 6 and len(rem_storeys) > 4:
        # High-rise towers: show representative typical floor, mid-zone floor, top occupied floor & roof plan
        rep_idx = []
        for idx_pick in (0, len(rem_storeys) // 2, len(rem_storeys) - 2, len(rem_storeys) - 1):
            if 0 <= idx_pick < len(rem_storeys) and idx_pick not in rep_idx:
                rep_idx.append(idx_pick)
        rem_storeys = [rem_storeys[i] for i in rep_idx[:4]]
    rem_storeys = rem_storeys[:4]
    n_rem = max(1, len(rem_storeys))
    best = None  # (denominator, -plans_per_sheet, plans_per_sheet, sc)
    for k_per in range(min(4, n_rem), 0, -1):
        slot_w_k = (tb_x_pt - 20.0 - 80.0) / k_per
        sc_k, den_k = snap_scale(min((slot_w_k - 110.0) / max(3600.0, W), 605.0 / max(10000.0, D)), 0.034)
        cand = (den_k, -k_per, k_per, sc_k)
        if best is None or cand < best:
            best = cand
    den_rem, _, k_per, sc_plan_rem = best
    slot_w = (tb_x_pt - 20.0 - 80.0) / k_per
    chunks = [rem_storeys[i:i + k_per] for i in range(0, len(rem_storeys), k_per)]
    for i_ch, chunk in enumerate(chunks):
        code_02 = "KT-02" if len(chunks) == 1 else f"KT-02{chr(ord('A') + i_ch)}"
        _draw_title_block(code_02, "MẶT BẰNG KIẾN TRÚC\nCÁC TẦNG ĐIỂN HÌNH & TẦNG MÁI", scale_label(den_rem))
        pad_x = max(0.0, (slot_w - (W * sc_plan_rem + 110.0)) / 2.0)  # centre plans in their slots
        for i_s, st_rem in enumerate(chunk):
            _draw_plan_on_pdf(st_rem, 80.0 + i_s * slot_w + pad_x, 120, sc_plan_rem)
        c.showPage()

    # ==================== SHEET KT-03: MẶT ĐỨNG CHÍNH & MẶT CẮT DỌC A-A (100% Spec-Driven) ====================
    pal = spec.get("palette") or {}
    roof_st = storeys[-1]
    z_roof_base = float(roof_st["elevation_mm"])
    total_h_mm = float(z_roof_base + roof_st["height_mm"])
    sc_el, den_el = snap_scale(min(300.0 / max(4000.0, W), 620.0 / max(8000.0, total_h_mm + 2200.0)), 0.042)
    sc_sec, den_sec = snap_scale(min(480.0 / max(10000.0, D), 580.0 / max(8000.0, total_h_mm + 2000.0)), 0.0255)
    _draw_title_block("KT-03", "MẶT ĐỨNG CHÍNH (TRỤC 1)\n& MẶT CẮT DỌC A-A", scale_label(den_el, den_sec))
    _record_scale(sc_el)
    _record_scale(sc_sec)
    ex, ey = 90.0, 110.0

    # 1. Dynamic Front Elevation Body
    c.setFillColor(colors.HexColor(pal.get("wall_hex") or "#EFE6D5"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    p_el = c.beginPath()
    p_el.moveTo(ex, ey)
    p_el.lineTo(ex + W * sc_el, ey)
    crown_side = str(pal.get("crown_side") or "full")
    if pal.get("roof_style") == "asymmetric_parapet" and crown_side == "right":
        p_el.lineTo(ex + W * sc_el, ey + total_h_mm * sc_el)
        p_el.lineTo(ex + W * 0.48 * sc_el, ey + total_h_mm * sc_el)
        p_el.lineTo(ex + W * 0.48 * sc_el, ey + (total_h_mm - 450) * sc_el)
        p_el.lineTo(ex, ey + (total_h_mm - 450) * sc_el)
    elif pal.get("roof_style") == "asymmetric_parapet" and crown_side == "left":
        p_el.lineTo(ex + W * sc_el, ey + (total_h_mm - 450) * sc_el)
        p_el.lineTo(ex + W * 0.52 * sc_el, ey + (total_h_mm - 450) * sc_el)
        p_el.lineTo(ex + W * 0.52 * sc_el, ey + total_h_mm * sc_el)
        p_el.lineTo(ex, ey + total_h_mm * sc_el)
    else:
        p_el.lineTo(ex + W * sc_el, ey + total_h_mm * sc_el)
        p_el.lineTo(ex, ey + total_h_mm * sc_el)
    p_el.close()
    c.drawPath(p_el, fill=1, stroke=1)

    st_map_el = {s["id"]: s for s in storeys}
    front_sb_mm = float(site.get("front_setback_mm", 0))
    # Front-facing openings (walls near front facade / loggia)
    for op in spec.get("openings") or []:
        hw = walls_by_id.get(op["host_wall_id"])
        if not hw:
            continue
        wy_avg = (hw["start_mm"][1] + hw["end_mm"][1]) * 0.5
        if abs(hw["start_mm"][1] - hw["end_mm"][1]) > 50 or wy_avg > front_sb_mm + 2400:
            continue
        st_o = st_map_el.get(op["storey_id"])
        if not st_o:
            continue
        ox0 = min(hw["start_mm"][0], hw["end_mm"][0]) + float(op["offset_mm"])
        ow = float(op["width_mm"])
        oh = float(op["height_mm"])
        raw_sill = op.get("sill_height_mm") if op.get("sill_height_mm") is not None else op.get("sill_mm", 0)
        oz0 = float(st_o["elevation_mm"] + float(raw_sill or 0))
        c.setStrokeColor(colors.HexColor(pal.get("frame_hex") or "#1E293B"))
        c.setFillColor(colors.HexColor("#BAE6FD" if op["storey_id"] == "F1" else "#93C5FD"))
        c.rect(ex + ox0 * sc_el, ey + oz0 * sc_el, ow * sc_el, oh * sc_el, fill=1, stroke=1)
        n_bays = opening_bays(op)
        for bi in range(1, n_bays):
            bx_m = ex + (ox0 + ow * bi / n_bays) * sc_el
            c.line(bx_m, ey + oz0 * sc_el, bx_m, ey + (oz0 + oh) * sc_el)
        # Subtle diagonal architectural glass reflection strokes
        c.saveState()
        c.setStrokeColor(colors.white)
        c.setLineWidth(0.55)
        gx_a, gz_a = ex + (ox0 + ow * 0.20) * sc_el, ey + (oz0 + oh * 0.35) * sc_el
        c.line(gx_a, gz_a, gx_a + min(14.0, ow * sc_el * 0.16), gz_a + min(18.0, oh * sc_el * 0.28))
        c.line(gx_a + 4.0, gz_a, gx_a + 4.0 + min(10.0, ow * sc_el * 0.12), gz_a + min(13.0, oh * sc_el * 0.20))
        c.restoreState()
        if op.get("arch_top"):
            c.arc(ex + ox0 * sc_el, ey + (oz0 + oh - ow * 0.25) * sc_el, ex + (ox0 + ow) * sc_el, ey + (oz0 + oh + ow * 0.25) * sc_el, 0, 180)

    # Facade elements (soffits, pergolas, louvers, signboards, planters, pitched roof)
    wood_col = colors.HexColor(pal.get("wood_hex") or "#C28A52")
    for fe in spec.get("facade_elements") or []:
        mn, mx = fe["bbox_min_mm"], fe["bbox_max_mm"]
        fk = str(fe.get("kind") or "")
        fx0, fz0 = ex + mn[0] * sc_el, ey + mn[2] * sc_el
        fw_p, fh_p = (mx[0] - mn[0]) * sc_el, (mx[2] - mn[2]) * sc_el
        if fk == "pitched_roof":
            c.setFillColor(colors.HexColor(pal.get("roof_hex") or "#9A3412"))
            pr = c.beginPath()
            pr.moveTo(fx0, fz0)
            pr.lineTo(fx0 + fw_p * 0.5, fz0 + fh_p)
            pr.lineTo(fx0 + fw_p, fz0)
            pr.close()
            c.drawPath(pr, fill=1, stroke=1)
        elif fk == "louver_screen":
            c.setFillColor(colors.HexColor("#334155"))
            c.rect(fx0, fz0, fw_p, fh_p, fill=1, stroke=1)
            n_bl = max(6, int(fe.get("blades") or 14))
            c.setFillColor(wood_col)
            for li in range(n_bl):
                c.rect(fx0 + fw_p * (li + 0.2) / n_bl, fz0, fw_p * 0.45 / n_bl, fh_p, fill=1, stroke=0)
        elif fk in ("signage_planter", "signage_box"):
            c.setFillColor(wood_col)
            c.rect(fx0, fz0, fw_p, fh_p, fill=1, stroke=1)
            sb_t = str(fe.get("text") or spec.get("signboard_text") or "").strip()
            if sb_t:
                c.setFillColor(colors.white)
                c.setFont(f_bld, min(9.5, max(6.0, fw_p / max(8, len(sb_t)) * 1.35)))
                c.drawCentredString(fx0 + fw_p * 0.5, fz0 + fh_p * 0.42, sb_t)
            if fe.get("has_planter", fk == "signage_planter"):
                c.setFillColor(colors.HexColor("#15803D"))
                c.roundRect(fx0 + 6, fz0 + fh_p - 2, max(10, fw_p - 12), 14, 4, fill=1, stroke=0)
        elif fk == "planter_hedge":
            c.setFillColor(colors.HexColor("#15803D"))
            c.roundRect(fx0, fz0, fw_p, max(10, fh_p), 4, fill=1, stroke=0)
        elif fk in ("wood_soffit", "pergola"):
            c.setFillColor(wood_col)
            c.rect(fx0, fz0, fw_p, max(5, fh_p), fill=1, stroke=1)

    # Render canonical roof silhouette directly from `spec` when no explicit `pitched_roof` facade_element exists
    has_explicit_pitched = any(fe.get("kind") == "pitched_roof" for fe in (spec.get("facade_elements") or []))
    ext_m = spec.get("exterior") or {}
    rk_el = str(ext_m.get("roofKind") or (spec.get("blueprint_3d") or {}).get("roofKind") or spec.get("roof_type") or pal.get("roof_style") or "flat").lower()
    if not has_explicit_pitched:
        z_top_el = ey + total_h_mm * sc_el
        slope_pct = float(spec.get("roof_slope_pct") or 38.0)
        ridge_mm = min(3200.0, max(950.0, (W * 0.5 + 500.0) * max(18.0, slope_pct) / 100.0))
        rh_pt = ridge_mm * sc_el
        ov_pt = 450.0 * sc_el
        c.setFillColor(colors.HexColor(pal.get("roof_hex") or "#334155"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        if any(k in rk_el for k in ("thái", "thai", "ngói", "gable")):
            pr = c.beginPath()
            pr.moveTo(ex - ov_pt, z_top_el)
            pr.lineTo(ex + W * 0.5 * sc_el, z_top_el + rh_pt)
            pr.lineTo(ex + W * sc_el + ov_pt, z_top_el)
            pr.close()
            c.drawPath(pr, fill=1, stroke=1)
        elif any(k in rk_el for k in ("nhật", "japanese", "hip")):
            pr = c.beginPath()
            pr.moveTo(ex - ov_pt, z_top_el)
            pr.lineTo(ex + W * 0.24 * sc_el, z_top_el + rh_pt * 0.85)
            pr.lineTo(ex + W * 0.76 * sc_el, z_top_el + rh_pt * 0.85)
            pr.lineTo(ex + W * sc_el + ov_pt, z_top_el)
            pr.close()
            c.drawPath(pr, fill=1, stroke=1)
        elif "mansard" in rk_el:
            pr = c.beginPath()
            pr.moveTo(ex - 220 * sc_el, z_top_el)
            pr.lineTo(ex + W * 0.14 * sc_el, z_top_el + rh_pt * 0.88)
            pr.lineTo(ex + W * 0.86 * sc_el, z_top_el + rh_pt * 0.88)
            pr.lineTo(ex + W * sc_el + 220 * sc_el, z_top_el)
            pr.close()
            c.drawPath(pr, fill=1, stroke=1)

    # Railings (only horizontal front-elevation railings strictly clamped inside [0, W]; skip Y-axis interior stair guardrails!)
    for rl in spec.get("railings") or []:
        st_r = st_map_el.get(rl["storey_id"])
        if not st_r:
            continue
        dx_r = abs(float(rl["end_mm"][0]) - float(rl["start_mm"][0]))
        dy_r = abs(float(rl["end_mm"][1]) - float(rl["start_mm"][1]))
        # Skip interior stairwell void railings perpendicular to facade or behind front setback zone
        if dx_r < 250 or dy_r > dx_r * 0.5:
            continue
        if max(float(rl["start_mm"][1]), float(rl["end_mm"][1])) > front_sb_mm + 2600:
            continue
        x_lo = max(0.0, min(W, min(float(rl["start_mm"][0]), float(rl["end_mm"][0]))))
        x_hi = max(0.0, min(W, max(float(rl["start_mm"][0]), float(rl["end_mm"][0]))))
        rw_r = x_hi - x_lo
        if rw_r < 250:
            continue
        rz0 = float(st_r["elevation_mm"])
        rh_r = float(rl.get("height_mm") or 1100)
        if rl.get("style") == "iron_baluster":
            c.setStrokeColor(colors.HexColor("#1E293B"))
            c.rect(ex + x_lo * sc_el, ey + rz0 * sc_el, rw_r * sc_el, rh_r * sc_el, fill=0, stroke=1)
            for bi in range(1, 14):
                bx_r = ex + (x_lo + rw_r * bi / 14.0) * sc_el
                c.line(bx_r, ey + rz0 * sc_el, bx_r, ey + (rz0 + rh_r) * sc_el)
        else:
            c.setFillColor(colors.HexColor("#E0F2FE"))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.rect(ex + x_lo * sc_el, ey + rz0 * sc_el, rw_r * sc_el, rh_r * sc_el, fill=1, stroke=1)

    # Hanging pendant fixtures
    c.setFillColor(colors.HexColor("#D97706"))
    for fx in spec.get("fixtures") or []:
        if "PENDANT" in str(fx.get("sku") or "") and fx["pos_mm"][1] < front_sb_mm + 1600:
            n_l = max(1, int(fx.get("qty") or 1))
            for li in range(n_l):
                lx_m = (W * (li + 1) / (n_l + 1)) if n_l > 1 else fx["pos_mm"][0]
                c.circle(ex + lx_m * sc_el, ey + fx["pos_mm"][2] * sc_el, 5.5, fill=1, stroke=1)

    # Elevation Markers on left
    c.setStrokeColor(colors.HexColor("#475569"))
    c.setLineWidth(0.55)
    for st in storeys:
        zp = ey + st["elevation_mm"] * sc_el
        c.setDash(4, 3)
        c.line(ex - 42, zp, ex + W * sc_el + 12, zp)
        c.setDash()
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        c.drawRightString(ex - 6, zp + 2, _fmt_elev(st["elevation_mm"]))
    c.setFont(f_bld, 10)
    c.drawCentredString(ex + (W * sc_el) / 2.0, ey - 28, "MẶT ĐỨNG CHÍNH TRỤC 1")

    # 2. Dynamic Longitudinal Section A-A at right (serrated stair risers, dropped RC beams, hatch & collision-free labels)
    sx_0, sy_0 = max(345.0, ex + W * sc_el + 80.0), 110.0
    draw_scale_bar(c, ex, ey - 48, den_el, f_reg, max_len_pt=max(60.0, min(120.0, W * sc_el)))
    draw_scale_bar(c, sx_0, sy_0 - 48, den_sec, f_reg, max_len_pt=120.0)
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.5)
    c.line(sx_0 - 15, sy_0, sx_0 + D * sc_sec + 18, sy_0)

    z_by_sid = {s["id"]: s["elevation_mm"] for s in storeys}
    h_by_sid = {s["id"]: s["height_mm"] for s in storeys}
    c.setFont(f_reg, 5.8)
    c.setFillColor(colors.HexColor("#475569"))
    seen_sec_buckets = set()
    for sp_it in spec.get("spaces") or []:
        # Narrow WC vestibules (`corridor`) are skipped like WCs: their label collided with the front room's
        if sp_it.get("kind") in ("void", "wc", "stair_hall", "courtyard", "balcony", "corridor"):
            continue
        r_sid = sp_it["storey_id"]
        if r_sid in z_by_sid:
            ry_c = sp_it["rect_mm"][1] + sp_it["rect_mm"][3] * 0.5
            # Avoid overlapping labels in the same horizontal band on one storey (e.g. split terrace/suite)
            bkt = (r_sid, int(round(ry_c / 3200.0)))
            if bkt in seen_sec_buckets:
                continue
            seen_sec_buckets.add(bkt)
            z_mid_sec = z_by_sid[r_sid] + float(h_by_sid.get(r_sid, 3400)) * 0.44
            lbl_sec = wrap_text_lines_pdf(str(sp_it.get("name") or sp_it["id"]), f_reg, 5.8, max(55.0, sp_it["rect_mm"][3] * sc_sec - 8.0), max_lines=2)
            for idx_sl, txt_sl in enumerate(lbl_sec):
                c.drawCentredString(sx_0 + ry_c * sc_sec, sy_0 + z_mid_sec * sc_sec - idx_sl * 7.2, txt_sl)

    slabs_by_sid = {sl["storey_id"]: sl for sl in (spec.get("slabs") or [])}
    stairs_by_sid = {st_i["storey_id"]: st_i for st_i in (spec.get("stairs") or [])}
    y_axes_sec = [float(g["coord_mm"]) for g in ((spec.get("grids") or {}).get("y_axes") or [])]

    def _draw_cut_hatch_rect(rx, ry, rw, rh):
        c.rect(rx, ry, rw, rh, fill=1, stroke=1)
        if rw >= 6.0 and rh >= 2.8:
            c.saveState()
            c.setStrokeColor(colors.HexColor("#94A3B8"))
            c.setLineWidth(0.35)
            step = max(4.0, rh * 1.4)
            xh = rx + 2.0
            while xh < rx + rw - 2.0:
                c.line(xh, ry, min(rx + rw, xh + rh), ry + rh)
                xh += step
            c.restoreState()

    for s_idx, st in enumerate(storeys):
        z0 = st["elevation_mm"]
        zp = sy_0 + z0 * sc_sec
        hp = st["height_mm"] * sc_sec
        sl_obj = slabs_by_sid.get(st["id"])
        sl_y0 = float(sl_obj["rect_mm"][1]) if sl_obj else front_sb_mm
        sl_d = float(sl_obj["rect_mm"][3]) if sl_obj else build_d
        voids_s = (sl_obj.get("void_rects_mm") or []) if sl_obj else []
        c.setFillColor(colors.HexColor("#1E293B"))
        if not voids_s or s_idx == 0:
            _draw_cut_hatch_rect(sx_0 + sl_y0 * sc_sec, zp - 3.8, sl_d * sc_sec, 3.8)
        else:
            vy0 = float(voids_s[0][1])
            vy1 = vy0 + float(voids_s[0][3])
            if vy0 > sl_y0:
                _draw_cut_hatch_rect(sx_0 + sl_y0 * sc_sec, zp - 3.8, (vy0 - sl_y0) * sc_sec, 3.8)
            if sl_y0 + sl_d > vy1:
                _draw_cut_hatch_rect(sx_0 + vy1 * sc_sec, zp - 3.8, (sl_y0 + sl_d - vy1) * sc_sec, 3.8)
        # Dropped RC beams along Y-grid axes
        if s_idx > 0:
            c.setFillColor(colors.HexColor("#334155"))
            # real cut beams (transverse X-beams of the storey below at this grid line), not a fixed 200x350
            below_sid = storeys[s_idx - 1]["id"]
            for yg_m in y_axes_sec:
                if sl_y0 <= yg_m <= sl_y0 + sl_d:
                    cut = [bm["size_mm"] for bm in (spec.get("beams") or [])
                           if bm.get("storey_id") == below_sid and abs(bm["start_mm"][1] - bm["end_mm"][1]) < 1
                           and abs(bm["start_mm"][1] - yg_m) < 400]
                    bw_mm, bh_mm = (max(cut, key=lambda z: z[1]) if cut else (200, 350))[:2]
                    bm_h_pt = max(4.0, float(bh_mm) * sc_sec)
                    bm_w_pt = max(2.8, float(bw_mm) * sc_sec)
                    c.rect(sx_0 + yg_m * sc_sec - bm_w_pt * 0.5, zp - 3.8 - bm_h_pt, bm_w_pt, bm_h_pt, fill=1, stroke=1)
        if not st.get("is_roof"):
            c.setFillColor(colors.HexColor("#64748B"))
            c.rect(sx_0 + front_sb_mm * sc_sec, zp, max(2.5, 200 * sc_sec), hp, fill=1, stroke=1)
            c.rect(sx_0 + (D - rear_sb - 200) * sc_sec, zp, max(2.5, 200 * sc_sec), hp, fill=1, stroke=1)
            st_fl = stairs_by_sid.get(st["id"])
            if st_fl:
                sty0 = float(st_fl["rect_mm"][1])
                styd = float(st_fl["rect_mm"][3])
                sx_a = sx_0 + sty0 * sc_sec
                sx_b = sx_0 + (sty0 + styd * 0.72) * sc_sec
                sx_land_end = sx_0 + (sty0 + styd) * sc_sec
                zp_mid = zp + hp * 0.50
                zp_top = zp + hp
                # Draw serrated zig-zag stepped stair profile (Flight 1 up -> Mid-Landing -> Flight 2 up)
                n_s_steps = 8
                c.setStrokeColor(colors.HexColor("#1E293B"))
                c.setLineWidth(0.85)
                p_st1 = c.beginPath()
                p_st1.moveTo(sx_a, zp)
                dx_1 = (sx_b - sx_a) / n_s_steps
                dz_1 = (zp_mid - zp) / n_s_steps
                for si in range(n_s_steps):
                    p_st1.lineTo(sx_a + si * dx_1, zp + (si + 1) * dz_1)
                    p_st1.lineTo(sx_a + (si + 1) * dx_1, zp + (si + 1) * dz_1)
                # Mid-landing horizontal soffit + Flight 2 serrated return
                p_st1.lineTo(sx_land_end, zp_mid)
                dx_2 = (sx_land_end - sx_a) * 0.72 / n_s_steps
                dz_2 = (zp_top - zp_mid) / n_s_steps
                cur_x2 = sx_b
                for si in range(n_s_steps):
                    p_st1.lineTo(cur_x2, zp_mid + (si + 1) * dz_2)
                    cur_x2 -= dx_2
                    p_st1.lineTo(cur_x2, zp_mid + (si + 1) * dz_2)
                c.drawPath(p_st1, fill=0, stroke=1)
                # Sloped RC waist soffit & 950mm handrail line
                c.setStrokeColor(colors.HexColor("#475569"))
                c.setLineWidth(0.6)
                c.line(sx_a + 1.5, zp - 2.2, sx_b + 1.5, zp_mid - 2.2)
                hr_h = max(7.0, 950.0 * sc_sec)
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.line(sx_a, zp + hr_h, sx_b, zp_mid + hr_h)
                c.line(sx_b, zp_mid + hr_h, sx_a, zp_top + hr_h)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.2)
        c.drawString(sx_0 + D * sc_sec + 6, zp + 1.5, f"{_fmt_elev(z0)} ({st['id']})")

    is_pitched_s = any(k in rk_el for k in ("nhật", "japanese", "hip", "thái", "thai", "ngói", "gable", "mansard"))
    roof_top_pt = sy_0 + z_roof_base * sc_sec
    if is_pitched_s:
        z_sec_top = sy_0 + total_h_mm * sc_sec
        slope_pct_s = float(spec.get("roof_slope_pct") or 38.0)
        rh_sec_pt = min(2800.0, max(900.0, (W * 0.5 + 450.0) * max(18.0, slope_pct_s) / 100.0)) * sc_sec
        roof_top_pt = z_sec_top + rh_sec_pt
        r_x0 = sx_0 + (front_sb_mm - 450.0) * sc_sec
        r_x1 = sx_0 + (D - rear_sb + 450.0) * sc_sec
        r_xm = (r_x0 + r_x1) * 0.5
        c.setFillColor(colors.HexColor(pal.get("roof_hex") or "#334155"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        ps_r = c.beginPath()
        ps_r.moveTo(r_x0, z_sec_top)
        ps_r.lineTo(r_x0 + (r_x1 - r_x0) * 0.22 if any(k in rk_el for k in ("nhật", "japanese", "hip", "mansard")) else r_xm, roof_top_pt)
        ps_r.lineTo(r_x1 - (r_x1 - r_x0) * 0.22 if any(k in rk_el for k in ("nhật", "japanese", "hip", "mansard")) else r_xm, roof_top_pt)
        ps_r.lineTo(r_x1, z_sec_top)
        ps_r.close()
        c.drawPath(ps_r, fill=1, stroke=1)
    sky_fe = next((f for f in (spec.get("facade_elements") or []) if f.get("kind") == "skylight"), None)
    if sky_fe:
        z_roof_p = sy_0 + z_roof_base * sc_sec
        sy_a, sy_b = sky_fe["bbox_min_mm"][1], sky_fe["bbox_max_mm"][1]
        sky_xc = sx_0 + ((sy_a + sy_b) * 0.5) * sc_sec
        if is_pitched_s:
            # Draw shaft leader through roof void and place glazed skylight louver & label clearly above ridge
            c.saveState()
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setDash(2, 2)
            c.line(sky_xc, z_roof_p + 2, sky_xc, roof_top_pt + 2)
            c.restoreState()
            z_glass = roof_top_pt + 2
        else:
            z_glass = z_roof_p + 8
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setFillColor(colors.HexColor("#BAE6FD"))
        c.rect(sx_0 + sy_a * sc_sec, z_glass, (sy_b - sy_a) * sc_sec, 5, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.0)
        c.drawCentredString(sky_xc, z_glass + 10, "Mái kính cường lực Giếng trời")
    if rear_sb >= 800:
        c.setFont(f_reg, 6.5)
        c.setFillColor(colors.HexColor("#0F172A"))
        # Left-aligned just outside the rear wall: centred in a 1.5m yard the text ran over the wall
        c.drawString(sx_0 + (D - rear_sb) * sc_sec + 3.0, sy_0 + 18, f"Sân sau {rear_sb/1000:.1f}m")
    c.setFont(f_bld, 9.5)
    c.drawCentredString(sx_0 + (D * sc_sec) / 2.0, sy_0 - 28, "MẶT CẮT DỌC A-A (QUA CẦU THANG & CÁC TẦNG)")
    c.showPage()

    # ==================== SHEET KT-04: CHI TIẾT CẤU TẠO & THỐNG KÊ CỬA / THIẾT BỊ ====================
    _draw_title_block("KT-04", "CHI TIẾT CẤU TẠO KIẾN TRÚC\n& BẢNG THỐNG KÊ CỬA - THIẾT BỊ", "1:25 / Thống kê")
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.rect(48, 455, 410, 340, fill=0, stroke=1)
    c.setFont(f_bld, 9.0)
    sb_detail_txt = str(spec.get("signboard_text") or "").strip()
    det1_title = "CHI TIẾT 01 — KẾT CẤU CONSOLE MẶT TIỀN / HỘP BIỂN & BỒN CÂY (1:25)" if sb_detail_txt else "CHI TIẾT 01 — CẤU TẠO GỜ CHẮN NƯỚC & BỒN CÂY BAN CÔNG MẶT TIỀN (1:25)"
    c.drawString(60, 775, det1_title)
    dx0, dy0 = 62, 520
    c.setFillColor(colors.HexColor("#475569"))
    c.rect(dx0, dy0, 48, 165, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#94A3B8"))
    c.rect(dx0 + 48, dy0 + 20, 110, 12, fill=1, stroke=1)
    c.rect(dx0 + 48, dy0 + 135, 22, 12, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0284C7"))
    c.rect(dx0 + 60, dy0 + 75, 88, 78, fill=0, stroke=1)
    c.setFillColor(colors.HexColor("#15803D"))
    c.roundRect(dx0 + 64, dy0 + 145, 80, 36, 6, fill=1, stroke=0)
    c.setFillColor(colors.HexColor(pal.get("wood_hex") or "#C28A52"))
    c.rect(dx0 + 158, dy0 + 5, 11, 165, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    c.drawString(dx0 + 176, dy0 + 145, "← Cây xanh ngoại thất + giá thể sỏi nhẹ")
    c.drawString(dx0 + 176, dy0 + 112, "← Máng FRP chống thấm + thoát Ø42")
    c.drawString(dx0 + 176, dy0 + 78, f"← Mặt dựng + chữ nổi '{sb_detail_txt}'" if sb_detail_txt else "← Tấm ốp mặt dựng WPC / đá tự nhiên")
    c.drawString(dx0 + 176, dy0 + 40, "← Khung thép hộp mạ kẽm 40×80×2mm")
    c.drawString(dx0 + 176, dy0 + 12, "← Gờ móc nước chống ố mặt tiền")

    # Detail Box 2: Sunken Wetroom Floor Waterproofing (-50mm)
    c.rect(475, 455, 435, 340, fill=0, stroke=1)
    c.setFont(f_bld, 9.0)
    c.drawString(488, 775, "CHI TIẾT 02 — CẤU TẠO SÀN ÂM WC CHỐNG THẤM (-50mm) & VÉN TƯỜNG")
    wx0, wy0 = 515, 535
    c.setFillColor(colors.HexColor("#475569"))
    c.rect(wx0, wy0 + 35, 85, 32, fill=1, stroke=1)  # Bedroom slab
    c.rect(wx0 + 85, wy0, 32, 67, fill=1, stroke=1)  # Step-down beam/curb
    c.rect(wx0 + 117, wy0, 175, 32, fill=1, stroke=1)  # Sunken WC slab (-50mm)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(2.0)
    c.line(wx0 + 117, wy0 + 34, wx0 + 288, wy0 + 34)
    c.line(wx0 + 288, wy0 + 34, wx0 + 288, wy0 + 135)  # 300mm wall upstand!
    c.setLineWidth(0.8)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 7.5)
    c.drawString(wx0 + 10, wy0 + 150, "• Hạ cốt bản sàn BTCT khu WC âm -50mm so với sàn phòng ngủ")
    c.drawString(wx0 + 10, wy0 + 134, "• Màng chống thấm 2 thành phần gốc Polymer-XM (nét đỏ) vén cao +300mm")
    c.drawString(wx0 + 10, wy0 + 118, "• Quấn thanh trương nở Hyperstop cổ ống thoát phân Ø110 & phễu thu Ø60")
    c.drawString(wx0 + 10, wy0 + 102, "• Cán vữa tạo dốc 1.5% về phễu thoát sàn + lát gạch nhám 300×300mm")

    # Door/Window schedule (grouped by type, from the model) then procurement BOM, sharing y=40..437
    tx0, ty_top = 48, 415
    sch_rows = opening_schedule_rows(spec, cat)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(tx0, ty_top, 862, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.5)
    c.drawString(tx0 + 10, ty_top + 7, f"BẢNG THỐNG KÊ CỬA ĐI - CỬA SỔ ({sum(r['count'] for r in sch_rows)} bộ, {len(sch_rows)} loại — trích xuất tự động từ mô hình)")
    sc_x = [tx0, tx0 + 42, tx0 + 470, tx0 + 570, tx0 + 630, tx0 + 760, tx0 + 800, tx0 + 862]
    c.setStrokeColor(colors.HexColor("#CBD5E1"))  # detail 02 above leaves a red 2 pt pen
    c.setLineWidth(0.8)
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(tx0, ty_top - 15, 862, 15, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.0)
    for ci, h_txt in enumerate(["Ký hiệu", "Loại / Vật liệu (catalog)", "Rộng × Cao", "Bậu cửa", "Vị trí (tầng)", "SL", "Ghi chú"]):
        c.drawString(sc_x[ci] + 4, ty_top - 11, h_txt)
    sch_y = ty_top - 15
    max_sch = max(1, min(len(sch_rows), 12))
    for r_i, r in enumerate(sch_rows[:max_sch]):
        sch_y -= 13
        c.setFillColor(colors.HexColor("#FFFFFF" if r_i % 2 == 0 else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(tx0, sch_y, 862, 13, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        c.drawString(sc_x[0] + 6, sch_y + 4, r["mark"])
        c.setFont(f_reg, 6.6)
        c.drawString(sc_x[1] + 4, sch_y + 4, str(r["name"])[:88])
        c.drawCentredString((sc_x[2] + sc_x[3]) / 2, sch_y + 4, f"{r['width_mm']} × {r['height_mm']}")
        c.drawCentredString((sc_x[3] + sc_x[4]) / 2, sch_y + 4, "—" if r["sill_mm"] is None else str(r["sill_mm"]))
        c.drawString(sc_x[4] + 4, sch_y + 4, ", ".join(r["storeys"])[:30])
        c.drawCentredString((sc_x[5] + sc_x[6]) / 2, sch_y + 4, str(r["count"]))
        c.drawString(sc_x[6] + 4, sch_y + 4, "kính trong" if r["interior_glazing"] else "")
    if len(sch_rows) > max_sch:
        sch_y -= 10
        c.setFont(f_reg, 6.4)
        c.drawString(tx0 + 4, sch_y + 2, f"… còn {len(sch_rows) - max_sch} loại: xem bảng đầy đủ trong opening_schedule.csv")
    ty_top = sch_y - 30
    tx0 = 48
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(tx0, ty_top, 862, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.5)
    c.drawString(tx0 + 10, ty_top + 7, "THIẾT BỊ & VẬT TƯ CHÍNH (TRÍCH BOM MUA SẮM, TỪ MÔ HÌNH IFC4)")

    cols_x = [tx0, tx0 + 165, tx0 + 530, tx0 + 610, tx0 + 685, tx0 + 775, tx0 + 862]
    hdr_s = ["Mã SKU Catalog", "Quy cách kỹ thuật & Vật liệu", "Số lượng", "Đơn vị", "Đơn giá DEMO", "Thành tiền (VND)"]
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(tx0, ty_top - 18, 862, 18, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.5)
    for ci, h_txt in enumerate(hdr_s):
        c.drawString(cols_x[ci] + 6, ty_top - 13, h_txt)

    bom_rows = est_data.get("procurement_bom", [])[:16]
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    for r_i, b in enumerate(bom_rows):
        ry = ty_top - 18 - (r_i + 1) * 20
        if ry < 40:
            break
        c.setFillColor(colors.HexColor("#FFFFFF" if r_i % 2 == 0 else "#F8FAFC"))
        c.rect(tx0, ry, 862, 20, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.0)
        c.drawString(cols_x[0] + 5, ry + 6, b["sku"][:26])
        c.setFont(f_reg, 7.0)
        c.drawString(cols_x[1] + 5, ry + 6, b["name"][:64])
        c.drawCentredString((cols_x[2] + cols_x[3]) / 2, ry + 6, str(b["total_qty"]))
        c.drawCentredString((cols_x[3] + cols_x[4]) / 2, ry + 6, b["unit"])
        c.drawRightString(cols_x[5] - 6, ry + 6, f"{b['unit_price_vnd']:,}")
        c.setFont(f_bld, 7.0)
        c.drawRightString(cols_x[6] - 6, ry + 6, f"{b['total_vnd']:,}")

    c.showPage()

    # ==================== SHEET KT-02B: MẶT BẰNG MÁI & THOÁT NƯỚC MÁI (TCVN 5671:2012) ====================
    sc_rf, den_rf = snap_scale(min(540.0 / max(4500.0, W + 1600.0), 540.0 / max(9000.0, D + 1600.0)), 0.036)
    _draw_title_block("KT-02B", "MẶT BẰNG MÁI & HỆ THOÁT NƯỚC MÁI\nĐỘ DỐC - Ô LẤY SÁNG (TCVN 5671:2012)", scale_label(den_rf))
    _record_scale(sc_rf)
    draw_scale_bar(c, 58, 42, den_rf, f_bld)
    rx0_pt, ry0_pt = 110.0, 120.0
    ov_mm = 500.0 if any(k in rk_el for k in ("nhật", "japanese", "hip", "thái", "thai", "ngói", "gable", "mansard")) else 180.0
    rf_w_mm = W + 2.0 * ov_mm
    rf_d_mm = build_d + 2.0 * ov_mm
    c.setStrokeColor(colors.HexColor("#64748B"))
    c.setDash(4, 3)
    c.rect(rx0_pt, ry0_pt + front_sb_mm * sc_rf, W * sc_rf, build_d * sc_rf, fill=0, stroke=1)
    c.setDash()
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    ox_r = rx0_pt - ov_mm * sc_rf
    oy_r = ry0_pt + (front_sb_mm - ov_mm) * sc_rf
    rw_p, rd_p = rf_w_mm * sc_rf, rf_d_mm * sc_rf
    c.rect(ox_r, oy_r, rw_p, rd_p, fill=1, stroke=1)
    is_hip = any(k in rk_el for k in ("nhật", "japanese", "hip"))
    is_gable = any(k in rk_el for k in ("thái", "thai", "ngói", "gable"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.0)
    if is_hip or is_gable:
        inset_x = rw_p * 0.28 if is_hip else 0.0
        cy_r = oy_r + rd_p * 0.5
        c.line(ox_r + inset_x, cy_r, ox_r + rw_p - inset_x, cy_r)
        if is_hip:
            c.line(ox_r, oy_r, ox_r + inset_x, cy_r)
            c.line(ox_r, oy_r + rd_p, ox_r + inset_x, cy_r)
            c.line(ox_r + rw_p, oy_r, ox_r + rw_p - inset_x, cy_r)
            c.line(ox_r + rw_p, oy_r + rd_p, ox_r + rw_p - inset_x, cy_r)
    # Drainage diagonal slope valleys & rainwater downspouts (Ø90)
    if not (is_hip or is_gable):
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.55)
        c.setDash(3, 2)
        c.line(ox_r, oy_r, ox_r + rw_p, oy_r + rd_p)
        c.line(ox_r + rw_p, oy_r, ox_r, oy_r + rd_p)
        c.setDash()
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setFillColor(colors.HexColor("#0284C7"))
    c.setFont(f_bld, 7.2)
    slope_label_txt = f"i = {float(spec.get('roof_slope_pct') or 32.0):.0f}%" if (is_hip or is_gable) else "i = 2.0%"
    for sy_mul, dy_arr in ((0.28, -28.0), (0.72, 28.0)):
        ax_m = ox_r + rw_p * 0.5
        ay_m = oy_r + rd_p * sy_mul
        c.line(ax_m, ay_m, ax_m, ay_m + dy_arr)
        c.drawString(ax_m + 6, ay_m + dy_arr * 0.5, slope_label_txt)
    for gx_p, gy_p in ((ox_r + 12, oy_r + 12), (ox_r + rw_p - 12, oy_r + 12), (ox_r + 12, oy_r + rd_p - 12), (ox_r + rw_p - 12, oy_r + rd_p - 12)):
        c.circle(gx_p, gy_p, 4.0, fill=1, stroke=0)
    if sky_fe:
        smin, smax = sky_fe["bbox_min_mm"], sky_fe["bbox_max_mm"]
        sx_sk = rx0_pt + smin[0] * sc_rf
        sy_sk = ry0_pt + smin[1] * sc_rf
        sw_sk = max(14.0, (smax[0] - smin[0]) * sc_rf)
        sd_sk = max(14.0, (smax[1] - smin[1]) * sc_rf)
        c.setFillColor(colors.HexColor("#BAE6FD"))
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.rect(sx_sk, sy_sk, sw_sk, sd_sk, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawCentredString(sx_sk + sw_sk * 0.5, sy_sk + sd_sk * 0.5 - 3, "GIẾNG TRỜI")
    # Notes box & roof outer dimensions
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 8.0)
    c.drawCentredString(ox_r + rw_p * 0.5, oy_r - 18, f"Rộng mái phủ bì: {int(round(rf_w_mm))} mm")
    c.drawString(ox_r + rw_p + 18, oy_r + rd_p * 0.5, f"Dài mái: {int(round(rf_d_mm))} mm")
    c.setFont(f_bld, 8.8)
    c.drawString(520, 680, "THÔNG SỐ KỸ THUẬT MÁI (ĐỒNG BỘ 3D):")
    c.setFont(f_reg, 8.0)
    roof_notes = [
        f"• Kiểu mái đồng bộ 3D: {spec.get('roof_type') or rk_el}",
        f"• Độ dốc thoát nước / mái: {slope_label_txt}",
        f"• Độ vươn diềm mái (Overhang): {int(round(ov_mm))} mm",
        "• 04 phễu thu & ống thoát nước mưa uPVC Ø90 gắn theo góc diềm mái",
        "• Máng xối thu nước chống thấm 2 lớp Polymer-XM + vén chân tường thu 200mm",
    ]
    for rni, rnt in enumerate(roof_notes):
        c.drawString(520, 656 - rni * 18, rnt)
    c.showPage()

    # ==================== SHEET KT-05: CHI TIẾT CẦU THANG & LAN CAN TỶ LỆ 1:20 (TCVN 5671:2012) ====================
    st_primary = (spec.get("stairs") or [None])[0]
    if st_primary:
        sx0_st, sy0_st, sw_st, sd_st = [float(v) for v in st_primary["rect_mm"]]
        sc_dt_st, den_dt_st = snap_scale(min(320.0 / max(1400.0, sw_st), 520.0 / max(2400.0, sd_st)), 0.145)
        _draw_title_block("KT-05", "CHI TIẾT CẤU TẠO CẦU THANG & LAN CAN\nMẶT BẰNG - MẶT CẮT THANG (TCVN 5671:2012)", scale_label(den_dt_st))
        _record_scale(sc_dt_st)
        draw_scale_bar(c, 58, 42, den_dt_st, f_bld)
        st_ox, st_oy = 88.0, 145.0
        # Left: 1:20 Enlarged Stair Plan with tread numbers directly from stair_plan_parts
        pp_dt = stair_plan_parts(st_primary, W)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        c.rect(st_ox, st_oy, sw_st * sc_dt_st, sd_st * sc_dt_st, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#E2E8F0"))
        for lx0, ly0, lx1, ly1 in pp_dt.get("landings") or []:
            c.rect(st_ox + (lx0 - sx0_st) * sc_dt_st, st_oy + (ly0 - sy0_st) * sc_dt_st, (lx1 - lx0) * sc_dt_st, (ly1 - ly0) * sc_dt_st, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#FFFFFF"))
        for ti, (tx0, ty0, tx1, ty1) in enumerate(pp_dt.get("treads") or []):
            rx_t = st_ox + (tx0 - sx0_st) * sc_dt_st
            ry_t = st_oy + (ty0 - sy0_st) * sc_dt_st
            rw_t = (tx1 - tx0) * sc_dt_st
            rh_t = (ty1 - ty0) * sc_dt_st
            c.rect(rx_t, ry_t, rw_t, rh_t, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 5.8)
            c.drawCentredString(rx_t + rw_t * 0.5, ry_t + rh_t * 0.5 - 2, str(ti + 1))
            c.setFillColor(colors.HexColor("#FFFFFF"))
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 9.0)
        c.drawCentredString(st_ox + sw_st * sc_dt_st * 0.5, st_oy - 22, f"MẶT BẰNG THANG {st_primary['id']} ({int(sw_st)}×{int(sd_st)} mm)")

        # Right: 1:20 Stair Flight Section + Specification Table
        sec_x, sec_y = 480.0, 250.0
        n_ris = max(10, int(st_primary.get("num_risers") or 21))
        riser_h = float(st_primary.get("riser_height_mm") or 165.0)
        tread_d = float(st_primary.get("tread_depth_mm") or 260.0)
        fl1_n = int(st_primary.get("flight1_risers") or min(10, (n_ris + 1) // 2))
        sc_sec_st = min(340.0 / max(1800.0, fl1_n * tread_d + 900.0), 260.0 / max(1600.0, fl1_n * riser_h))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        pst = c.beginPath()
        pst.moveTo(sec_x, sec_y)
        for ri in range(fl1_n):
            pst.lineTo(sec_x + ri * tread_d * sc_sec_st, sec_y + (ri + 1) * riser_h * sc_sec_st)
            pst.lineTo(sec_x + (ri + 1) * tread_d * sc_sec_st, sec_y + (ri + 1) * riser_h * sc_sec_st)
        land_x = sec_x + fl1_n * tread_d * sc_sec_st
        land_y = sec_y + fl1_n * riser_h * sc_sec_st
        pst.lineTo(land_x + 900.0 * sc_sec_st, land_y)
        pst.lineTo(land_x + 900.0 * sc_sec_st, land_y - 120.0 * sc_sec_st)
        pst.lineTo(sec_x + 120.0 * sc_sec_st, sec_y - 120.0 * sc_sec_st)
        pst.close()
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.drawPath(pst, fill=1, stroke=1)
        # Handrail at 950mm height + elevation markers
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(1.3)
        hr_pt = 950.0 * sc_sec_st
        c.line(sec_x, sec_y + hr_pt, land_x, land_y + hr_pt)
        c.line(land_x, land_y + hr_pt, land_x + 900.0 * sc_sec_st, land_y + hr_pt)
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setDash(3, 2)
        c.line(sec_x - 16, sec_y, land_x + 900.0 * sc_sec_st + 24, sec_y)
        c.line(sec_x - 16, land_y, land_x + 900.0 * sc_sec_st + 24, land_y)
        c.setDash()
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.4)
        c.drawString(land_x + 900.0 * sc_sec_st + 4, sec_y + 2, "Cốt sàn xuất phát")
        c.drawString(land_x + 900.0 * sc_sec_st + 4, land_y + 2, f"+{fl1_n * riser_h / 1000:.2f}m (Chiếu nghỉ)")
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 9.0)
        c.drawString(sec_x, sec_y - 34, "MẶT CẮT BẬC THANG & BẢN ĐAN BTCT DÀY 120MM")
        c.setFont(f_reg, 8.0)
        blondel = 2.0 * riser_h + tread_d
        st_specs = [
            f"• Tổng số bậc / tầng: {n_ris} bậc (Vế 1: {fl1_n} bậc)",
            f"• Chiều cao cổ bậc (h): {riser_h:.1f} mm · Mặt bậc (b): {tread_d:.1f} mm",
            f"• Kiểm tra công thức Blondel (2h + b): {blondel:.0f} mm (Chuẩn 600–640 mm)",
            "• Chiều cao lan can / tay vịn an toàn: 950 mm (Kính cường lực 10mm / tay vịn gỗ)",
            "• Kết cấu bản thang BTCT M250 dày 120mm, thép chịu lực Ø10a150 + cấu tạo Ø8a200",
        ]
        for ssi, sst in enumerate(st_specs):
            c.drawString(sec_x, sec_y - 62 - ssi * 18, sst)
        c.showPage()

    # ==================== SHEET KT-06: CHI TIẾT PHÒNG VỆ SINH & CHỐNG THẤM TỶ LỆ 1:20 (TCVN 5671:2012) ====================
    wc_sp = next((sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "wc" and isinstance(sp.get("rect_mm"), list)), None)
    if wc_sp:
        wx0_r, wy0_r, ww_r, wd_r = [float(v) for v in wc_sp["rect_mm"][:4]]
        sc_wc, den_wc = snap_scale(min(360.0 / max(1200.0, ww_r), 480.0 / max(1500.0, wd_r)), 0.145)
        _draw_title_block("KT-06", f"CHI TIẾT PHÒNG VỆ SINH ({wc_sp.get('name', wc_sp['id'])})\nBỐ TRÍ THIẾT BỊ - DỐC NƯỚC - ỐP LÁT (TCVN 5671:2012)", scale_label(den_wc))
        _record_scale(sc_wc)
        draw_scale_bar(c, 58, 42, den_wc, f_bld)
        w_ox, w_oy = 92.0, 165.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.4)
        c.rect(w_ox, w_oy, ww_r * sc_wc, wd_r * sc_wc, fill=1, stroke=1)
        # Draw WC fixtures inside this room
        for fx in spec.get("fixtures") or []:
            if fx.get("storey_id") != wc_sp.get("storey_id"):
                continue
            fpx, fpy = float((fx.get("pos_mm") or [0, 0])[0]), float((fx.get("pos_mm") or [0, 0])[1])
            if wx0_r <= fpx <= wx0_r + ww_r and wy0_r <= fpy <= wy0_r + wd_r:
                citem_w = cat.get(fx.get("sku"), {}) or {}
                bb_w = citem_w.get("bbox_mm") or [500, 450, 750]
                fw_w = max(8.0, float(bb_w[0]) * sc_wc)
                fd_w = max(8.0, float(bb_w[1]) * sc_wc)
                draw_fixture_symbol_pdf(
                    c, fx.get("sku") or "", citem_w,
                    w_ox + (fpx - wx0_r) * sc_wc, w_oy + (fpy - wy0_r) * sc_wc, fw_w, fd_w,
                    rot_deg=float(fx.get("rot_deg", 0)), f_reg=f_reg, f_bld=f_bld,
                )
        # Floor drain + slope lines (label kept strictly inside room!)
        fd_x, fd_y = w_ox + ww_r * 0.78 * sc_wc, w_oy + wd_r * 0.20 * sc_wc
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.circle(fd_x, fd_y, 5.5, fill=0, stroke=1)
        c.line(w_ox + 6, w_oy + wd_r * sc_wc - 6, fd_x - 4, fd_y + 4)
        c.line(w_ox + 6, w_oy + 6, fd_x - 4, fd_y - 4)
        c.setFont(f_reg, 6.4)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawRightString(fd_x - 8, fd_y - 2, "Phễu Ø60 (i=1.5%)")
        c.setFont(f_bld, 9.0)
        c.drawCentredString(w_ox + ww_r * sc_wc * 0.5, w_oy - 22, f"MẶT BẰNG WC {int(round(ww_r))}×{int(round(wd_r))} mm ({wc_sp['storey_id']})")
        # Right panel: wall tiling & waterproofing elevation specification + section diagram
        c.drawString(500, 680, "CHI TIẾT MẶT CẮT CHỐNG THẤM & ỐP LÁT WC:")
        c.setFont(f_reg, 8.0)
        wc_notes = [
            f"• Kích thước thông thủy WC đồng bộ 3D/OpenBIM: {int(round(ww_r))} × {int(round(wd_r))} mm",
            "• Hạ cốt bản sàn BTCT -50 mm so với hành lang / phòng ngủ lân cận",
            "• Quét màng chống thấm 2 thành phần vén chân tường cao +300 mm toàn chu vi",
            "• Cổ ống xuyên sàn Ø110 / Ø90 / Ø60 đổ vữa không co ngót + thanh trương nở Hyperstop",
            "• Gạch lát nền chống trượt 300×300 mm tạo dốc 1.5% về phễu thu; ốp tường cao 2400 mm",
        ]
        for wni, wnt in enumerate(wc_notes):
            c.drawString(500, 654 - wni * 18, wnt)
        # Sunken WC slab & waterproofing upstand diagram below notes
        dx_wc, dy_wc = 515.0, 290.0
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(500, 235, 405, 300, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#475569"))
        c.rect(dx_wc, dy_wc + 28, 70, 26, fill=1, stroke=1)
        c.rect(dx_wc + 70, dy_wc, 26, 54, fill=1, stroke=1)
        c.rect(dx_wc + 96, dy_wc, 195, 26, fill=1, stroke=1)
        c.rect(dx_wc + 291, dy_wc, 22, 190, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(2.2)
        c.line(dx_wc + 96, dy_wc + 28, dx_wc + 289, dy_wc + 28)
        c.line(dx_wc + 289, dy_wc + 28, dx_wc + 289, dy_wc + 125)
        c.setLineWidth(0.9)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.6)
        c.drawString(dx_wc, dy_wc - 26, "MẶT CẮT CẤU TẠO SÀN ÂM WC (-50mm) & MÀNG CHỐNG THẤM VÉN +300mm")
        c.setFont(f_reg, 6.8)
        c.drawString(dx_wc + 106, dy_wc + 42, "← Vữa tạo dốc i=1.5% + Màng chống thấm (đỏ)")
        c.drawString(dx_wc + 106, dy_wc + 96, "← Gạch ốp tường 300×600 cao +2400mm")
        c.showPage()

    append_mep_and_struct_pdf_sheets(c, spec, _draw_title_block, f_reg, f_bld)

    # ==================== OPTIONAL SHEET NT-01: INTERIOR STUDIO ARCHITECTURE, COVE CEILINGS & CNC CUTLIST ====================
    ist_meta = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) and spec["interior_studio"].get("enabled") else None
    if ist_meta:
        sc_nt, den_nt = snap_scale(min(210.0 / max(4000.0, W), 595.0 / max(10000.0, D)), 0.032)
        _draw_title_block("NT-01", f"KIẾN TRÚC NỘI THẤT STUDIO ({ist_meta.get('style_id', '').upper()})\nTRẦN ĐÈN HẮT KHE & THỐNG KÊ TỦ ĐO ĐÓNG CNC", scale_label(den_nt) + " / Nội thất")
        occ_st = [s for s in storeys if not s.get("is_roof")][:2]
        for idx_nt, st_nt in enumerate(occ_st):
            ox_n = 76.0 + idx_nt * max(272.0, W * sc_nt + 54.0)
            oy_n = 120.0
            _draw_plan_on_pdf(st_nt, ox_n, oy_n, sc_nt)
            sid_n = st_nt["id"]
            # Overlay Interior Studio ceiling coves (dashed warm gold), feature walls (bold walnut/terracotta) & area rugs
            for ie in spec.get("interior_elements") or []:
                if ie.get("storey_id") != sid_n:
                    continue
                bmin, bmax = ie["bbox_min_mm"], ie["bbox_max_mm"]
                ix0, iy0 = ox_n + bmin[0] * sc_nt, oy_n + bmin[1] * sc_nt
                iw, idp = max(2.0, (bmax[0] - bmin[0]) * sc_nt), max(2.0, (bmax[1] - bmin[1]) * sc_nt)
                ik = ie.get("kind", "")
                if ik == "ceiling_cove":
                    c.setStrokeColor(colors.HexColor("#D97706"))
                    c.setLineWidth(0.9)
                    c.setDash(3, 2)
                    c.rect(ix0 + 5, iy0 + 5, max(4.0, iw - 10), max(4.0, idp - 10), fill=0, stroke=1)
                    c.setDash()
                elif ik == "feature_wall_panel":
                    c.setFillColor(colors.HexColor("#92400E"))
                    c.setStrokeColor(colors.HexColor("#78350F"))
                    c.rect(ix0, iy0, max(3.5, iw), max(3.5, idp), fill=1, stroke=1)
                elif ik == "area_rug":
                    c.setStrokeColor(colors.HexColor("#B45309"))
                    c.setLineWidth(0.5)
                    c.roundRect(ix0, iy0, iw, idp, 3, fill=0, stroke=1)
            # Overlay Studio Camera markers (`CAM-05..CAM-08`)
            for icam in spec.get("interior_cameras") or []:
                if icam.get("storey_id") != sid_n:
                    continue
                cx_m, cy_m = ox_n + icam["location_mm"][0] * sc_nt, oy_n + icam["location_mm"][1] * sc_nt
                tx_m, ty_m = ox_n + icam["target_mm"][0] * sc_nt, oy_n + icam["target_mm"][1] * sc_nt
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setFillColor(colors.HexColor("#DC2626"))
                c.setLineWidth(0.8)
                c.circle(cx_m, cy_m, 3.2, fill=1, stroke=0)
                c.line(cx_m, cy_m, cx_m + (tx_m - cx_m) * 0.45, cy_m + (ty_m - cy_m) * 0.45)
                c.setFont(f_bld, 5.6)
                c.drawString(cx_m + 4, cy_m + 3, icam["id"][:2].upper())

        # Right Panel: Style DNA Palette Swatches + CNC Millwork Board Nesting Summary (`1220x2440mm`)
        rx_p, ry_p = 610, 735
        c.setFillColor(colors.HexColor("#78350F"))
        c.rect(rx_p, ry_p, 300, 24, fill=1, stroke=0)
        c.setFillColor(colors.white)
        # Shrink to fit the 300pt banner instead of slicing the style name mid-word
        ist_title = f"NGÔN NGỮ NỘI THẤT: {ist_meta.get('style_name_vi', '').upper()}"
        ist_fs = 8.4
        while ist_fs > 5.6 and c.stringWidth(ist_title, f_bld, ist_fs) > 284:
            ist_fs -= 0.2
        c.setFont(f_bld, ist_fs)
        c.drawString(rx_p + 8, ry_p + 8, ist_title)

        pal_ist = ist_meta.get("palette") or {}
        swatches = [
            ("Gỗ chủ đạo", pal_ist.get("wood_primary_hex", "#C89664")),
            ("Vách & Tường", pal_ist.get("wall_panel_hex", "#EFE7DA")),
            ("Đá tự nhiên", pal_ist.get("stone_accent_hex", "#E5DDD0")),
            ("Nệm Sofa/Giường", pal_ist.get("upholstery_hex", "#DDD4C6")),
            ("Điểm nhấn vải", pal_ist.get("accent_fabric_hex", "#647A5C")),
        ]
        for idx_sw, (sw_lbl, sw_hex) in enumerate(swatches):
            sx_w = rx_p + idx_sw * 60
            c.setFillColor(colors.HexColor(sw_hex))
            c.setStrokeColor(colors.HexColor("#475569"))
            c.roundRect(sx_w, ry_p - 36, 52, 24, 3, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 6.2)
            c.drawCentredString(sx_w + 26, ry_p - 46, sw_lbl)

        cut = qto_data.get("cabinet_cutlist") or {}
        ty_c = ry_p - 76
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(rx_p, ty_c, 300, 20, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 8.0)
        c.drawString(rx_p + 8, ty_c + 6, "BÓC TÁCH VÁN GỖ CNC (1220×2440) & HẠNG MỤC STUDIO")
        nt_rows = [
            ("Số không gian thiết kế Interior Studio", f"{ist_meta.get('rooms_styled_count', 0)} phòng chính"),
            ("Số hạng mục trần hắt LED, vách ốp, rèm, thảm", f"{ist_meta.get('millwork_and_decor_count', 0)} hạng mục"),
            ("Bán kính bo tròn góc an toàn (Bevel R)", f"R = {ist_meta.get('corner_bevel_mm', 25)} mm"),
            ("Nhiệt độ màu khe LED gián tiếp chống chói", f"{pal_ist.get('cove_kelvin', 2700)}K (CRI từ 92)"),
            ("Tổng số tấm chi tiết gỗ tủ đo đóng CNC", f"{cut.get('panels_count', 0)} chi tiết"),
            ("Ván cốt chống ẩm 18mm (khổ 1220×2440mm)", f"{cut.get('sheets_18mm_to_purchase', 0)} tấm"),
            ("Ván hậu chống ẩm 9mm (khổ 1220×2440mm)", f"{cut.get('sheets_9mm_back_to_purchase', 0)} tấm"),
            ("Chỉ dán cạnh PVC đồng màu & Bản lề giảm chấn", f"{cut.get('edge_banding_pvc_m', 0)} md / {cut.get('soft_close_hinges_pc', 0)} cái"),
            ("Số góc máy ảnh Phối cảnh Nội thất Studio", f"{len(spec.get('interior_cameras') or [])} góc (CAM 05..08)"),
        ]
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        for ir_n, (nl, nv) in enumerate(nt_rows):
            ryn = ty_c - (ir_n + 1) * 20
            c.setFillColor(colors.HexColor("#FFFBEB" if ir_n % 2 == 0 else "#FFFFFF"))
            c.rect(rx_p, ryn, 300, 20, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 7.2)
            c.drawString(rx_p + 6, ryn + 6, nl)
            c.setFont(f_bld, 7.2)
            c.drawRightString(rx_p + 294, ryn + 6, nv)

        # List key bespoke interior millwork & designer furniture items
        ly0 = ty_c - (len(nt_rows) + 1) * 20 - 18
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.8)
        c.drawString(rx_p, ly0, "DANH MỤC HỆ TRẦN - VÁCH - RÈM KIẾN TRÚC NỘI THẤT:")
        c.setFont(f_reg, 6.8)
        for idx_ie, ie_item in enumerate((spec.get("interior_elements") or [])[:12]):
            yl_i = ly0 - 14 - idx_ie * 13
            if yl_i < 48:
                break
            c.drawString(rx_p + 4, yl_i, f"• [{ie_item['storey_id']}] {ie_item['name'][:46]} ({ie_item['qty']} {ie_item['unit']})")
        c.showPage()

    c.save()

    from .mep_drawings import generate_mep_shop_drawing_pdf
    mep_res = generate_mep_shop_drawing_pdf(spec, qto_data, est_data, out_dir, f_reg=f_reg, f_bld=f_bld)

    # Render crisp PNG previews of key sheets using Pillow or pdftoppm/gs if available!
    png_paths = _render_pdf_pages_to_png(pdf_path, sheets_png_dir)
    return {
        "pdf_path": pdf_path,
        "sheet_pngs": png_paths,
        "sheet_scale_log": sheet_scale_log,
        "mep_pdf_path": mep_res["pdf_path"],
        "mep_sheet_count": mep_res["sheet_count"],
        "mep_sheet_codes": mep_res["sheet_codes"],
    }


def _render_pdf_pages_to_png(pdf_path: str, out_dir: str) -> list:
    import shutil
    import subprocess
    from ..process_env import NOWIN

    # Drop previous sheet images first: pdftoppm zero-pads names once a set reaches 10 pages, so stale
    # "KT_Sheet-1.png".."-8.png" from an older 8-page build survived next to "KT_Sheet-01.png".. and were
    # returned (and margin-checked) as if they were current sheets.
    for old in os.listdir(out_dir):
        if old.startswith("KT_Sheet") and old.endswith(".png"):
            os.remove(os.path.join(out_dir, old))

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = os.path.join(out_dir, "KT_Sheet")
        subprocess.run([pdftoppm, "-png", "-r", "160", pdf_path, prefix], check=True, capture_output=True, **NOWIN)
        return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.endswith(".png"))

    gs = shutil.which("gs")
    if gs:
        pattern = os.path.join(out_dir, "KT_Sheet_%02d.png")
        subprocess.run([gs, "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r160", f"-sOutputFile={pattern}", pdf_path], check=True, capture_output=True, **NOWIN)
        return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.endswith(".png"))
    return []

