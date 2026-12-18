"""Architectural 2D Drawing Generator:
  1. Smart SVG Floorplans (`data-guid` + switchable CSS: `technical-tcvn`, `presentation-pastel`, `audit-heatmap`)
  2. Layered AutoCAD DXF (`ezdxf` R2010 UTF-8, `AL2` standard layers)
  3. Multi-Sheet A3 Construction Drawing Set PDF (`arch.dossier.arch_sheets` + MEP & Structural A3 packages).
"""
import datetime
import html
import json
import math
import os
import re
import threading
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
from .dossier import sheet_kit as _sk
from .drawings_mep_struct import generate_mep_and_struct_dxfs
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


_PDF_FONT_LOCK = threading.Lock()


def _register_pdf_fonts():
    with _PDF_FONT_LOCK:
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


_DOOR_PROFILES_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "arch_libraries",
    "catalog",
    "door_profiles.json",
)
_DOOR_PROFILES_DATA_CACHE: dict | None = None


def load_door_profiles_catalog() -> dict:
    """Load `arch_libraries/catalog/door_profiles.json` (`design_rules` + `systems`)."""
    global _DOOR_PROFILES_DATA_CACHE
    if _DOOR_PROFILES_DATA_CACHE is None:
        try:
            with open(_DOOR_PROFILES_JSON_PATH, "r", encoding="utf-8") as fh:
                _DOOR_PROFILES_DATA_CACHE = json.load(fh)
        except Exception:
            _DOOR_PROFILES_DATA_CACHE = {"design_rules": {}, "systems": {}}
    return _DOOR_PROFILES_DATA_CACHE


def load_opening_design_rules(spec: dict | None = None) -> dict:
    """Return opening design & grouping rules from `door_profiles.json['design_rules']` merged with `spec['opening_design_rules']`."""
    cat_db = load_door_profiles_catalog()
    rules = dict(cat_db.get("design_rules") or {})
    if isinstance(spec, dict) and isinstance(spec.get("opening_design_rules"), dict):
        for k, v in spec["opening_design_rules"].items():
            if v is not None:
                rules[k] = v
    return rules


def _opening_room_flags(spec: dict, op: dict, host_wall: dict | None) -> tuple[bool, bool, bool]:
    """Return `(is_wet_room, is_balcony, is_exterior)` for an opening from host wall & nearby spaces."""
    oid = str(op.get("id") or "").upper()
    sku = str(op.get("sku") or "").upper()
    sid = str(op.get("storey_id") or "")
    is_wet = ("WC" in oid or "BATH" in oid or "TOILET" in oid or "WPC" in sku or "WC" in sku)
    is_balc = ("BALC" in oid or "LOGGIA" in oid or "TERRACE" in oid)
    is_ext = bool(host_wall.get("is_exterior")) if isinstance(host_wall, dict) and host_wall.get("is_exterior") is not None else ("EXT" in oid or "FRONT" in oid or "MAIN" in oid)

    if isinstance(host_wall, dict) and host_wall.get("start_mm") and host_wall.get("end_mm"):
        (x1, y1), (x2, y2) = host_wall["start_mm"][:2], host_wall["end_mm"][:2]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        off = float(op.get("offset_mm") or 0.0) + 0.5 * float(op.get("width_mm") or 900.0)
        px = float(x1) + (float(x2) - float(x1)) * (off / L)
        py = float(y1) + (float(y2) - float(y1)) * (off / L)
        site = spec.get("site") or {}
        W = float(site.get("width_mm") or 0.0)
        D = float(site.get("depth_mm") or 0.0)
        if W > 0 and D > 0:
            if px <= 260.0 or px >= W - 260.0 or py <= 260.0 or py >= D - 260.0:
                is_ext = True
        for sp in spec.get("spaces") or []:
            if str(sp.get("storey_id") or "") != sid or not sp.get("rect_mm"):
                continue
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
            if (rx - 260.0) <= px <= (rx + rw + 260.0) and (ry - 260.0) <= py <= (ry + rd + 260.0):
                sk_kind = str(sp.get("kind") or "").lower()
                sk_name = str(sp.get("name") or "").lower()
                if any(t in sk_kind or t in sk_name for t in ("wc", "bath", "toilet", "vệ sinh")):
                    is_wet = True
                if any(t in sk_kind or t in sk_name for t in ("balcony", "terrace", "loggia", "ban công", "sân thượng")):
                    is_balc = True
    return is_wet, is_balc, is_ext


def opening_schedule_rows(spec: dict, catalog_items: dict | None = None) -> list:
    """JSON-rule-driven door/window schedule (`Đ1..Đn`, `S1..Sn`) with configurable tolerance & multi-wall thickness tracking."""
    from collections import Counter as _Counter

    cat_map = catalog_items if isinstance(catalog_items, dict) else ((load_catalog() or {}).get("items") or {})
    rules = load_opening_design_rules(spec)
    tol_mm = max(0, int(rules.get("grouping_dim_tol_mm") or 0))
    split_by_wall = bool(rules.get("split_mark_by_wall_thickness", False))
    def_ext_thk = int(rules.get("default_ext_wall_thickness_mm") or 200)
    def_int_thk = int(rules.get("default_int_wall_thickness_mm") or 100)
    def_win_sill = int(rules.get("window_default_sill_mm") or 900)

    st_name = {s["id"]: s.get("short_name") or s["id"] for s in spec.get("storeys") or []}
    walls_by_id = {w.get("id"): w for w in (spec.get("walls") or []) if isinstance(w, dict)}

    buckets: list[dict] = []
    for o in spec.get("openings") or []:
        kind = "door" if o.get("kind") == "door" else "window"
        sku = str(o.get("sku") or "")
        w_mm = int(round(float(o.get("width_mm") or 900)))
        h_mm = int(round(float(o.get("height_mm") or (1400 if kind == "window" else 2200))))
        raw_sill = o.get("sill_height_mm") if o.get("sill_height_mm") is not None else o.get("sill_mm")
        if kind == "window":
            sill_val = int(round(float(raw_sill))) if (raw_sill is not None and float(raw_sill) > 0) else (0 if o.get("floor_to_ceiling") else def_win_sill)
        else:
            sill_val = 0

        hw = walls_by_id.get(o.get("host_wall_id"))
        is_wet, is_balc, is_ext = _opening_room_flags(spec, o, hw)
        if isinstance(hw, dict) and hw.get("thickness_mm"):
            w_thk = int(round(float(hw["thickness_mm"])))
        else:
            w_thk = def_ext_thk if is_ext else def_int_thk
        open_style = str(o.get("open_style") or "").lower()

        matched_g = None
        for g in buckets:
            if g["kind"] != kind or g["sku"] != sku or g["open_style"] != open_style:
                continue
            if g["is_wet_room"] != is_wet:
                continue
            if split_by_wall and g["rep_wall_thk"] != w_thk:
                continue
            if abs(g["width_mm"] - w_mm) <= tol_mm and abs(g["height_mm"] - h_mm) <= tol_mm and abs(g["sill_val"] - sill_val) <= tol_mm:
                matched_g = g
                break

        if matched_g is None:
            matched_g = {
                "kind": kind,
                "sku": sku,
                "open_style": open_style,
                "width_mm": w_mm,
                "height_mm": h_mm,
                "sill_val": sill_val,
                "rep_wall_thk": w_thk,
                "is_wet_room": is_wet,
                "is_balcony": is_balc,
                "is_exterior": is_ext,
                "wall_thks": [],
                "ids": [],
                "storeys": [],
            }
            buckets.append(matched_g)

        matched_g["ids"].append(o["id"])
        matched_g["wall_thks"].append(w_thk)
        matched_g["is_balcony"] = matched_g["is_balcony"] or is_balc
        matched_g["is_exterior"] = matched_g["is_exterior"] or is_ext
        if o.get("storey_id") not in matched_g["storeys"]:
            matched_g["storeys"].append(o.get("storey_id"))

    buckets.sort(
        key=lambda g: (
            g["kind"] != "door",
            -g["width_mm"] * g["height_mm"],
            g["sku"],
            g["is_wet_room"],
        )
    )
    rows: list[dict] = []
    n = {"door": 0, "window": 0}
    for g in buckets:
        kind = g["kind"]
        sku = g["sku"]
        w, h, sill = g["width_mm"], g["height_mm"], g["sill_val"]
        n[kind] += 1
        it = cat_map.get(sku) or {}
        cnt = len(g["ids"])
        area_u = round((w * h) / 1_000_000.0, 2)
        thk_counts = _Counter(g["wall_thks"])
        primary_thk = thk_counts.most_common(1)[0][0] if thk_counts else def_int_thk
        uniq_thks = sorted(set(g["wall_thks"])) or [primary_thk]
        rows.append({
            "mark": ("Đ" if kind == "door" else "S") + str(n[kind]),
            "kind": kind,
            "sku": sku,
            "open_style": g["open_style"],
            "name": it.get("name") or sku,
            "width_mm": w,
            "height_mm": h,
            "sill_mm": sill if kind == "window" else None,
            "storeys": [st_name.get(s, s) for s in g["storeys"]],
            "storey_ids": list(g["storeys"]),
            "count": cnt,
            "ids": list(g["ids"]),
            "interior_glazing": bool(it.get("interior_glazing")),
            "wall_thickness_mm": primary_thk,
            "wall_thicknesses_mm": uniq_thks,
            "area_unit_m2": area_u,
            "area_total_m2": round(area_u * cnt, 2),
            "is_wet_room": bool(g["is_wet_room"]),
            "is_balcony": bool(g["is_balcony"]),
            "is_exterior": bool(g["is_exterior"]),
        })
    return rows


def opening_mark_map(spec: dict, catalog_items: dict | None = None) -> dict[str, str]:
    """Return `{opening_id: 'Đ1'..'Đn' / 'S1'..'Sn'}` from canonical `opening_schedule_rows`."""
    out: dict[str, str] = {}
    for row in opening_schedule_rows(spec, catalog_items):
        mk = str(row["mark"])
        for oid in row.get("ids") or []:
            out[str(oid)] = mk
    return out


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
    from .mep_drawings import generate_mep_cad_dxf

    mep_cad_dxf = generate_mep_cad_dxf(spec, out_dir, _init_doc)
    all_dxfs = [dxf1_path, dxf2_path] + list(extra_dxfs or []) + ([mep_cad_dxf] if mep_cad_dxf else [])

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
    """Generate the pure A3 Architectural Dossier + separate MEP & Structural A3 packages + PNG previews."""
    os.makedirs(out_dir, exist_ok=True)
    sheets_png_dir = os.path.join(out_dir, "sheets")
    os.makedirs(sheets_png_dir, exist_ok=True)

    f_reg, f_bld = _register_pdf_fonts()
    cat = load_catalog(company_dir)["items"]
    write_opening_schedule_csv(spec, cat, os.path.join(out_dir, "opening_schedule.csv"))

    import copy
    from concurrent.futures import ThreadPoolExecutor

    from .dossier.arch_sheets import generate_arch_dossier_pdf
    from .mep_drawings import generate_mep_shop_drawing_pdf
    from .struct_drawings import generate_struct_shop_drawing_pdf

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="d2d_dossier_") as pool:
        f_arch = pool.submit(
            generate_arch_dossier_pdf,
            copy.deepcopy(spec), copy.deepcopy(qto_data), copy.deepcopy(est_data), copy.deepcopy(check_data), out_dir,
            company_dir=company_dir, f_reg=f_reg, f_bld=f_bld,
        )
        f_mep = pool.submit(
            generate_mep_shop_drawing_pdf,
            copy.deepcopy(spec), copy.deepcopy(qto_data), copy.deepcopy(est_data), out_dir, f_reg=f_reg, f_bld=f_bld,
        )
        f_struct = pool.submit(
            generate_struct_shop_drawing_pdf,
            copy.deepcopy(spec), copy.deepcopy(qto_data), copy.deepcopy(est_data), out_dir, f_reg=f_reg, f_bld=f_bld,
        )
        arch_res = f_arch.result()
        mep_res = f_mep.result()
        struct_res = f_struct.result()

    sheet_scale_log = list(arch_res.get("sheet_scale_log") or [])
    for sc_code in struct_res.get("sheet_codes") or []:
        sheet_scale_log.append({"sheet": sc_code, "label": "1:50 / Kết cấu", "drawn_denoms": []})
    for alias_kc in ("KC-01", "KC-02", "KC-03", "KC-04", "KC-05"):
        if not any(it["sheet"] == alias_kc for it in sheet_scale_log):
            sheet_scale_log.append({"sheet": alias_kc, "label": "1:50 / Kết cấu", "drawn_denoms": []})
    for me_code in mep_res.get("sheet_codes") or []:
        sheet_scale_log.append({"sheet": me_code, "label": "1:50 / MEP", "drawn_denoms": []})
    for alias_me in ("ME-01", "ME-02", "ME-03", "ME-04"):
        if not any(it["sheet"] == alias_me for it in sheet_scale_log):
            sheet_scale_log.append({"sheet": alias_me, "label": "1:50 / MEP", "drawn_denoms": []})

    png_paths = _render_pdf_pages_to_png(arch_res["pdf_path"], sheets_png_dir)
    return {
        "pdf_path": arch_res["pdf_path"],
        "sheet_pngs": png_paths,
        "sheet_scale_log": sheet_scale_log,
        "ledger_audit": arch_res.get("ledger_audit"),
        "arch_sheet_count": arch_res.get("sheet_count"),
        "arch_sheet_codes": arch_res.get("sheet_codes"),
        "mep_pdf_path": mep_res["pdf_path"],
        "mep_sheet_count": mep_res["sheet_count"],
        "mep_sheet_codes": mep_res["sheet_codes"],
        "mep_ledger_audit": mep_res.get("ledger_audit"),
        "struct_pdf_path": struct_res["pdf_path"],
        "struct_sheet_count": struct_res["sheet_count"],
        "struct_sheet_codes": struct_res["sheet_codes"],
        "struct_ledger_audit": struct_res.get("ledger_audit"),
    }


def _render_pdf_pages_to_png(pdf_path: str, out_dir: str, max_pages: int = 8) -> list:
    import shutil
    import subprocess
    from ..process_env import NOWIN

    for old in os.listdir(out_dir):
        if old.startswith("KT_Sheet") and old.endswith(".png"):
            os.remove(os.path.join(out_dir, old))

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = os.path.join(out_dir, "KT_Sheet")
        subprocess.run(
            [pdftoppm, "-png", "-r", "130", "-f", "1", "-l", str(max_pages), pdf_path, prefix],
            check=True, capture_output=True, **NOWIN,
        )
        # Normalize zero-padded names (`KT_Sheet-01.png` -> `KT_Sheet-1.png`) so downstream checks stay uniform
        for fn in sorted(os.listdir(out_dir)):
            m = re.match(r"^KT_Sheet-0+(\d+)\.png$", fn)
            if m:
                os.replace(os.path.join(out_dir, fn), os.path.join(out_dir, f"KT_Sheet-{m.group(1)}.png"))
        return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.startswith("KT_Sheet-") and f.endswith(".png"))

    gs = shutil.which("gs")
    if gs:
        pattern = os.path.join(out_dir, "KT_Sheet-%d.png")
        subprocess.run([gs, "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r130", f"-dLastPage={max_pages}", f"-sOutputFile={pattern}", pdf_path], check=True, capture_output=True, **NOWIN)
        return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.startswith("KT_Sheet-") and f.endswith(".png"))
    return []
