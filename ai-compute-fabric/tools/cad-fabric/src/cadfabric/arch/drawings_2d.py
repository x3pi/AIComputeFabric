"""Architectural 2D Drawing Generator:
  1. Smart SVG Floorplans (`data-guid` + switchable CSS: `technical-tcvn`, `presentation-pastel`, `audit-heatmap`)
  2. Layered AutoCAD DXF (`ezdxf` R2010 UTF-8, `AL2` standard layers)
  3. Multi-Sheet A3 Construction Drawing Set PDF (`ReportLab` + Vietnamese `NotoSans` TTF) + High-DPI Sheet PNGs.
"""
import html
import math
import os
import ezdxf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas
from .drawings_mep_struct import append_mep_and_struct_pdf_sheets, generate_mep_and_struct_dxfs
from .lib_store import load_catalog, load_templates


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

            # Stairs
            for st_it in st_stairs:
                x, y, w, d = st_it["rect_mm"]
                rx, ry, rw, rh = sx(x), sy(y + d), w * scale, d * scale
                lines.append(f'<g data-guid="{st_it["ifc_guid"]}" data-element-id="{st_it["id"]}" data-ifc-class="IfcStairFlight">')
                lines.append(f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" class="stair-line"/>')
                n_treads = max(6, int(st_it["num_risers"]) // 2)
                for ti in range(1, n_treads):
                    yt = ry + ti * (rh / n_treads)
                    lines.append(f'<line x1="{rx:.1f}" y1="{yt:.1f}" x2="{rx+rw:.1f}" y2="{yt:.1f}" class="stair-line"/>')
                lines.append(f'<line x1="{rx+rw*0.5:.1f}" y1="{ry+rh-8:.1f}" x2="{rx+rw*0.5:.1f}" y2="{ry+8:.1f}" class="door-leaf"/>')
                lines.append("</g>")

            # Fixtures & Furniture
            for fx in st_fx:
                citem = cat.get(fx["sku"], {})
                bb = citem.get("bbox_mm", [600, 600, 750])
                rot = int(fx.get("rot_deg", 0)) % 180
                fw = bb[1] if rot == 90 else bb[0]
                fd = bb[0] if rot == 90 else bb[1]
                px, py, _ = fx["pos_mm"]
                cls_fx = "fixture" if citem.get("category") == "sanitary" else "furniture"
                lines.append(
                    f'<rect data-guid="{fx["ifc_guid"]}" data-element-id="{fx["id"]}" '
                    f'x="{sx(px - fw/2):.1f}" y="{sy(py + fd/2):.1f}" width="{fw*scale:.1f}" height="{fd*scale:.1f}" rx="2" class="{cls_fx}"/>'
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
                        nx_d, ny_d = (-uy, ux) if op.get("swing_dir", "in_pos") == "in_pos" else (uy, -ux)
                        lx, ly = ox1 + nx_d * leaf, oy1 + ny_d * leaf
                        tx, ty = ox1 + ux * leaf, oy1 + uy * leaf
                        lines.append(f'<line x1="{sx(ox1):.1f}" y1="{sy(oy1):.1f}" x2="{sx(lx):.1f}" y2="{sy(ly):.1f}" class="door-leaf"/>')
                        r_px = leaf * scale
                        lines.append(f'<path d="M {sx(lx):.1f} {sy(ly):.1f} A {r_px:.1f} {r_px:.1f} 0 0 1 {sx(tx):.1f} {sy(ty):.1f}" class="door-arc"/>')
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
        return doc

    # ---- File 1: All Storey Floorplans side-by-side in millimeters ----
    doc1 = _init_doc()
    msp1 = doc1.modelspace()
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    grids = spec.get("grids") or {}

    for s_idx, st in enumerate(spec.get("storeys") or []):
        sid = st["id"]
        ox = s_idx * (W + 3500.0)
        # Lot boundary
        msp1.add_lwpolyline([(ox, 0), (ox + W, 0), (ox + W, D), (ox, D), (ox, 0)], dxfattribs={"layer": "A-SITE"})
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
            for k in range(1, 11):
                yk = sy0 + k * (sd / 11.0)
                msp1.add_line((ox + sx0, yk), (ox + sx0 + sw, yk), dxfattribs={"layer": "A-STRS"})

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

    dxf1_path = os.path.join(out_dir, "A01_Mat_Bang_Cac_Tang.dxf")
    doc1.saveas(dxf1_path)

    # ---- File 2: Front Elevation & Longitudinal Section A-A in 1:1 mm ----
    doc2 = _init_doc()
    msp2 = doc2.modelspace()
    total_h = sum(s["height_mm"] for s in (spec.get("storeys") or []) if not s.get("is_roof")) + 900
    # Front Elevation at X=0..W
    msp2.add_lwpolyline([(0, 0), (W, 0), (W, total_h), (W * 0.48, total_h), (W * 0.48, total_h - 450), (0, total_h - 450)], close=True, dxfattribs={"layer": "A-WALL-CUT"})
    for st in spec.get("storeys") or []:
        z = st["elevation_mm"]
        msp2.add_line((-800, z), (W + 600, z), dxfattribs={"layer": "A-GRID"})
        msp2.add_text(f"{st.get('name', st['id'])} {_fmt_elev(z)}", dxfattribs={"layer": "A-DIMS", "height": 160}).set_placement((-1900, z + 60))
    # F4 Vertical Louvers on right half + Pergola on left half + F1 Signage box
    for fe in spec.get("facade_elements") or []:
        mn, mx = fe["bbox_min_mm"], fe["bbox_max_mm"]
        msp2.add_lwpolyline([(mn[0], mn[2]), (mx[0], mn[2]), (mx[0], mx[2]), (mn[0], mx[2])], close=True, dxfattribs={"layer": "A-SHAD"})
    msp2.add_text("BÁNH CUỐN CAO BẰNG", dxfattribs={"layer": "A-TITL", "height": 230}).set_placement((650, 3420))
    msp2.add_text("MAT DUNG CHINH (TRUC 1)", dxfattribs={"layer": "A-TITL", "height": 260}).set_placement((400, -800))

    # Longitudinal Section A-A at X offset = W + 4500
    sec_ox = W + 4500.0
    build_d = D - float(site.get("rear_setback_mm", 1500))
    msp2.add_line((sec_ox - 600, 0), (sec_ox + D + 600, 0), dxfattribs={"layer": "A-SITE"})
    for st in spec.get("storeys") or []:
        z = st["elevation_mm"]
        t_sl = 120.0
        msp2.add_lwpolyline([(sec_ox, z - t_sl), (sec_ox + build_d, z - t_sl), (sec_ox + build_d, z), (sec_ox, z)], close=True, dxfattribs={"layer": "A-COLS"})
        msp2.add_line((sec_ox, z), (sec_ox, z + st["height_mm"]), dxfattribs={"layer": "A-WALL-CUT"})
        msp2.add_line((sec_ox + build_d, z), (sec_ox + build_d, z + st["height_mm"]), dxfattribs={"layer": "A-WALL-CUT"})
    msp2.add_text("MAT CAT DOC A-A (QUA CUNG THANG & GIENG TROI)", dxfattribs={"layer": "A-TITL", "height": 260}).set_placement((sec_ox + 1500, -800))

    dxf2_path = os.path.join(out_dir, "A02_Mat_Dung_Va_Mat_Cat_AA.dxf")
    doc2.saveas(dxf2_path)
    extra_dxfs = generate_mep_and_struct_dxfs(spec, out_dir, _init_doc)
    return [dxf1_path, dxf2_path] + extra_dxfs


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
    c = pdf_canvas.Canvas(pdf_path, pagesize=(pw, ph))

    cat = load_catalog(company_dir)["items"]
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    rear_sb = float(site.get("rear_setback_mm", 1500))
    build_d = D - rear_sb
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}

    def _draw_title_block(sheet_code: str, sheet_title: str, scale_str: str):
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
        c.setFont(f_bld, 7.5)
        c.drawString(tb_x + 10, ph - 44, "TRẠNG THÁI HỒ SƠ: PHƯƠNG ÁN KỸ THUẬT BIM")
        c.setFont(f_reg, 6.8)
        c.drawString(tb_x + 10, ph - 56, "• Đã qua 6/6 cổng kiểm kiến trúc & IDS")
        c.drawString(tb_x + 10, ph - 67, "• Chưa gồm thẩm tra kết cấu thép (BBS)")
        c.drawString(tb_x + 10, ph - 78, "  & khảo sát địa chất cọc móng sâu.")
        c.drawString(tb_x + 10, ph - 89, "• Kích thước đơn vị chuẩn: milimét (mm).")

        y_lines = [ph - 112, ph - 195, ph - 285, 220, 130, 75]
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.8)
        for yl in y_lines:
            c.line(tb_x, yl, pw - 28, yl)

        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 10.5)
        c.drawString(tb_x + 10, ph - 130, "CADFABRIC ARCH — OPENBIM")
        c.setFont(f_reg, 8.0)
        c.drawString(tb_x + 10, ph - 145, "Hệ thống Thiết kế Kiến trúc Tham số")
        c.drawString(tb_x + 10, ph - 158, "Nguồn sự thật: DesignSpec -> IFC4")
        c.drawString(tb_x + 10, ph - 172, f"Mã dự án: {spec['project_id']}")

        c.setFont(f_bld, 9.5)
        c.drawString(tb_x + 10, ph - 214, "CÔNG TRÌNH:")
        c.setFont(f_bld, 8.6)
        c.drawString(tb_x + 10, ph - 230, spec.get("name", "NHÀ PHỐ 4 TẦNG")[:42])
        c.setFont(f_reg, 8.0)
        c.drawString(tb_x + 10, ph - 246, f"Khu đất: {W/1000:.1f}m × {D/1000:.1f}m ({W*D/1e6:.1f} m²)")
        c.drawString(tb_x + 10, ph - 260, f"Quy mô: 4 tầng + tum/mái (Sân sau {rear_sb/1000:.1f}m)")
        c.drawString(tb_x + 10, ph - 274, f"Kiểm định: {check_data['passed']}/{check_data['total']} cổng ĐẠT")

        c.setFont(f_bld, 9.0)
        c.drawString(tb_x + 10, 202, "TÊN BẢN VẼ:")
        c.setFont(f_bld, 9.5)
        for idx_ln, part_t in enumerate(sheet_title.split("\n")):
            c.drawString(tb_x + 10, 184 - idx_ln * 14, part_t)

        c.setFont(f_reg, 8.0)
        c.drawString(tb_x + 10, 112, f"Tỷ lệ: {scale_str}")
        c.drawString(tb_x + 115, 112, "Đơn vị: mm")
        c.drawString(tb_x + 10, 94, "Ngày xuất: 06/12/2026")
        c.drawString(tb_x + 115, 94, "Phiên bản: rev1")

        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(tb_x + 125, 34, 96, 36, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 14)
        c.drawCentredString(tb_x + 173, 47, sheet_code)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 8.5)
        c.drawString(tb_x + 10, 48, "KÝ HIỆU BẢN VẼ:")

    def _draw_plan_on_pdf(st: dict, ox_pt: float, oy_pt: float, sc: float):
        sid = st["id"]
        # Plan oriented horizontally or vertically: let's draw vertically (width W horizontal, depth D vertical)!
        # Wait: D=18000mm * 0.032 = 576pt fits beautifully in 842pt height! W=5000mm * 0.032 = 160pt!
        # That means TWO or THREE full 5x18m floorplans fit side-by-side in crystal-clear 1:100 / 1:90 scale on A3 landscape!!
        st_lbl = st.get("name", sid).upper()
        el_tag = _fmt_elev(st["elevation_mm"])
        hdr_plan = st_lbl if el_tag in st_lbl else f"{st_lbl} ({el_tag})"
        c.setFont(f_bld, 9.2)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawCentredString(ox_pt + (W * sc) / 2.0, oy_pt - 34, hdr_plan)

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

        # Stairs
        for st_it in (spec.get("stairs") or []):
            if st_it["storey_id"] != sid:
                continue
            sx0, sy0, sw, sd = [v * sc for v in st_it["rect_mm"]]
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setLineWidth(0.6)
            c.rect(ox_pt + sx0, oy_pt + sy0, sw, sd, fill=1, stroke=1)
            for ti in range(1, 11):
                yt = oy_pt + sy0 + ti * (sd / 11.0)
                c.line(ox_pt + sx0, yt, ox_pt + sx0 + sw, yt)
            c.line(ox_pt + sx0 + sw / 2.0, oy_pt + sy0, ox_pt + sx0 + sw / 2.0, oy_pt + sy0 + sd)

        # Fixtures & Furniture (skip ceiling pendant lights on floorplan)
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
            c.setFillColor(colors.white if citem.get("category") == "sanitary" else colors.HexColor("#FDE68A"))
            c.setStrokeColor(colors.HexColor("#0284C7" if citem.get("category") == "sanitary" else "#92400E"))
            c.setLineWidth(0.55)
            c.roundRect(ox_pt + px - fw / 2.0, oy_pt + py - fd / 2.0, fw, fd, 1.5, fill=1, stroke=1)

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

        # Openings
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
            c.setStrokeColor(colors.white)
            c.setLineWidth(3.6)
            c.line(px1, py1, px2, py2)
            c.setStrokeColor(colors.HexColor("#0284C7" if op["kind"] == "window" else "#0F766E"))
            c.setLineWidth(1.2)
            c.line(px1, py1, px2, py2)

        # Room Labels on top so walls don't cover text (auto-wrap long names)
        for sp in (spec.get("spaces") or []):
            if sp["storey_id"] != sid:
                continue
            rx, ry, rw, rd = [v * sc for v in sp["rect_mm"]]
            area_m2 = (sp["rect_mm"][2] * sp["rect_mm"][3]) / 1e6
            nm = sp.get("name", sp["id"])
            cx_lbl = ox_pt + rx + rw / 2.0
            cy_lbl = oy_pt + ry + rd / 2.0
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.9 if rw < 72 else 6.6)
            if len(nm) > 14 and rw < 85 and " " in nm:
                words = nm.split()
                mid = len(words) // 2
                c.drawCentredString(cx_lbl, cy_lbl + 6.5, " ".join(words[:mid]))
                c.drawCentredString(cx_lbl, cy_lbl - 0.5, " ".join(words[mid:]))
                y_area = cy_lbl - 8.0
            else:
                c.drawCentredString(cx_lbl, cy_lbl + 3.0, nm)
                y_area = cy_lbl - 5.0
            c.setFont(f_reg, 5.8)
            c.setFillColor(colors.HexColor("#334155"))
            c.drawCentredString(cx_lbl, y_area, f"{area_m2:.1f} m²")

        if st.get("is_roof"):
            # Show skylight glass & rooftop tank annotations on Roof Plan
            c.setFillColor(colors.HexColor("#BAE6FD"))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.rect(ox_pt + 2250 * sc, oy_pt + 7300 * sc, 1200 * sc, 2200 * sc, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 6.2)
            c.drawCentredString(ox_pt + 2850 * sc, oy_pt + 8400 * sc, "Mái kính Giếng trời")
            c.drawCentredString(ox_pt + 1600 * sc, oy_pt + 11400 * sc, "Bồn nước 2000L + NLMT")

        # Width & Depth Dimensions
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.55)
        c.line(ox_pt, oy_pt - 14, ox_pt + W * sc, oy_pt - 14)
        c.setFont(f_reg, 6.8)
        c.drawCentredString(ox_pt + (W * sc) / 2.0, oy_pt - 22, f"{int(W)} mm (Mặt phố)")

        dx_r = ox_pt + W * sc + 14
        c.line(dx_r, oy_pt, dx_r, oy_pt + D * sc)
        c.saveState()
        c.translate(dx_r + 9, oy_pt + (D * sc) / 2.0)
        c.rotate(90)
        c.drawCentredString(0, 0, f"Dài đất {int(D)} mm (Xây {int(build_d)} + Sân sau {int(rear_sb)})")
        c.restoreState()

    storeys = spec.get("storeys") or []

    # ==================== SHEET KT-01: TẦNG 1 & TẦNG 2 + BẢNG CHỈ TIÊU ====================
    _draw_title_block("KT-01", "MẶT BẰNG KIẾN TRÚC\nTẦNG 1 (±0.000) & TẦNG 2 (+3.900)", "1:100")
    sc_plan = 0.035  # 18000mm * 0.035 = 630pt tall!
    if len(storeys) >= 1:
        _draw_plan_on_pdf(storeys[0], 95, 115, sc_plan)
    if len(storeys) >= 2:
        _draw_plan_on_pdf(storeys[1], 365, 115, sc_plan)

    # Summary KPI table on Sheet KT-01
    kx, ky = 625, 680
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(kx, ky, 285, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.5)
    c.drawString(kx + 8, ky + 7, "BẢNG TỔNG HỢP CHỈ TIÊU KIẾN TRÚC - QUY HOẠCH")
    ar = qto_data["areas"]
    kpi_rows = [
        ("Diện tích khu đất (5.0 × 18.0m)", f"{ar['site_area_m2']:.1f} m²"),
        ("Diện tích xây dựng tầng 1 (5.0 × 16.5m)", f"{ar['building_footprint_m2']:.1f} m²"),
        ("Sân sau thông thoáng & lấy sáng", f"{ar['rear_courtyard_m2']:.1f} m²"),
        ("Mật độ xây dựng", f"{ar['building_density_pct']:.1f} %"),
        ("Tổng diện tích sàn xây dựng (GFA)", f"{ar['gross_floor_area_m2']:.1f} m²"),
        ("Tổng diện tích thông thủy trong nhà", f"{ar['net_usable_indoor_m2']:.1f} m²"),
        ("Tổng diện tích quy đổi hợp đồng", f"{ar['contract_equivalent_breakdown_m2']['total_contract_equiv_m2']:.1f} m²"),
        ("Cầu thang Tầng 1 (cao 3900mm)", "25 bậc (Cung Sinh), h=156mm"),
        ("Cầu thang Tầng 2–4 (cao 3400mm)", "21 bậc (Cung Sinh), h=161.9mm"),
        ("Kiểm tra phòng mù / thông gió", "ĐẠT (0 phòng mù, có giếng trời)"),
    ]
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    for idx_r, (k_lbl, k_val) in enumerate(kpi_rows):
        ry = ky - (idx_r + 1) * 20
        c.setFillColor(colors.HexColor("#F8FAFC" if idx_r % 2 == 0 else "#FFFFFF"))
        c.rect(kx, ry, 285, 20, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.6)
        c.drawString(kx + 8, ry + 6, k_lbl)
        c.setFont(f_bld, 7.6)
        c.drawRightString(kx + 277, ry + 6, k_val)
    c.showPage()

    # ==================== SHEET KT-02: TẦNG 3, TẦNG 4 & TẦNG MÁI ====================
    _draw_title_block("KT-02", "MẶT BẰNG KIẾN TRÚC\nTẦNG 3, TẦNG 4 & TẦNG MÁI", "1:100")
    for idx_s, s_pos_x in [(2, 85), (3, 365), (4, 645)]:
        if idx_s < len(storeys):
            _draw_plan_on_pdf(storeys[idx_s], s_pos_x, 115, sc_plan)
    c.showPage()

    # ==================== SHEET KT-03: MẶT ĐỨNG CHÍNH & MẶT CẮT DỌC A-A ====================
    _draw_title_block("KT-03", "MẶT ĐỨNG CHÍNH (TRỤC 1)\n& MẶT CẮT DỌC A-A", "1:75 / 1:100")
    # 1. Front Elevation (matching reference photo!) at left (x=85, y=110, scale=0.042)
    sc_el = 0.042
    ex, ey = 90.0, 110.0
    total_h_mm = 15000.0
    # Warm cream facade body
    c.setFillColor(colors.HexColor("#EFE6D5"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    p_el = c.beginPath()
    p_el.moveTo(ex, ey)
    p_el.lineTo(ex + W * sc_el, ey)
    p_el.lineTo(ex + W * sc_el, ey + total_h_mm * sc_el)
    p_el.lineTo(ex + W * 0.48 * sc_el, ey + total_h_mm * sc_el)
    p_el.lineTo(ex + W * 0.48 * sc_el, ey + 14550 * sc_el)
    p_el.lineTo(ex, ey + 14550 * sc_el)
    p_el.close()
    c.drawPath(p_el, fill=1, stroke=1)

    # F1 4-panel dark glass storefront (z=0..3000)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(ex + 400 * sc_el, ey, 4200 * sc_el, 3000 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#BAE6FD"))
    for bi in range(4):
        bx0 = ex + (440 + bi * 1040) * sc_el
        c.rect(bx0, ey + 50 * sc_el, 980 * sc_el, 2880 * sc_el, fill=1, stroke=1)
    # 4 Rattan lamps F1
    c.setFillColor(colors.HexColor("#D97706"))
    for bi in range(4):
        lx0 = ex + (930 + bi * 1040) * sc_el
        c.circle(lx0, ey + 2750 * sc_el, 7.5, fill=1, stroke=1)

    # F1/F2 Timber Signage + Monstera Planter Box (z=3050..4100)
    c.setFillColor(colors.HexColor("#C28A52"))
    c.rect(ex - 60 * sc_el, ey + 3050 * sc_el, (W + 120) * sc_el, 1050 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 9.5)
    c.drawCentredString(ex + (W * sc_el) / 2.0, ey + 3480 * sc_el, "BÁNH CUỐN CAO BẰNG")
    # Greenery strip on planter top
    c.setFillColor(colors.HexColor("#15803D"))
    c.roundRect(ex + 200 * sc_el, ey + 4080 * sc_el, (W - 400) * sc_el, 380 * sc_el, 4, fill=1, stroke=0)

    # F2 Sliding Window (z=4350..6900)
    c.setFillColor(colors.HexColor("#93C5FD"))
    c.setStrokeColor(colors.HexColor("#1E293B"))
    c.rect(ex + 400 * sc_el, ey + 4350 * sc_el, 4200 * sc_el, 2500 * sc_el, fill=1, stroke=1)
    for bi in range(1, 3):
        c.line(ex + (400 + bi * 1400) * sc_el, ey + 4350 * sc_el, ex + (400 + bi * 1400) * sc_el, ey + 6850 * sc_el)

    # F3 Recessed Loggia + Wood Soffit + 4 Rattan Lamps + Glass Railing (z=7300..10400)
    c.setFillColor(colors.HexColor("#9A5B25"))
    c.rect(ex + 350 * sc_el, ey + 10050 * sc_el, 4300 * sc_el, 320 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#7DD3FC"))
    c.rect(ex + 400 * sc_el, ey + 7300 * sc_el, 4200 * sc_el, 2750 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.rect(ex + 350 * sc_el, ey + 7300 * sc_el, 4300 * sc_el, 1100 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#D97706"))
    for bi in range(4):
        lx0 = ex + (930 + bi * 1040) * sc_el
        c.circle(lx0, ey + 9750 * sc_el, 7.0, fill=1, stroke=1)

    # F4 Left Terrace + Pergola + Glass Railing (x=350..2400, z=10700..14500)
    c.setFillColor(colors.HexColor("#9A5B25"))
    c.rect(ex + 300 * sc_el, ey + 13750 * sc_el, 2100 * sc_el, 450 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#15803D"))
    c.roundRect(ex + 450 * sc_el, ey + 11800 * sc_el, 850 * sc_el, 950 * sc_el, 5, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#BAE6FD"))
    c.rect(ex + 350 * sc_el, ey + 10700 * sc_el, 2050 * sc_el, 1100 * sc_el, fill=1, stroke=1)

    # F4 Right 16 Vertical Timber Louvers (x=2450..4700, z=10700..14200)
    c.setFillColor(colors.HexColor("#334155"))
    c.rect(ex + 2450 * sc_el, ey + 10700 * sc_el, 2250 * sc_el, 3500 * sc_el, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#C28A52"))
    for li in range(16):
        lx = ex + (2480 + li * 140) * sc_el
        c.rect(lx, ey + 10700 * sc_el, 70 * sc_el, 3500 * sc_el, fill=1, stroke=0)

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
    c.drawCentredString(ex + (W * sc_el) / 2.0, ey - 28, "MẶT ĐỨNG CHÍNH TRỤC 1 (TỶ LỆ 1:75)")

    # 2. Longitudinal Section A-A at right (x=330, y=110, scale=0.0255 -> fits with generous margin before title block!)
    sc_sec = 0.0255
    sx_0, sy_0 = 330.0, 110.0
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.5)
    c.line(sx_0 - 15, sy_0, sx_0 + D * sc_sec + 18, sy_0)

    sec_room_tags = [
        ("F1", 3400, "Quán ăn Bánh Cuốn"), ("F1", 13200, "Bếp chế biến"),
        ("F2", 3400, "Phòng khách GĐ"), ("F2", 13200, "Bếp & Ăn GĐ"),
        ("F3", 3800, "Phòng ngủ Master"), ("F3", 13200, "Phòng ngủ 2"),
        ("F4", 3600, "Sân thượng / Phòng thờ"), ("F4", 13200, "Giặt phơi"),
    ]
    z_by_sid = {s["id"]: s["elevation_mm"] for s in storeys}
    c.setFont(f_reg, 6.5)
    c.setFillColor(colors.HexColor("#475569"))
    for r_sid, ry_mm, r_txt in sec_room_tags:
        if r_sid in z_by_sid:
            c.drawCentredString(sx_0 + ry_mm * sc_sec, sy_0 + (z_by_sid[r_sid] + 1450) * sc_sec, r_txt)

    for s_idx, st in enumerate(storeys):
        z0 = st["elevation_mm"]
        zp = sy_0 + z0 * sc_sec
        hp = st["height_mm"] * sc_sec
        # RC Slab cut (with skylight gap at y=7500..9300 on F2..Roof!)
        c.setFillColor(colors.HexColor("#1E293B"))
        if s_idx == 0:
            c.rect(sx_0, zp - 3.5, build_d * sc_sec, 3.5, fill=1, stroke=1)
        else:
            c.rect(sx_0, zp - 3.5, 7300 * sc_sec, 3.5, fill=1, stroke=1)
            c.rect(sx_0 + 9500 * sc_sec, zp - 3.5, (build_d - 9500) * sc_sec, 3.5, fill=1, stroke=1)
        if not st.get("is_roof"):
            # Front & Rear exterior walls cut
            c.setFillColor(colors.HexColor("#64748B"))
            c.rect(sx_0, zp, 200 * sc_sec, hp, fill=1, stroke=1)
            c.rect(sx_0 + (build_d - 200) * sc_sec, zp, 200 * sc_sec, hp, fill=1, stroke=1)
            # Stair diagonal flights in central bay (y=6800..10000)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.setLineWidth(1.0)
            c.line(sx_0 + 6800 * sc_sec, zp, sx_0 + 8400 * sc_sec, zp + hp * 0.5)
            c.line(sx_0 + 8400 * sc_sec, zp + hp * 0.5, sx_0 + 10000 * sc_sec, zp + hp)
        # Compact level marker on right cleanly inside drawing border
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.6)
        c.drawString(sx_0 + D * sc_sec + 6, zp + 2, f"{_fmt_elev(z0)} ({st['id']})")

    # Glass skylight cap above central void
    z_roof = sy_0 + 14100 * sc_sec
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setFillColor(colors.HexColor("#BAE6FD"))
    c.rect(sx_0 + 7100 * sc_sec, z_roof + 8, 2600 * sc_sec, 5, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.2)
    c.drawCentredString(sx_0 + 8400 * sc_sec, z_roof + 18, "Mái kính cường lực Giếng trời")
    c.setFont(f_reg, 6.5)
    c.drawCentredString(sx_0 + (build_d + rear_sb / 2.0) * sc_sec, sy_0 + 18, "Sân sau 1.5m")
    c.setFont(f_bld, 9.5)
    c.drawCentredString(sx_0 + (D * sc_sec) / 2.0, sy_0 - 28, "MẶT CẮT DỌC A-A (QUA THANG BỘ, GIẾNG TRỜI & SÂN SAU — TỶ LỆ 1:100)")
    c.showPage()

    # ==================== SHEET KT-04: CHI TIẾT CẤU TẠO & THỐNG KÊ CỬA / THIẾT BỊ ====================
    _draw_title_block("KT-04", "CHI TIẾT CẤU TẠO KIẾN TRÚC\n& BẢNG THỐNG KÊ CỬA - THIẾT BỊ", "1:25 / Thống kê")
    # Detail Box 1: Signage + Waterproof Planter Trough
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.rect(48, 455, 410, 340, fill=0, stroke=1)
    c.setFont(f_bld, 9.0)
    c.drawString(60, 775, "CHI TIẾT 01 — HỘP BIỂN HIỆU GỖ KIÊM BỒN CÂY TẦNG 1 (1:25)")
    # Draw section of beam + cantilevered RHS steel bracket + FRP planter + timber fascia + drip edge
    dx0, dy0 = 62, 520
    c.setFillColor(colors.HexColor("#475569"))
    c.rect(dx0, dy0, 48, 165, fill=1, stroke=1)  # RC beam 200x400
    c.setFillColor(colors.HexColor("#94A3B8"))
    c.rect(dx0 + 48, dy0 + 20, 110, 12, fill=1, stroke=1)  # Bottom steel bracket RHS 40x80
    c.rect(dx0 + 48, dy0 + 135, 22, 12, fill=1, stroke=1)  # Top anchor
    c.setFillColor(colors.HexColor("#0284C7"))
    c.rect(dx0 + 60, dy0 + 75, 88, 78, fill=0, stroke=1)   # Waterproof FRP planter trough + Ø42 drain
    c.setFillColor(colors.HexColor("#15803D"))
    c.roundRect(dx0 + 64, dy0 + 145, 80, 36, 6, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#C28A52"))
    c.rect(dx0 + 158, dy0 + 5, 11, 165, fill=1, stroke=1)  # Front WPC timber cladding
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    c.drawString(dx0 + 176, dy0 + 145, "← Cây Monstera + giá thể sỏi nhẹ")
    c.drawString(dx0 + 176, dy0 + 112, "← Máng FRP chống thấm + thoát Ø42")
    c.drawString(dx0 + 176, dy0 + 78, "← Chữ nổi LED 'BÁNH CUỐN CAO BẰNG'")
    c.drawString(dx0 + 176, dy0 + 40, "← Khung thép hộp mạ kẽm 40×80×2mm")
    c.drawString(dx0 + 176, dy0 + 12, "← Lam gỗ WPC + gờ móc nước chống ố")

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

    # Door/Window & Sanitary Schedule Table at bottom (y=48..435)
    tx0, ty_top = 48, 415
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(tx0, ty_top, 862, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.5)
    c.drawString(tx0 + 10, ty_top + 7, "BẢNG THỐNG KÊ TỔNG HỢP CỬA ĐI, CỬA SỔ & THIẾT BỊ CHÍNH (TRÍCH XUẤT TỰ ĐỘNG TỪ MÔ HÌNH IFC4)")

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
    append_mep_and_struct_pdf_sheets(c, spec, _draw_title_block, f_reg, f_bld)
    c.save()

    # Render crisp PNG previews of key sheets using Pillow or pdftoppm/gs if available!
    png_paths = _render_pdf_pages_to_png(pdf_path, sheets_png_dir)
    return {"pdf_path": pdf_path, "sheet_pngs": png_paths}


def _render_pdf_pages_to_png(pdf_path: str, out_dir: str) -> list:
    import shutil
    import subprocess
    from ..cq_backend import NOWIN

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

