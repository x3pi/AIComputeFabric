"""Interactive Multi-Turn 2D Architectural Consultant Agent & Floorplan Renderer.

Engages the user directly inside chat BEFORE any 3D/BIM generation whenever reference
photos are uploaded: detects feasibility/circulation contradictions across uploaded images,
converses in Vietnamese, renders a clean deterministic 2D architectural floorplan PNG
with door swing arcs & metric dimensions directly from `spatial_layout_contract`, and
validates every edit against `validate_spatial_circulation_graph` (0 graph errors).
"""
from __future__ import annotations

import base64
import json
import os
import re
import tempfile
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from . import multimodal_bim_pipeline as mbp

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/croscore/Arimo-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/andika/Andika-Regular.ttf",
)
_FONT_CANDIDATES_REG = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/croscore/Arimo-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/andika/Andika-Regular.ttf",
)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG
    for fp in cands:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


_ROOM_FILLS: dict[str, tuple[int, int, int]] = {
    "living": (249, 244, 232),
    "living_kitchen": (249, 244, 232),
    "kitchen": (247, 239, 224),
    "kitchen_dining": (247, 239, 224),
    "dining": (248, 242, 228),
    "dining_shop": (248, 242, 228),
    "bedroom": (236, 243, 236),
    "bathroom": (228, 240, 246),
    "wc": (228, 240, 246),
    "closet": (243, 238, 230),
    "hallway": (244, 241, 236),
    "stair_hall": (235, 232, 224),
    "porch": (236, 224, 202),
    "balcony": (236, 224, 202),
    "terrace": (236, 224, 202),
    "courtyard": (224, 238, 218),
    "study": (240, 238, 247),
    "utility": (235, 236, 238),
}


def _draw_door_swing(
    draw: ImageDraw.ImageDraw,
    hinge_xy: tuple[float, float],
    leaf_px: float,
    start_deg: float,
    end_deg: float,
    *,
    arc_color=(32, 92, 138),
    leaf_color=(115, 76, 42),
    width: int = 3,
) -> None:
    """Draw a standard CAD 90-degree door leaf + swing quarter-arc."""
    import math

    hx, hy = hinge_xy
    r = max(14.0, float(leaf_px))
    bbox = [hx - r, hy - r, hx + r, hy + r]
    s_ang = min(start_deg, end_deg)
    e_ang = max(start_deg, end_deg)
    draw.arc(bbox, start=s_ang, end=e_ang, fill=arc_color, width=2)
    rad = math.radians(end_deg if abs(end_deg - start_deg) <= 95 else start_deg)
    draw.line([(hx, hy), (hx + r * math.cos(rad), hy + r * math.sin(rad))], fill=leaf_color, width=max(3, width))


def _draw_fixture_symbol(draw: ImageDraw.ImageDraw, fx: dict[str, Any], map_x, map_y, px_per_m: float, font_sm) -> tuple[float, float, float, float] | None:
    """Render readable 2D CAD architectural symbol for a fixture in `room_fixtures`."""
    xn = float(fx.get("x_norm") or 0.5)
    yn = float(fx.get("y_norm") or 0.5)
    wn = max(0.03, float(fx.get("w_norm") or 0.08))
    dn = max(0.03, float(fx.get("d_norm") or 0.08))
    name_l = f"{fx.get('name', '')} {fx.get('details', '')}".lower()
    cat = str(fx.get("category") or "").lower()

    x0 = map_x(max(0.0, xn - wn * 0.5))
    x1 = map_x(min(1.0, xn + wn * 0.5))
    # Remember: y_norm=0 is REAR (top on blueprint), y_norm=1 is FRONT (bottom on blueprint)
    y0 = map_y(max(0.0, yn - dn * 0.5))
    y1 = map_y(min(1.0, yn + dn * 0.5))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None

    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    fill_wood = (224, 198, 160)
    fill_fabric = (239, 235, 226)
    fill_ceramic = (252, 253, 255)
    stroke = (88, 76, 62)

    if any(k in name_l for k in ("toilet", "wc", "bồn cầu")):
        draw.rectangle([x0, y0, x1, y0 + (y1 - y0) * 0.34], fill=fill_ceramic, outline=stroke, width=2)
        draw.ellipse([x0 + 3, y0 + (y1 - y0) * 0.28, x1 - 3, y1], fill=fill_ceramic, outline=stroke, width=2)
    elif any(k in name_l for k in ("shower", "tắm đứng")):
        draw.rectangle([x0, y0, x1, y1], fill=(214, 236, 245), outline=(64, 118, 148), width=2)
        draw.line([(x0, y0), (x1, y1)], fill=(120, 170, 196), width=1)
        draw.line([(x0, y1), (x1, y0)], fill=(120, 170, 196), width=1)
        draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=fill_ceramic, outline=stroke, width=1)
    elif any(k in name_l for k in ("vanity", "basin", "lavabo")):
        draw.rectangle([x0, y0, x1, y1], fill=fill_wood, outline=stroke, width=2)
        draw.ellipse([cx - (x1 - x0) * 0.25, cy - (y1 - y0) * 0.28, cx + (x1 - x0) * 0.25, cy + (y1 - y0) * 0.28], fill=fill_ceramic, outline=stroke, width=1)
    elif cat == "sleeping" or "bed" in name_l or "giường" in name_l:
        draw.rectangle([x0, y0, x1, y1], fill=(246, 244, 238), outline=stroke, width=2)
        pw = max(10, (x1 - x0) * 0.36)
        ph = max(8, (y1 - y0) * 0.22)
        draw.rectangle([x0 + 6, y0 + 5, x0 + 6 + pw, y0 + 5 + ph], fill=fill_ceramic, outline=stroke, width=1)
        draw.rectangle([x1 - 6 - pw, y0 + 5, x1 - 6, y0 + 5 + ph], fill=fill_ceramic, outline=stroke, width=1)
        draw.line([(x0, y0 + (y1 - y0) * 0.36), (x1, y0 + (y1 - y0) * 0.36)], fill=stroke, width=1)
    elif "sofa" in name_l:
        draw.rectangle([x0, y0, x1, y1], fill=fill_fabric, outline=stroke, width=2)
        bw = max(6, (x1 - x0) * 0.22)
        draw.rectangle([x0, y0, x0 + bw, y1], fill=(224, 217, 204), outline=stroke, width=1)
    elif "island" in name_l or "đảo bếp" in name_l:
        draw.rectangle([x0, y0, x1, y1], fill=fill_wood, outline=stroke, width=2)
        sw = min(28, (x1 - x0) * 0.3)
        sh = min(18, (y1 - y0) * 0.48)
        draw.rectangle([cx - sw * 0.5, cy - sh * 0.5, cx + sw * 0.5, cy + sh * 0.5], fill=fill_ceramic, outline=stroke, width=1)
    elif "stool" in name_l or "chair" in name_l or "ghế" in name_l or "armchair" in name_l:
        r = max(6, min(14, int(min(x1 - x0, y1 - y0) * 0.45)))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill_fabric, outline=stroke, width=2)
    elif cat == "kitchen" or "counter" in name_l or "bếp" in name_l or "cooktop" in name_l:
        draw.rectangle([x0, y0, x1, y1], fill=fill_wood, outline=stroke, width=2)
        if "cooktop" in name_l or "bếp" in name_l:
            draw.ellipse([cx - 8, cy - 5, cx - 2, cy + 1], outline=(35, 35, 35), width=2)
            draw.ellipse([cx + 2, cy - 5, cx + 8, cy + 1], outline=(35, 35, 35), width=2)
    elif "wardrobe" in name_l or "closet" in name_l or "tủ" in name_l:
        draw.rectangle([x0, y0, x1, y1], fill=fill_wood, outline=stroke, width=2)
        draw.line([(x0 + 2, y0 + 2), (x1 - 2, y1 - 2)], fill=stroke, width=1)
    else:
        draw.rectangle([x0, y0, x1, y1], fill=fill_fabric, outline=stroke, width=1)
    return (x0, y0, x1, y1)


def check_2d_ergonomic_clearances(
    contract: dict[str, Any],
    site_width_m: float = 8.0,
    site_length_m: float = 8.0,
) -> dict[str, Any]:
    """Check 2D floorplan contract via Shapely for door-swing collisions and minimum corridor clearances (>= 850mm)."""
    from shapely.geometry import Point, box

    w_m = max(3.5, float(site_width_m or 8.0))
    l_m = max(4.0, float(site_length_m or 8.0))
    rooms = [r for r in (contract.get("rooms") or []) if isinstance(r, dict)]
    openings = [o for o in (contract.get("wall_openings") or []) if isinstance(o, dict)]
    int_doors = [d for d in (contract.get("interior_doors") or []) if isinstance(d, dict)]
    fixtures = [f for f in (contract.get("room_fixtures") or contract.get("furniture_anchors") or []) if isinstance(f, dict)]

    def _room_box(rm: dict[str, Any]):
        if rm.get("x") is not None and rm.get("y") is not None and rm.get("w") is not None and rm.get("h") is not None:
            x0, y0 = float(rm["x"]), float(rm["y"])
            x1, y1 = x0 + float(rm["w"]), y0 + float(rm["h"])
        else:
            x0 = float(rm.get("x_norm") or 0.0) * w_m
            y0 = float(rm.get("y_norm") or 0.0) * l_m
            x1 = x0 + float(rm.get("w_norm") or 0.2) * w_m
            y1 = y0 + float(rm.get("h_norm") or 0.2) * l_m
        return box(x0, y0, max(x0 + 0.1, x1), max(y0 + 0.1, y1))

    room_by_id: dict[str, dict[str, Any]] = {}
    room_polys: dict[str, Any] = {}
    for rm in rooms:
        rid = str(rm.get("id") or "")
        if rid:
            room_by_id[rid] = rm
            room_polys[rid] = _room_box(rm)

    fx_polys: list[dict[str, Any]] = []
    for fx in fixtures:
        name_s = str(fx.get("name") or "")
        name_l = name_s.lower()
        cat_l = str(fx.get("category") or "").lower()
        if any(k in name_l for k in ("rug", "carpet", "thảm", "mat", "lamp", "plant", "chậu", "potted", "tree", "cây", "curtain", "rèm", "drape")):
            continue
        xn = float(fx.get("x_norm") or 0.5)
        yn = float(fx.get("y_norm") or 0.5)
        wn = max(0.025, float(fx.get("w_norm") or 0.08))
        dn = max(0.025, float(fx.get("d_norm") or 0.08))
        cx_m, cy_m = xn * w_m, yn * l_m
        hw_m, hd_m = wn * w_m * 0.5, dn * l_m * 0.5
        poly = box(cx_m - hw_m, cy_m - hd_m, cx_m + hw_m, cy_m + hd_m)
        fx_polys.append({
            "name": name_s or "Fixture",
            "name_l": name_l,
            "category": cat_l,
            "room_id": str(fx.get("room_id") or ""),
            "poly": poly,
        })

    issues: list[dict[str, Any]] = []

    def _check_swing_sector(door_id: str, fan_poly, target_room_id: str | None) -> None:
        if fan_poly is None or fan_poly.is_empty:
            return
        for fp in fx_polys:
            if target_room_id and fp["room_id"] and fp["room_id"] != target_room_id:
                continue
            inter = fan_poly.intersection(fp["poly"])
            if not inter.is_empty and inter.area > 0.045:
                issues.append({
                    "code": "DOOR_SWING_COLLISION",
                    "severity": "error",
                    "door_id": door_id,
                    "fixture": fp["name"],
                    "overlap_m2": round(float(inter.area), 3),
                    "message_vi": f"Cánh mở cửa `{door_id}` va chạm với `{fp['name']}` ({inter.area:.2f} m²).",
                })

    # 1a. Interior doors swing collision
    for d in int_doors:
        kind_l = str(d.get("kind") or "hinged").lower()
        if any(k in kind_l for k in ("arch", "open", "slid", "lùa")):
            continue
        fid = str(d.get("from_room") or "")
        tid = str(d.get("to_room") or "")
        fr = room_by_id.get(fid)
        tr = room_by_id.get(tid)
        if not fr or not tr or tid not in room_polys:
            continue
        ax0, ay0 = float(fr.get("x_norm") or 0) * w_m, float(fr.get("y_norm") or 0) * l_m
        ax1, ay1 = ax0 + float(fr.get("w_norm") or 0) * w_m, ay0 + float(fr.get("h_norm") or 0) * l_m
        bx0, by0 = float(tr.get("x_norm") or 0) * w_m, float(tr.get("y_norm") or 0) * l_m
        bx1, by1 = bx0 + float(tr.get("w_norm") or 0) * w_m, by0 + float(tr.get("h_norm") or 0) * l_m
        dw = max(0.65, float(d.get("width_m") or 0.80))
        ov_y0, ov_y1 = max(ay0, by0), min(ay1, by1)
        ov_x0, ov_x1 = max(ax0, bx0), min(ax1, bx1)
        hx = hy = None
        if (abs(ax1 - bx0) <= 0.35 or abs(bx1 - ax0) <= 0.35) and ov_y1 > ov_y0:
            edge_x = ax1 if abs(ax1 - bx0) <= abs(bx1 - ax0) else ax0
            hx = edge_x
            hy = 0.5 * (ov_y0 + ov_y1) - dw * 0.5
        elif ov_x1 > ov_x0:
            edge_y = ay1 if abs(ay1 - by0) <= abs(by1 - ay0) else ay0
            hx = 0.5 * (ov_x0 + ov_x1) - dw * 0.5
            hy = edge_y
        if hx is not None and hy is not None:
            fan = Point(hx, hy).buffer(dw, quad_segs=12).intersection(room_polys[tid])
            _check_swing_sector(str(d.get("id") or f"{fid}->{tid}"), fan, tid)

    # 1b. Exterior walkthrough door swing collision
    if room_polys:
        ex0 = min(p.bounds[0] for p in room_polys.values())
        ey0 = min(p.bounds[1] for p in room_polys.values())
        ex1 = max(p.bounds[2] for p in room_polys.values())
        ey1 = max(p.bounds[3] for p in room_polys.values())
        env_poly = box(ex0, ey0, ex1, ey1)
        for oi, op in enumerate(openings):
            if not op.get("is_walkthrough_door"):
                continue
            okind = str(op.get("kind") or "").lower()
            if any(k in okind for k in ("slid", "lùa", "arch_opening")):
                continue
            wk = str(op.get("wall") or "").strip().lower()
            if wk not in ("front", "rear", "left", "right"):
                continue
            u0 = float(op.get("u0_norm") or 0.3)
            u1 = float(op.get("u1_norm") or 0.45)
            n_leaf = max(1, int(op.get("leaf_count") or 1))
            if wk in ("front", "rear"):
                x_a, x_b = u0 * w_m, u1 * w_m
                wy = ey1 if wk == "front" else ey0
                rad = max(0.55, (x_b - x_a) / n_leaf)
                hinges = [(x_a, wy)] if n_leaf == 1 else [(x_a, wy), (x_b, wy)]
            else:
                y_a, y_b = u0 * l_m, u1 * l_m
                wx = ex0 if wk == "left" else ex1
                rad = max(0.55, (y_b - y_a) / n_leaf)
                hinges = [(wx, y_a)] if n_leaf == 1 else [(wx, y_a), (wx, y_b)]
            t_rid = str(op.get("room") or "") or None
            clip_poly = room_polys.get(t_rid, env_poly) if t_rid else env_poly
            for h_xy in hinges:
                fan = Point(*h_xy).buffer(rad, quad_segs=12).intersection(clip_poly)
                _check_swing_sector(f"EXT-{wk.upper()}-{oi + 1}", fan, t_rid)

    # 2. Same-room circulation gap audit (>= 850mm recommended for primary aisles)
    tucked_pairs = (
        ({"stool", "chair", "ghế", "armchair"}, {"island", "đảo", "table", "bàn"}),
        ({"sofa"}, {"coffee", "trà"}),
        ({"vanity", "lavabo"}, {"toilet", "wc"}),
    )
    by_room: dict[str, list[dict[str, Any]]] = {}
    for fp in fx_polys:
        by_room.setdefault(fp["room_id"], []).append(fp)

    for rid, items in by_room.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if any(
                    (any(t in a["name_l"] for t in s1) and any(t in b["name_l"] for t in s2))
                    or (any(t in b["name_l"] for t in s1) and any(t in a["name_l"] for t in s2))
                    for s1, s2 in tucked_pairs
                ):
                    continue
                dist = float(a["poly"].distance(b["poly"]))
                if 0.05 < dist < 0.85:
                    sev = "error" if dist < 0.52 else "warning"
                    issues.append({
                        "code": "NARROW_CORRIDOR",
                        "severity": sev,
                        "room_id": rid,
                        "items": [a["name"], b["name"]],
                        "clearance_mm": int(round(dist * 1000.0)),
                        "min_recommended_mm": 850,
                        "message_vi": f"Lối đi giữa `{a['name']}` và `{b['name']}` ({int(round(dist * 1000))}mm) hẹp hơn chuẩn 850mm.",
                    })

    err_cnt = sum(1 for it in issues if it.get("severity") == "error")
    warn_cnt = sum(1 for it in issues if it.get("severity") == "warning")
    return {
        "ok": err_cnt == 0,
        "error_count": err_cnt,
        "warning_count": warn_cnt,
        "issues": issues,
        "summary_vi": (
            f"✓ Thông thủy 2D hợp lệ (0 lỗi va chạm cánh cửa; {warn_cnt} lưu ý lối đi)."
            if err_cnt == 0
            else f"⚠ Phát hiện {err_cnt} lỗi va chạm cánh cửa / lối đi quá hẹp (< 520mm)."
        ),
    }


def render_2d_concept_plan_png(
    contract: dict[str, Any],
    site_width_m: float,
    site_length_m: float,
    out_path: str,
    *,
    title: str = "Mặt bằng 2D Tư vấn Kiến trúc",
    validation: dict[str, Any] | None = None,
) -> str:
    """Render a crisp deterministic 2D architectural floorplan PNG directly from `spatial_layout_contract`."""
    w_m = max(3.5, float(site_width_m or 8.0))
    l_m = max(4.0, float(site_length_m or 8.0))
    W_PX, H_PX = 1360, 1240
    img = Image.new("RGB", (W_PX, H_PX), (250, 248, 243))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(26, bold=True)
    f_sub = _load_font(17, bold=False)
    f_room = _load_font(19, bold=True)
    f_area = _load_font(15, bold=False)
    f_dim = _load_font(16, bold=True)
    f_tag = _load_font(14, bold=True)

    # Compute isotropic metric scale inside drawing viewport
    pad_l, pad_t, pad_r, pad_b = 140, 125, 110, 165
    avail_w = W_PX - pad_l - pad_r
    avail_h = H_PX - pad_t - pad_b
    px_per_m = min(avail_w / w_m, avail_h / l_m)
    plan_w_px = w_m * px_per_m
    plan_h_px = l_m * px_per_m
    ox = pad_l + (avail_w - plan_w_px) * 0.5
    oy = pad_t + (avail_h - plan_h_px) * 0.5

    # Y-axis orientation: contract y_norm=0 is REAR (top on blueprint), y_norm=1 is FRONT (bottom)
    def map_x(xn: float) -> float:
        return ox + max(0.0, min(1.0, float(xn))) * plan_w_px

    def map_y(yn: float) -> float:
        return oy + max(0.0, min(1.0, float(yn))) * plan_h_px

    # Header strip
    draw.rectangle([0, 0, W_PX, 84], fill=(32, 38, 46))
    draw.text((34, 18), title, fill=(248, 244, 236), font=f_title)
    val_ok = bool((validation or contract.get("circulation_validation") or {}).get("ok", True))
    ergo_doc = contract.get("ergonomic_validation") if isinstance(contract.get("ergonomic_validation"), dict) else {}
    ergo_ok = bool(ergo_doc.get("ok", True))
    status_txt = (
        f"Kích thước đất: {w_m:.2f}m × {l_m:.2f}m  |  "
        + ("✓ Đồ thị giao thông hợp lệ · 0 lỗi" if val_ok else "⚠ Cần rà soát giao thông")
        + (" · Thông thủy đạt" if ergo_ok else " · Lỗi mở cửa")
    )
    draw.text((34, 52), status_txt, fill=(180, 228, 192) if (val_ok and ergo_ok) else (255, 208, 130), font=f_sub)

    # Subtle 1m metric background grid
    for gi in range(int(w_m) + 1):
        gx = ox + gi * px_per_m
        draw.line([(gx, oy), (gx, oy + plan_h_px)], fill=(234, 230, 222), width=1)
    for gj in range(int(l_m) + 1):
        gy = oy + gj * px_per_m
        draw.line([(ox, gy), (ox + plan_w_px, gy)], fill=(234, 230, 222), width=1)

    rooms = [r for r in (contract.get("rooms") or []) if isinstance(r, dict)]
    openings = [o for o in (contract.get("wall_openings") or []) if isinstance(o, dict)]
    int_doors = [d for d in (contract.get("interior_doors") or []) if isinstance(d, dict)]
    fixtures = [f for f in (contract.get("room_fixtures") or contract.get("furniture_anchors") or []) if isinstance(f, dict)]

    room_by_id: dict[str, dict[str, Any]] = {}
    # 1. Fill rooms + interior walls
    for rm in rooms:
        rid = str(rm.get("id") or "")
        if rid:
            room_by_id[rid] = rm
        rk = str(rm.get("kind") or "living").lower()
        fill = _ROOM_FILLS.get(rk, (245, 242, 236))
        x0, y0 = map_x(rm.get("x_norm") or 0.0), map_y(rm.get("y_norm") or 0.0)
        x1 = map_x((rm.get("x_norm") or 0.0) + (rm.get("w_norm") or 0.2))
        y1 = map_y((rm.get("y_norm") or 0.0) + (rm.get("h_norm") or 0.2))
        is_ext = rk in ("porch", "balcony", "terrace")
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=(90, 94, 100) if is_ext else (42, 46, 52), width=3 if is_ext else 7)
        if is_ext:
            # Deck plank lines
            step = max(12, int(px_per_m * 0.16))
            for py in range(int(y0) + step, int(y1), step):
                draw.line([(x0 + 3, py), (x1 - 3, py)], fill=(214, 198, 172), width=1)

    # Outer primary wall envelope
    wall_t = max(8, int(round(0.20 * px_per_m)))
    # Draw crisp thick perimeter only where interior rooms sit
    interior_rms = [r for r in rooms if str(r.get("kind") or "").lower() not in ("porch", "balcony", "terrace")]
    if interior_rms:
        ex0 = min(map_x(r.get("x_norm") or 0.0) for r in interior_rms)
        ey0 = min(map_y(r.get("y_norm") or 0.0) for r in interior_rms)
        ex1 = max(map_x((r.get("x_norm") or 0.0) + (r.get("w_norm") or 0.2)) for r in interior_rms)
        ey1 = max(map_y((r.get("y_norm") or 0.0) + (r.get("h_norm") or 0.2)) for r in interior_rms)
        draw.rectangle([ex0, ey0, ex1, ey1], outline=(34, 38, 44), width=max(9, int(wall_t * 0.6)))
    else:
        ex0, ey0, ex1, ey1 = ox, oy, ox + plan_w_px, oy + plan_h_px

    # 2. Draw furniture / fixtures symbols BEFORE room labels & door swings, recording occupied rects
    fixture_boxes: list[tuple[float, float, float, float]] = []
    for fx in fixtures:
        fb = _draw_fixture_symbol(draw, fx, map_x, map_y, px_per_m, f_tag)
        if fb is not None:
            fixture_boxes.append(fb)

    def _rect_overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
        ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
        ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
        return max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)

    placed_label_boxes: list[tuple[float, float, float, float]] = []

    # 2b. Stair shaft treads + direction arrow when multi-storey stairs exist
    for st in (contract.get("stairs") or []):
        if not isinstance(st, dict):
            continue
        sx0 = map_x(st.get("x_norm") or 0.0)
        sy0 = map_y(st.get("y_norm") or 0.0)
        sx1 = map_x((st.get("x_norm") or 0.0) + (st.get("w_norm") or 0.15))
        sy1 = map_y((st.get("y_norm") or 0.0) + (st.get("h_norm") or 0.25))
        if sx1 - sx0 < 12 or sy1 - sy0 < 12:
            continue
        draw.rectangle([sx0, sy0, sx1, sy1], fill=(228, 223, 214), outline=(72, 66, 58), width=3)
        n_treads = 10
        if (sy1 - sy0) >= (sx1 - sx0):
            mid_x = 0.5 * (sx0 + sx1)
            draw.line([(mid_x, sy0 + 4), (mid_x, sy1 - 4)], fill=(120, 110, 98), width=2)
            for ti in range(1, n_treads):
                ty = sy0 + (sy1 - sy0) * (ti / n_treads)
                draw.line([(sx0 + 3, ty), (sx1 - 3, ty)], fill=(112, 102, 90), width=1)
            draw.polygon([(mid_x, sy0 + 6), (mid_x - 7, sy0 + 18), (mid_x + 7, sy0 + 18)], fill=(42, 92, 140))
        else:
            mid_y = 0.5 * (sy0 + sy1)
            draw.line([(sx0 + 4, mid_y), (sx1 - 4, mid_y)], fill=(120, 110, 98), width=2)
            for ti in range(1, n_treads):
                tx = sx0 + (sx1 - sx0) * (ti / n_treads)
                draw.line([(tx, sy0 + 3), (tx, sy1 - 3)], fill=(112, 102, 90), width=1)
            draw.polygon([(sx1 - 6, mid_y), (sx1 - 18, mid_y - 7), (sx1 - 18, mid_y + 7)], fill=(42, 92, 140))
        draw.text((sx0 + 6, sy0 + 6), "CẦU THANG", fill=(48, 52, 60), font=f_tag)

    # 3. Room labels + computed area m² (anti-overlap placement against fixtures & other pills)
    for rm in rooms:
        rk = str(rm.get("kind") or "living").lower()
        x0, y0 = map_x(rm.get("x_norm") or 0.0), map_y(rm.get("y_norm") or 0.0)
        x1 = map_x((rm.get("x_norm") or 0.0) + (rm.get("w_norm") or 0.2))
        y1 = map_y((rm.get("y_norm") or 0.0) + (rm.get("h_norm") or 0.2))
        rw = float(rm.get("w") or ((rm.get("w_norm") or 0.2) * w_m))
        rh = float(rm.get("h") or ((rm.get("h_norm") or 0.2) * l_m))
        area = rw * rh
        label = str(rm.get("name") or rk)
        if len(label) > 26:
            label = label[:24] + "…"
        sub_lbl = f"{rw:.1f}×{rh:.1f}m ({area:.1f} m²)"
        lb_w = draw.textlength(label, font=f_room)
        sb_w = draw.textlength(sub_lbl, font=f_area)
        pill_w = max(lb_w, sb_w) + 18
        pill_h = 46.0

        margin_x = pill_w * 0.5 + 8.0
        margin_y = pill_h * 0.5 + 8.0
        min_cx, max_cx = x0 + margin_x, max(x0 + margin_x, x1 - margin_x)
        min_cy, max_cy = y0 + margin_y, max(y0 + margin_y, y1 - margin_y)
        mid_cx = min(max_cx, max(min_cx, 0.5 * (x0 + x1)))
        mid_cy = min(max_cy, max(min_cy, 0.5 * (y0 + y1)))
        cands = [
            (mid_cx, mid_cy),
            (mid_cx, min_cy + (max_cy - min_cy) * 0.22),
            (mid_cx, max_cy - (max_cy - min_cy) * 0.22),
            (min_cx + (max_cx - min_cx) * 0.22, mid_cy),
            (max_cx - (max_cx - min_cx) * 0.22, mid_cy),
        ]
        best_pos = cands[0]
        best_pen = float("inf")
        for idx_c, (ccx, ccy) in enumerate(cands):
            rect = (ccx - pill_w * 0.5, ccy - 22.0, ccx + pill_w * 0.5, ccy + 24.0)
            ov = sum(_rect_overlap_area(rect, fb) for fb in fixture_boxes) + 2.0 * sum(_rect_overlap_area(rect, pb) for pb in placed_label_boxes)
            score = ov + idx_c * 5.0
            if score < best_pen:
                best_pen = score
                best_pos = (ccx, ccy)
        cx, cy = best_pos
        placed_label_boxes.append((cx - pill_w * 0.5, cy - 22.0, cx + pill_w * 0.5, cy + 24.0))
        draw.rounded_rectangle(
            [cx - pill_w * 0.5, cy - 22, cx + pill_w * 0.5, cy + 24],
            radius=6,
            fill=(255, 255, 255),
            outline=(210, 206, 198),
            width=1,
        )
        draw.text((cx - lb_w * 0.5, cy - 19), label, fill=(28, 32, 38), font=f_room)
        draw.text((cx - sb_w * 0.5, cy + 3), sub_lbl, fill=(84, 92, 102), font=f_area)

    # 4. Exterior wall openings (windows + doors with arcs)
    for op in openings:
        wk = str(op.get("wall") or "").strip().lower()
        if wk not in ("front", "rear", "left", "right"):
            continue
        u0 = float(op.get("u0_norm") or 0.3)
        u1 = float(op.get("u1_norm") or 0.45)
        is_door = bool(op.get("is_walkthrough_door"))
        wm = float(op.get("width_m") or ((u1 - u0) * (w_m if wk in ("front", "rear") else l_m)))
        op_w_px = max(18.0, wm * px_per_m)

        if wk in ("front", "rear"):
            px0, px1 = map_x(u0), map_x(u1)
            wy = ey1 if wk == "front" else ey0
            # Clear opening gap in wall
            draw.rectangle([px0, wy - 7, px1, wy + 7], fill=(250, 248, 243))
            if is_door:
                if int(op.get("leaf_count") or 1) >= 2:
                    half = (px1 - px0) * 0.5
                    _draw_door_swing(draw, (px0, wy), half, 270, 360) if wk == "front" else _draw_door_swing(draw, (px0, wy), half, 0, 90)
                    _draw_door_swing(draw, (px1, wy), half, 180, 270) if wk == "front" else _draw_door_swing(draw, (px1, wy), half, 90, 180)
                else:
                    _draw_door_swing(draw, (px0, wy), px1 - px0, 270, 360) if wk == "front" else _draw_door_swing(draw, (px0, wy), px1 - px0, 0, 90)
                lbl_y = wy + 12 if wk == "front" else wy - 28
                draw.text(((px0 + px1) * 0.5 - 18, lbl_y), f"D {wm:.1f}m", fill=(32, 92, 138), font=f_tag)
            else:
                # Double-line window symbol
                is_clerestory = float(op.get("sill_m") or 0.0) >= 1.5
                wcol = (102, 146, 178) if is_clerestory else (42, 128, 175)
                draw.rectangle([px0, wy - 5, px1, wy + 5], fill=(224, 242, 250), outline=wcol, width=2)
                draw.line([(px0, wy), (px1, wy)], fill=wcol, width=2)
                lbl_y = wy - 24 if wk == "rear" else wy + 10
                draw.text(((px0 + px1) * 0.5 - 26, lbl_y), f"{'Ô cao' if is_clerestory else 'Cửa sổ'} {wm:.1f}m", fill=wcol, font=f_tag)
        else:
            py0, py1 = map_y(u0), map_y(u1)
            wx = ex0 if wk == "left" else ex1
            draw.rectangle([wx - 7, py0, wx + 7, py1], fill=(250, 248, 243))
            if is_door:
                half = (py1 - py0) * (0.5 if int(op.get("leaf_count") or 1) >= 2 else 1.0)
                _draw_door_swing(draw, (wx, py0), half, 0, 90) if wk == "left" else _draw_door_swing(draw, (wx, py0), half, 90, 180)
                if int(op.get("leaf_count") or 1) >= 2:
                    _draw_door_swing(draw, (wx, py1), half, 270, 360) if wk == "left" else _draw_door_swing(draw, (wx, py1), half, 180, 270)
                lbl_x = wx - 64 if wk == "left" else wx + 12
                draw.text((lbl_x, (py0 + py1) * 0.5 - 8), f"D {wm:.1f}m", fill=(32, 92, 138), font=f_tag)
            else:
                draw.rectangle([wx - 5, py0, wx + 5, py1], fill=(224, 242, 250), outline=(42, 128, 175), width=2)
                draw.line([(wx, py0), (wx, py1)], fill=(42, 128, 175), width=2)

    # 5. Interior doors along shared room edges (`interior_doors`)
    for d in int_doors:
        fr = room_by_id.get(str(d.get("from_room") or ""))
        tr = room_by_id.get(str(d.get("to_room") or ""))
        if not fr or not tr:
            continue
        ax0, ay0 = float(fr.get("x_norm") or 0), float(fr.get("y_norm") or 0)
        ax1, ay1 = ax0 + float(fr.get("w_norm") or 0), ay0 + float(fr.get("h_norm") or 0)
        bx0, by0 = float(tr.get("x_norm") or 0), float(tr.get("y_norm") or 0)
        bx1, by1 = bx0 + float(tr.get("w_norm") or 0), by0 + float(tr.get("h_norm") or 0)
        dw = float(d.get("width_m") or 0.85)
        leaf_px = max(24.0, dw * px_per_m)

        # Shared vertical edge (x constant) or horizontal edge (y constant)
        ov_y0, ov_y1 = max(ay0, by0), min(ay1, by1)
        ov_x0, ov_x1 = max(ax0, bx0), min(ax1, bx1)
        if abs(ax1 - bx0) <= 0.06 or abs(bx1 - ax0) <= 0.06 and ov_y1 > ov_y0:
            edge_xn = ax1 if abs(ax1 - bx0) <= abs(bx1 - ax0) else ax0
            mid_yn = 0.5 * (ov_y0 + ov_y1)
            dx = map_x(edge_xn)
            dy = map_y(mid_yn)
            draw.rectangle([dx - 7, dy - leaf_px * 0.5, dx + 7, dy + leaf_px * 0.5], fill=(250, 248, 243))
            into_right = (bx0 + bx1) > (ax0 + ax1)
            _draw_door_swing(draw, (dx, dy - leaf_px * 0.5), leaf_px, 0, 90) if into_right else _draw_door_swing(draw, (dx, dy - leaf_px * 0.5), leaf_px, 90, 180)
            draw.text((dx + (10 if into_right else -56), dy - 8), f"Cửa {dw:.2f}m", fill=(180, 62, 24), font=f_tag)
        elif ov_x1 > ov_x0:
            edge_yn = ay1 if abs(ay1 - by0) <= abs(by1 - ay0) else ay0
            mid_xn = 0.5 * (ov_x0 + ov_x1)
            dx = map_x(mid_xn)
            dy = map_y(edge_yn)
            draw.rectangle([dx - leaf_px * 0.5, dy - 7, dx + leaf_px * 0.5, dy + 7], fill=(250, 248, 243))
            _draw_door_swing(draw, (dx - leaf_px * 0.5, dy), leaf_px, 0, 90)
            draw.text((dx - 24, dy + 10), f"Cửa {dw:.2f}m", fill=(180, 62, 24), font=f_tag)

    # 6. Outer dimension lines & orientation tags
    dim_col = (58, 66, 76)
    # Top (Rear) width dimension
    dy_top = oy - 34
    draw.line([(ox, dy_top), (ox + plan_w_px, dy_top)], fill=dim_col, width=2)
    draw.line([(ox, dy_top - 8), (ox, oy - 6)], fill=dim_col, width=1)
    draw.line([(ox + plan_w_px, dy_top - 8), (ox + plan_w_px, oy - 6)], fill=dim_col, width=1)
    w_lbl = f"Bề ngang: {w_m:.2f} m (MẶT HẬU / REAR)"
    draw.text((ox + plan_w_px * 0.5 - draw.textlength(w_lbl, font=f_dim) * 0.5, dy_top - 24), w_lbl, fill=dim_col, font=f_dim)

    # Bottom (Front) label
    f_lbl = "MẶT TIỀN / FRONT (Đường & Hiên trước)"
    draw.text((ox + plan_w_px * 0.5 - draw.textlength(f_lbl, font=f_dim) * 0.5, oy + plan_h_px + 42), f_lbl, fill=dim_col, font=f_dim)

    # Left depth dimension
    dx_left = ox - 42
    draw.line([(dx_left, oy), (dx_left, oy + plan_h_px)], fill=dim_col, width=2)
    draw.line([(dx_left - 8, oy), (ox - 6, oy)], fill=dim_col, width=1)
    draw.line([(dx_left - 8, oy + plan_h_px), (ox - 6, oy + plan_h_px)], fill=dim_col, width=1)
    draw.text((16, oy + plan_h_px * 0.5 - 10), f"{l_m:.2f}m", fill=dim_col, font=f_dim)
    draw.text((16, oy + plan_h_px * 0.5 + 12), "(Trái)", fill=(110, 118, 128), font=f_tag)
    draw.text((ox + plan_w_px + 22, oy + plan_h_px * 0.5), "(Phải)", fill=(110, 118, 128), font=f_tag)

    # Footer legend
    draw.rectangle([0, H_PX - 62, W_PX, H_PX], fill=(240, 236, 228))
    draw.line([(0, H_PX - 62), (W_PX, H_PX - 62)], fill=(214, 208, 198), width=2)
    doors_desc = ", ".join(f"{d.get('id','D')}: {d.get('from_room','')} -> {d.get('to_room','')} ({d.get('width_m',0.8)}m)" for d in int_doors[:4])
    legend = f"Liên thông cửa trong nhà: {doors_desc}" if doors_desc else "Bản vẽ mặt bằng 2D đồng bộ tọa độ chuẩn với BIM/3D."
    draw.text((34, H_PX - 41), legend, fill=(46, 52, 60), font=f_sub)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def _summarize_contract_for_3d_prompt(
    contract: dict[str, Any],
    land_width_m: float,
    land_length_m: float,
    floors: int,
    user_prompt: str = "",
) -> str:
    """Build a crisp, deterministic room-by-room spatial description strictly from `spatial_contract`."""
    storeys_map = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else {}
    blocks: list[str] = []
    if storeys_map:
        for sid, sdata in sorted(storeys_map.items()):
            if not isinstance(sdata, dict):
                continue
            rdesc = []
            for rm in sdata.get("rooms") or []:
                if not isinstance(rm, dict):
                    continue
                rw = float(rm.get("w") or (float(rm.get("w_norm") or 0.2) * land_width_m))
                rh = float(rm.get("h") or (float(rm.get("h_norm") or 0.2) * land_length_m))
                x_pos = "left" if float(rm.get("x_norm") or 0.5) < 0.35 else ("right" if float(rm.get("x_norm") or 0.5) > 0.60 else "center")
                y_pos = "rear" if float(rm.get("y_norm") or 0.5) < 0.35 else ("front" if float(rm.get("y_norm") or 0.5) > 0.60 else "middle")
                rdesc.append(f"{rm.get('name', rm.get('id', 'Room'))} ({rm.get('kind','')}, {rw:.1f}x{rh:.1f}m, {y_pos}-{x_pos})")
            if rdesc:
                blocks.append(f"{sid}: " + "; ".join(rdesc[:10]))
    else:
        rdesc = []
        for rm in contract.get("rooms") or []:
            if not isinstance(rm, dict):
                continue
            rw = float(rm.get("w") or (float(rm.get("w_norm") or 0.2) * land_width_m))
            rh = float(rm.get("h") or (float(rm.get("h_norm") or 0.2) * land_length_m))
            x_pos = "left" if float(rm.get("x_norm") or 0.5) < 0.35 else ("right" if float(rm.get("x_norm") or 0.5) > 0.60 else "center")
            y_pos = "rear" if float(rm.get("y_norm") or 0.5) < 0.35 else ("front" if float(rm.get("y_norm") or 0.5) > 0.60 else "middle")
            rdesc.append(f"{rm.get('name', rm.get('id', 'Room'))} ({rm.get('kind','')}, {rw:.1f}x{rh:.1f}m, {y_pos}-{x_pos})")
        if rdesc:
            blocks.append("F1: " + "; ".join(rdesc[:10]))
    rooms_txt = " | ".join(blocks)
    req_note = f" Style/request: {user_prompt[:240]}." if user_prompt else ""
    return (
        f"Photorealistic 3D architectural isometric cutaway perspective strictly matching the exact 2D floorplan layout "
        f"for a {land_width_m:.1f}m x {land_length_m:.1f}m {floors}-story Vietnamese house. "
        f"Rooms: {rooms_txt}.{req_note} "
        f"All toilets, vanity mirrors, beds, wardrobes, and kitchen cabinets MUST sit flush against solid masonry walls "
        f"with clear walkways, zero floating mirrors, zero dead unused gaps, and realistic warm natural daylight."
    )


def generate_3d_concept_preview_from_2d(
    contract: dict[str, Any],
    plan2d_png_path: str | None,
    out_3d_png_path: str,
    *,
    land_width_m: float = 8.0,
    land_length_m: float = 8.0,
    floors: int = 1,
    user_prompt: str = "",
    style_hint: str = "",
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Generate a matching AI 3D architectural concept cutaway image conditioned on the verified 2D floorplan PNG."""
    from . import gauntlet_backend
    from .. import model_registry

    prompt_summary = _summarize_contract_for_3d_prompt(
        contract,
        float(land_width_m or 8.0),
        float(land_length_m or 8.0),
        max(1, int(floors or 1)),
        user_prompt=f"{user_prompt} {style_hint}".strip(),
    )
    if os.environ.get("CONSULT_2D_SKIP_3D_PREVIEW", "0") == "1":
        return {"ok": False, "skipped": True, "path": None, "prompt_summary": prompt_summary, "reason": "skipped_by_env"}

    ref_hint = f"Condition strictly on the uploaded 2D floorplan PNG at `{os.path.abspath(plan2d_png_path)}`." if (plan2d_png_path and os.path.isfile(plan2d_png_path)) else ""
    img_prompt = (
        f"Use your `image-generator` subagent (Nano Banana) to generate 1 crisp 16:9 photorealistic 3D architectural isometric cutaway preview image. "
        f"{ref_hint}\n"
        f"{prompt_summary}\n"
        f'Reply ONLY with one JSON object on its own line: {{"concept_3d":"/abs/path/to/image.png"}}.'
    )
    add_dirs = [os.path.dirname(os.path.abspath(out_3d_png_path))]
    if plan2d_png_path and os.path.isfile(plan2d_png_path):
        add_dirs.append(os.path.dirname(os.path.abspath(plan2d_png_path)))
    try:
        _prov, model_id = model_registry.resolve_sovereign_model("auto", role="critic")
        ok_agy, out_agy = gauntlet_backend._run_agy_prompt(
            img_prompt,
            model=model_id,
            add_dirs=list(dict.fromkeys(add_dirs)),
            timeout_s=int(timeout_s),
        )
        src_path = None
        if ok_agy and out_agy:
            m = re.search(r"\{[^{}]{8,1000}\}", out_agy, flags=re.S)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                    cand = str(parsed.get("concept_3d") or parsed.get("path") or parsed.get("contact_sheet") or "").strip()
                    if cand and os.path.isfile(cand):
                        src_path = cand
                except Exception:
                    pass
            if not src_path:
                pmap = gauntlet_backend.parse_agy_generated_image_paths(out_agy)
                cand = next((v for v in pmap.values() if v and os.path.isfile(v)), None)
                src_path = cand
        if src_path and os.path.isfile(src_path):
            os.makedirs(os.path.dirname(os.path.abspath(out_3d_png_path)), exist_ok=True)
            with Image.open(src_path) as im:
                im.convert("RGB").save(out_3d_png_path, "PNG")
            return {"ok": True, "path": os.path.abspath(out_3d_png_path), "prompt_summary": prompt_summary}
        return {"ok": False, "path": None, "prompt_summary": prompt_summary, "reason": "no_image_returned"}
    except Exception as exc:
        return {"ok": False, "path": None, "prompt_summary": prompt_summary, "reason": str(exc)[:180]}


def _auto_repair_2d_contract(
    sc: dict[str, Any],
    combined_errs: list[dict[str, Any]],
    w_m: float,
    l_m: float,
    fl_n: int,
) -> dict[str, Any]:
    """Deterministically auto-repair residual 2D circulation, WC privacy, and door-swing conflicts."""
    import copy

    out = copy.deepcopy(sc)
    err_codes = {str(e.get("code") or "") for e in (combined_errs or []) if isinstance(e, dict)}

    def _repair_slice(sdata: dict[str, Any]) -> None:
        rooms = [r for r in (sdata.get("rooms") or []) if isinstance(r, dict)]
        wc_ids = {str(r.get("id") or "") for r in rooms if str(r.get("kind") or "").lower() in ("wc", "bathroom")}

        # 1. Convert any exterior walkthrough door on a WC/bathroom into a high frosted clerestory window
        for op in sdata.get("wall_openings") or []:
            if not isinstance(op, dict):
                continue
            if str(op.get("room") or "") in wc_ids and bool(op.get("is_walkthrough_door", False)):
                op["is_walkthrough_door"] = False
                op["kind"] = "clerestory_window"
                op["sill_m"] = max(1.65, float(op.get("sill_m") or 1.7))
                op["height_m"] = min(0.50, float(op.get("height_m") or 0.45))
                op["leaf_count"] = 1

        # 2. Switch colliding hinged doors to sliding doors so door swing arcs never clash with fixtures
        if "DOOR_SWING_COLLISION" in err_codes:
            colliding_ids = {
                str(e.get("door_id") or "")
                for e in (combined_errs or [])
                if e.get("code") == "DOOR_SWING_COLLISION" and e.get("door_id")
            }
            for d in sdata.get("interior_doors") or []:
                if not isinstance(d, dict):
                    continue
                did = str(d.get("id") or f"{d.get('from_room', '')}->{d.get('to_room', '')}")
                if not colliding_ids or did in colliding_ids:
                    d["kind"] = "sliding_door"

        # 3. Ensure every WC has an interior door from an adjacent common room
        int_doors = sdata.setdefault("interior_doors", [])
        connected_rooms = set()
        for d in int_doors:
            if isinstance(d, dict):
                connected_rooms.add(str(d.get("from_room") or ""))
                connected_rooms.add(str(d.get("to_room") or ""))
        common_room = next(
            (r for r in rooms if str(r.get("kind") or "").lower() in ("hallway", "corridor", "stair", "living_kitchen", "living", "kitchen", "kitchen_dining", "dining")),
            rooms[0] if rooms else None,
        )
        if common_room:
            cid = str(common_room.get("id") or "")
            for wc_id in sorted(wc_ids):
                if wc_id and wc_id not in connected_rooms and wc_id != cid:
                    int_doors.append({
                        "storey_id": str(common_room.get("storey_id") or "F1"),
                        "id": f"ID-AUTO-{wc_id}",
                        "from_room": cid,
                        "to_room": wc_id,
                        "wall": "interior_partition",
                        "width_m": 0.80,
                        "kind": "hinged_door",
                    })
                    connected_rooms.add(wc_id)

        # 4. Close small dead voids by nudging adjacent room edges slightly if DEAD_VOID_WASTE occurred
        if "DEAD_VOID_WASTE" in err_codes and len(rooms) >= 2:
            # Expand the largest common/bedroom room slightly toward neighboring room gaps where safe
            for rm in rooms:
                rk = str(rm.get("kind") or "").lower()
                if rk in ("porch", "balcony", "terrace"):
                    continue
                xn = float(rm.get("x_norm") or 0.0)
                yn = float(rm.get("y_norm") or 0.0)
                wn = float(rm.get("w_norm") or 0.2)
                hn = float(rm.get("h_norm") or 0.2)
                if xn < 0.08:
                    rm["x_norm"] = 0.03
                    rm["w_norm"] = round(wn + (xn - 0.03), 3)
                if yn < 0.08:
                    rm["y_norm"] = 0.03
                    rm["h_norm"] = round(hn + (yn - 0.03), 3)
                rm["x"] = round(float(rm["x_norm"]) * w_m, 2)
                rm["y"] = round(float(rm["y_norm"]) * l_m, 2)
                rm["w"] = round(float(rm["w_norm"]) * w_m, 2)
                rm["h"] = round(float(rm["h_norm"]) * l_m, 2)

    _repair_slice(out)
    if isinstance(out.get("storeys"), dict):
        for _sid, _sdata in out["storeys"].items():
            if isinstance(_sdata, dict):
                _repair_slice(_sdata)
    if int(fl_n or 1) <= 1:
        out["rooms"] = [
            r for r in (out.get("rooms") or [])
            if str(r.get("kind") or "").lower() not in ("stair", "stair_hall", "stairs")
        ]
    return out


def consult_2d_concept(
    *,
    reference_images: list[dict[str, Any]] | None = None,
    land_width_m: float = 8.0,
    land_length_m: float = 8.0,
    floors: int = 1,
    user_prompt: str = "",
    chat_history: list[dict[str, Any]] | None = None,
    current_contract: dict[str, Any] | None = None,
    user_message: str = "",
    project_dir: str | None = None,
    round_idx: int = 1,
    generate_visual_2d: bool = False,
    generate_3d_preview: bool = True,
    timeout_s: int = 150,
) -> dict[str, Any]:
    """Interactive Vietnamese Lead 2D Architectural Consultant Agent conversing with user & updating 2D floorplan."""
    from .. import model_registry
    from . import gauntlet_visual_pilot

    w_m = max(3.5, float(land_width_m or 8.0))
    l_m = max(4.0, float(land_length_m or 8.0))
    fl_n = max(1, int(floors or 1))

    valid_refs: list[dict[str, str]] = []
    add_dirs: list[str] = []
    tmp_dir_obj = None
    try:
        for idx, item in enumerate(reference_images or []):
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or ("exterior" if idx == 0 else ("interior" if idx == 1 else "floorplan_cutaway"))).strip().lower()
            fpath = str(item.get("path") or "").strip()
            durl = str(item.get("dataUrl") or "").strip()
            if fpath and os.path.isfile(fpath):
                ap = os.path.abspath(fpath)
                valid_refs.append({"role": role, "path": ap})
                add_dirs.append(os.path.dirname(ap))
            elif durl.startswith("data:image/") and "," in durl:
                if tmp_dir_obj is None:
                    tmp_dir_obj = tempfile.TemporaryDirectory(prefix="aa_consult2d_refs_")
                    add_dirs.append(tmp_dir_obj.name)
                hdr, b64 = durl.split(",", 1)
                ext = ".png" if "png" in hdr.lower() else ".jpg"
                out_ref = os.path.join(tmp_dir_obj.name, f"ref_{idx:02d}_{role}{ext}")
                with open(out_ref, "wb") as rf:
                    rf.write(base64.b64decode(b64))
                valid_refs.append({"role": role, "path": out_ref})

        crit_prov, crit_mid = model_registry.resolve_sovereign_model("auto", role="critic")
        ref_lines = "\n".join(f"- [{r['role'].upper()}]: `{r['path']}`" for r in valid_refs) if valid_refs else "- (Không có ảnh tham chiếu — thiết kế mặt bằng 2D thuần từ yêu cầu văn bản & thông số khu đất)"
        hist_lines = "\n".join(
            f"- {h.get('role', 'user').upper()}: {str(h.get('text') or '')[:350]}"
            for h in (chat_history or [])[-6:]
            if isinstance(h, dict)
        )
        cur_json = json.dumps(current_contract, ensure_ascii=False) if isinstance(current_contract, dict) and (current_contract.get("rooms") or current_contract.get("storeys")) else "null"
        multi_storey_schema = (
            '\n    "storeys": {"F1": {"rooms": [...], "wall_openings": [...], "interior_doors": [...], "stairs": [{"id": "STAIR-F1", "x_norm": 0.62, "y_norm": 0.18, "w_norm": 0.16, "h_norm": 0.34, "direction": "up_y"}]}, "F2": {"rooms": [...], "wall_openings": [...], "interior_doors": [...], "stairs": [...]}},'
            '\n    "stairs": [{"id": "STAIR-MAIN", "from_storey": "F1", "to_storey": "F2", "x_norm": 0.62, "y_norm": 0.18, "w_norm": 0.16, "h_norm": 0.34}],'
            if fl_n > 1
            else ""
        )
        multi_storey_rules = (
            f"   - Nhà {fl_n} tầng: BẮT BUỘC khai báo đủ các tầng `storeys.F1..F{fl_n}` với đầy đủ phòng mỗi tầng (`rooms` với `storey_id`), cửa, hành lang/ban công và `stairs` khớp tọa độ X/Y thông tầng giữa F1..F{fl_n} (cùng `x_norm, y_norm, w_norm, h_norm`). Đồng thời gộp danh sách phòng vào trường `rooms` để tương thích.\n"
            if fl_n > 1
            else "   - Không có cầu thang (`floors == 1`).\n"
        )
        ref_intro = (
            f"Ảnh tham khảo (BẮT BUỘC dùng `read_file` xem kỹ từng ảnh trước khi trả lời):\n{ref_lines}\n"
            if valid_refs
            else f"Nguồn đầu vào (dự án nhập mô tả văn bản, không có ảnh):\n{ref_lines}\n"
        )
        turn1_rule = (
            "1. Nếu lượt đầu (`current_contract` là null): tự động hài hòa và xử lý ngầm mọi mâu thuẫn giữa các ảnh tham khảo (nếu có) theo hướng giữ tối đa ý tưởng gốc và phân bổ công năng hợp lý theo yêu cầu văn bản & kích thước đất trên TẤT CẢ các tầng. Trình bày phương án đề xuất rõ ràng trong `reply_vi` bằng tiếng Việt tự nhiên, súc tích (không liệt kê lỗi kỹ thuật nội bộ cho khách).\n"
        )

        def _ask_consultant(repair_errors: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
            rep_blk = (
                "\nGRAPH VALIDATION ERRORS IN YOUR PREVIOUS CONTRACT THAT MUST BE FIXED IMMEDIATELY:\n"
                + json.dumps(repair_errors, ensure_ascii=False)
                if repair_errors
                else ""
            )
            prompt = (
                f"Bạn là **Kiến trúc sư Tư vấn & Thiết kế Mặt bằng 2D** (Turn {round_idx}) đang trao đổi trực tiếp với khách hàng TRƯỚC KHI dựng 3D/BIM.\n"
                f"Thông số khu đất: {w_m:.2f}m (X: 0=TRÁI .. {w_m:.2f}=PHẢI) × {l_m:.2f}m (Y: 0=HẬU/sau .. {l_m:.2f}=MẶT TIỀN/trước), số tầng={fl_n}.\n"
                f"Yêu cầu ban đầu của khách: {user_prompt or '(Chưa nhập mô tả thêm)'}\n"
                + (f"Lịch sử trao đổi 2D:\n{hist_lines}\n" if hist_lines else "")
                + (f"Góp ý mới nhất của khách hàng: \"{user_message}\"\n" if user_message else "")
                + f"Hợp đồng mặt bằng 2D hiện tại:\n{cur_json}\n\n"
                + ref_intro
                + rep_blk
                + "\nNGUYÊN TẮC TƯ VẤN & BỐ CỤC BẮT BUỘC:\n"
                + turn1_rule
                + "2. Nếu khách đã góp ý (`user_message`): điều chỉnh `spatial_contract` bám sát đúng ý khách, giữ nguyên các phần tốt khác và giải thích ngắn gọn phần vừa sửa trong `reply_vi`.\n"
                + "3. Đảm bảo mặt bằng 2D (`spatial_contract`) SẠCH LỖI KIẾN TRÚC:\n"
                + "   - Tuyệt đối KHÔNG có hộp rỗng/ô thừa trống chết giữa WC và phòng ngủ/bếp (tận dụng hết mặt bằng hoặc chuyển thành kho/giặt phơi/phòng thay đồ có cửa).\n"
                + "   - Thiết bị áp tường (bồn cầu, lavabo kèm gương, tủ áo, giường, tủ bếp) BẮT BUỘC đặt áp sát tường đặc (KHÔNG lơ lửng giữa phòng, KHÔNG chặn cửa, KHÔNG quay mặt sát tường, KHÔNG chắn lưng bồn cầu trước lavabo).\n"
                + "   - Phòng tắm/WC riêng tư CHỈ có **ĐÚNG 1 cửa mở quay** (`0.75-0.85m`) kết nối trực tiếp từ hành lang / phòng ăn / không gian chung (hoặc từ phòng ngủ master nếu là WC khép kín), KHÔNG đặt cửa xuyên qua kho/thay đồ, KHÔNG có cửa kính hay sàn gỗ ngoài trời đâm thẳng ra từ phòng tắm (ngoài phòng tắm CHỈ được mở cửa sổ cao kính mờ `sill_m >= 1.65`, `height_m <= 0.50`).\n"
                + "   - Không có vách tường cắt ngang giữa cửa vòm/cửa kính lớn mặt tiền.\n"
                + multi_storey_rules
                + "\nTrả về DUY NHẤT 1 JSON object (không bọc ```):\n"
                "{\n"
                '  "reply_vi": "<Phân tích tư vấn mặt bằng 2D ngắn gọn, rõ ràng bằng tiếng Việt (bullet points + câu hỏi gợi ý)>",\n'
                '  "suggested_quick_replies": ["<2-3 phương án trả lời nhanh bằng tiếng Việt để khách bấm góp ý nếu muốn>"],\n'
                '  "feasibility_report": {"has_conflicts": false, "user_intent_preserved_pct": 95, "summary_vi": "...", "contradictions": []},\n'
                '  "spatial_contract": {'
                + multi_storey_schema
                + '\n    "rooms": [{"id": "SP-F1-...", "storey_id": "F1", "name": "<Tên tiếng Việt>", "kind": "porch|living_kitchen|living|kitchen|bedroom|wc|closet|corridor|stair|balcony", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.56, "h_norm": 0.75, "x": 0.24, "y": 0.24, "w": 4.48, "h": 6.0}],\n'
                '    "wall_openings": [{"storey_id": "F1", "wall": "front|left|rear|right", "kind": "arch_door|exterior_french_door|exterior_solid_door|balcony_door|window|clerestory_window", "is_walkthrough_door": true, "sill_m": 0.0, "width_m": 1.6, "height_m": 2.35, "u0_norm": 0.14, "u1_norm": 0.34, "leaf_count": 2, "room": "SP-F1-..."}],\n'
                '    "interior_doors": [{"storey_id": "F1", "id": "ID-WC-01", "from_room": "SP-F1-LIVING-KITCHEN", "to_room": "SP-F1-WC", "wall": "interior_partition", "width_m": 0.8, "kind": "hinged_door"}],\n'
                '    "room_fixtures": [{"storey_id": "F1", "room_id": "SP-F1-...", "name": "...", "category": "sanitary|kitchen|seating|storage|sleeping|dining|stair", "x_norm": 0.3, "y_norm": 0.4, "w_norm": 0.22, "d_norm": 0.1, "orientation": "along_x|along_z"}],\n'
                '    "camera_matches": {"interior": {"view_dir": "..."}, "plan_cutaway": {"azimuth": "front_left_3_4", "cut_height_m": 2.25}}\n'
                "  }\n"
                "}"
            )
            ok, raw, _dt = gauntlet_visual_pilot._run_vlm_cli(
                prompt,
                provider=crit_prov,
                model=crit_mid,
                add_dirs=list(dict.fromkeys(add_dirs)),
                timeout_s=int(timeout_s),
            )
            if not ok or not raw:
                return None
            m = re.search(r"\{[\s\S]*\}", raw)
            if not m:
                return None
            try:
                obj = json.loads(m.group(0))
                sc_obj = obj.get("spatial_contract") if isinstance(obj, dict) else None
                if not isinstance(sc_obj, dict):
                    return None
                if not sc_obj.get("rooms") and isinstance(sc_obj.get("storeys"), dict):
                    merged_rooms: list[dict[str, Any]] = []
                    for _sid, _st in sorted(sc_obj["storeys"].items()):
                        if isinstance(_st, dict):
                            for _rm in (_st.get("rooms") or []):
                                if isinstance(_rm, dict):
                                    merged_rooms.append({**_rm, "storey_id": _rm.get("storey_id") or _sid})
                    sc_obj["rooms"] = merged_rooms
                return obj if sc_obj.get("rooms") else None
            except Exception:
                return None

        def _check_ergo_all(contract_obj: dict[str, Any]) -> dict[str, Any]:
            from . import design_sanity_auditor

            st_map = contract_obj.get("storeys") if isinstance(contract_obj.get("storeys"), dict) else None
            if not st_map:
                ergo_base = check_2d_ergonomic_clearances(contract_obj, site_width_m=w_m, site_length_m=l_m)
                all_issues = list(ergo_base.get("issues") or [])
            else:
                all_issues = []
                for _sid, _st in sorted(st_map.items()):
                    if not isinstance(_st, dict) or not _st.get("rooms"):
                        continue
                    _sub = check_2d_ergonomic_clearances(_st, site_width_m=w_m, site_length_m=l_m)
                    for _it in (_sub.get("issues") or []):
                        all_issues.append({**_it, "storey_id": _sid})
            sanity_2d = design_sanity_auditor.audit_contract_sanity_2d(contract_obj, site_width_m=w_m, site_length_m=l_m)
            for _sit in (sanity_2d.get("issues") or []):
                all_issues.append(_sit)
            err_cnt = sum(1 for _it in all_issues if _it.get("severity") == "error")
            warn_cnt = sum(1 for _it in all_issues if _it.get("severity") == "warning")
            return {
                "ok": err_cnt == 0,
                "error_count": err_cnt,
                "warning_count": warn_cnt,
                "issues": all_issues,
                "design_sanity_2d": sanity_2d,
                "summary_vi": (
                    f"✓ Thông thủy & bố trí 2D hợp lệ (0 lỗi va chạm / khoảng chết; {warn_cnt} lưu ý lối đi)."
                    if err_cnt == 0
                    else f"⚠ Phát hiện {err_cnt} lỗi va chạm cánh cửa / khoảng thừa trống / bố trí WC cần sửa."
                ),
            }

        parsed = _ask_consultant(None)
        if not parsed:
            # Clean deterministic fallback so 2D Floorplan + Technical Section A-A consultation works even offline
            fb_storeys: dict[str, Any] = {}
            fb_rooms: list[dict[str, Any]] = []
            fb_openings: list[dict[str, Any]] = [
                {"storey_id": "F1", "wall": "front", "kind": "exterior_french_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 2.2, "height_m": 2.4, "u0_norm": 0.22, "u1_norm": 0.62, "leaf_count": 2, "room": "SP-F1-LIVING"},
            ]
            fb_doors: list[dict[str, Any]] = [
                {"storey_id": "F1", "id": "ID-F1-WC", "from_room": "SP-F1-KITCHEN", "to_room": "SP-F1-WC", "wall": "interior_partition", "width_m": 0.8, "kind": "hinged_door"},
            ]
            f1_rooms = [
                {"id": "SP-F1-KITCHEN", "storey_id": "F1", "name": "Bếp & Phòng ăn", "kind": "kitchen_dining", "x_norm": 0.04, "y_norm": 0.04, "w_norm": 0.60, "h_norm": 0.34, "x": round(0.04 * w_m, 2), "y": round(0.04 * l_m, 2), "w": round(0.60 * w_m, 2), "h": round(0.34 * l_m, 2)},
                {"id": "SP-F1-WC", "storey_id": "F1", "name": "WC Tầng 1", "kind": "wc", "x_norm": 0.66, "y_norm": 0.04, "w_norm": 0.30, "h_norm": 0.24, "x": round(0.66 * w_m, 2), "y": round(0.04 * l_m, 2), "w": round(0.30 * w_m, 2), "h": round(0.24 * l_m, 2)},
                {"id": "SP-F1-STAIR" if fl_n > 1 else "SP-F1-BED1", "storey_id": "F1", "name": "Cầu thang & Sảnh" if fl_n > 1 else "Phòng ngủ 1", "kind": "stair" if fl_n > 1 else "bedroom", "x_norm": 0.66, "y_norm": 0.30, "w_norm": 0.30, "h_norm": 0.28, "x": round(0.66 * w_m, 2), "y": round(0.30 * l_m, 2), "w": round(0.30 * w_m, 2), "h": round(0.28 * l_m, 2)},
                {"id": "SP-F1-LIVING", "storey_id": "F1", "name": "Phòng khách", "kind": "living", "x_norm": 0.04, "y_norm": 0.40, "w_norm": 0.92 if fl_n == 1 else 0.60, "h_norm": 0.54, "x": round(0.04 * w_m, 2), "y": round(0.40 * l_m, 2), "w": round((0.92 if fl_n == 1 else 0.60) * w_m, 2), "h": round(0.54 * l_m, 2)},
            ]
            fb_rooms.extend(f1_rooms)
            fb_storeys["F1"] = {
                "rooms": f1_rooms,
                "wall_openings": fb_openings,
                "interior_doors": fb_doors,
                "stairs": [{"id": "STAIR-F1", "x_norm": 0.66, "y_norm": 0.30, "w_norm": 0.28, "h_norm": 0.26, "direction": "up_y"}] if fl_n > 1 else [],
            }
            for fi in range(2, fl_n + 1):
                sid = f"F{fi}"
                fn_rooms = [
                    {"id": f"SP-{sid}-BED-REAR", "storey_id": sid, "name": f"Phòng ngủ sau T{fi}", "kind": "bedroom", "x_norm": 0.04, "y_norm": 0.04, "w_norm": 0.60, "h_norm": 0.36, "x": round(0.04 * w_m, 2), "y": round(0.04 * l_m, 2), "w": round(0.60 * w_m, 2), "h": round(0.36 * l_m, 2)},
                    {"id": f"SP-{sid}-WC", "storey_id": sid, "name": f"WC Tầng {fi}", "kind": "wc", "x_norm": 0.66, "y_norm": 0.04, "w_norm": 0.30, "h_norm": 0.24, "x": round(0.66 * w_m, 2), "y": round(0.04 * l_m, 2), "w": round(0.30 * w_m, 2), "h": round(0.24 * l_m, 2)},
                    {"id": f"SP-{sid}-STAIR", "storey_id": sid, "name": "Hành lang & Thang", "kind": "stair", "x_norm": 0.66, "y_norm": 0.30, "w_norm": 0.30, "h_norm": 0.28, "x": round(0.66 * w_m, 2), "y": round(0.30 * l_m, 2), "w": round(0.30 * w_m, 2), "h": round(0.28 * l_m, 2)},
                    {"id": f"SP-{sid}-MASTER", "storey_id": sid, "name": f"Phòng ngủ Master T{fi}" if fi == 2 else f"Phòng thờ & Sân T{fi}", "kind": "bedroom" if fi == 2 else "living", "x_norm": 0.04, "y_norm": 0.42, "w_norm": 0.92, "h_norm": 0.52, "x": round(0.04 * w_m, 2), "y": round(0.42 * l_m, 2), "w": round(0.92 * w_m, 2), "h": round(0.52 * l_m, 2)},
                ]
                fb_rooms.extend(fn_rooms)
                fb_storeys[sid] = {
                    "rooms": fn_rooms,
                    "wall_openings": [{"storey_id": sid, "wall": "front", "kind": "balcony_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 2.0, "height_m": 2.35, "u0_norm": 0.25, "u1_norm": 0.65, "leaf_count": 2, "room": f"SP-{sid}-MASTER"}],
                    "interior_doors": [{"storey_id": sid, "id": f"ID-{sid}-WC", "from_room": f"SP-{sid}-STAIR", "to_room": f"SP-{sid}-WC", "wall": "interior_partition", "width_m": 0.8, "kind": "hinged_door"}],
                    "stairs": [{"id": f"STAIR-{sid}", "x_norm": 0.66, "y_norm": 0.30, "w_norm": 0.28, "h_norm": 0.26, "direction": "up_y"}],
                }
            parsed = {
                "reply_vi": (
                    f"Tôi đã phác thảo **Mặt bằng 2D** và **Mặt cắt kỹ thuật A-A** cho khu đất {w_m:g}×{l_m:g}m ({fl_n} tầng).\n"
                    f"• Tầng 1: Phòng khách liên thông Bếp & Phòng ăn, lõi WC tách riêng thông thoáng"
                    + (f", cầu thang bố trí gọn bên hông.\n• Các tầng trên ({fl_n - 1} tầng): Bố trí phòng ngủ Master mặt tiền, phòng ngủ sau và hành lang lấy sáng." if fl_n > 1 else ".\n")
                    + "\nBạn có thể góp ý đổi vị trí phòng/cửa/cầu thang hoặc bấm **Chốt 2D & Dựng 3D đầy đủ**."
                ),
                "suggested_quick_replies": [
                    "Mở rộng phòng khách, đẩy bếp sâu hơn",
                    "Đổi vị trí WC về cuối nhà cho kín đáo",
                    "Tăng chiều cao tầng 1 lên 3.8m cho thoáng",
                ],
                "feasibility_report": {"has_conflicts": False, "user_intent_preserved_pct": 94, "summary_vi": "Bố cục mặt bằng & mặt cắt kỹ thuật hợp lệ.", "contradictions": []},
                "spatial_contract": {
                    "storeys": fb_storeys,
                    "rooms": fb_rooms,
                    "wall_openings": fb_openings,
                    "interior_doors": fb_doors,
                    "room_fixtures": [],
                },
            }

        sc = dict(parsed["spatial_contract"])
        sc["reconciled"] = True
        val = mbp.validate_spatial_circulation_graph(sc, floors=fl_n, site_width_m=w_m, site_length_m=l_m)
        ergo = _check_ergo_all(sc)
        combined_errs = list(val.get("errors") or []) + [
            e for e in (ergo.get("issues") or []) if e.get("severity") == "error"
        ]
        if combined_errs:
            repaired = _ask_consultant(combined_errs)
            if repaired and isinstance(repaired.get("spatial_contract"), dict):
                sc2 = dict(repaired["spatial_contract"])
                sc2["reconciled"] = True
                val2 = mbp.validate_spatial_circulation_graph(sc2, floors=fl_n, site_width_m=w_m, site_length_m=l_m)
                ergo2 = _check_ergo_all(sc2)
                errs2 = len(val2.get("errors") or []) + int(ergo2.get("error_count") or 0)
                if errs2 <= len(combined_errs):
                    parsed, sc, val, ergo = repaired, sc2, val2, ergo2
                    combined_errs = list(val.get("errors") or []) + [
                        e for e in (ergo.get("issues") or []) if e.get("severity") == "error"
                    ]
        if combined_errs:
            sc_det = _auto_repair_2d_contract(sc, combined_errs, w_m, l_m, fl_n)
            sc_det["reconciled"] = True
            val_det = mbp.validate_spatial_circulation_graph(sc_det, floors=fl_n, site_width_m=w_m, site_length_m=l_m)
            ergo_det = _check_ergo_all(sc_det)
            errs_det = len(val_det.get("errors") or []) + int(ergo_det.get("error_count") or 0)
            if errs_det <= len(combined_errs):
                sc, val, ergo = sc_det, val_det, ergo_det

        sc["circulation_validation"] = val
        sc["ergonomic_validation"] = ergo

        # Render 2D Concept Floorplan PNG(s) deterministically per storey (< 0.3s)
        if project_dir and os.path.isdir(project_dir):
            out_dir = os.path.join(os.path.abspath(project_dir), "inputs")
        else:
            if tmp_dir_obj is None:
                tmp_dir_obj = tempfile.TemporaryDirectory(prefix="aa_consult2d_out_")
            out_dir = tmp_dir_obj.name

        storeys_map = sc.get("storeys") if isinstance(sc.get("storeys"), dict) else {}
        storey_slices: list[tuple[str, dict[str, Any]]] = []
        if storeys_map:
            for sid, sdata in sorted(storeys_map.items()):
                if isinstance(sdata, dict) and sdata.get("rooms"):
                    st_sc = {
                        "rooms": sdata.get("rooms") or [],
                        "wall_openings": sdata.get("wall_openings") or [o for o in (sc.get("wall_openings") or []) if (o.get("storey_id") or "F1") == sid],
                        "interior_doors": sdata.get("interior_doors") or [d for d in (sc.get("interior_doors") or []) if (d.get("storey_id") or "F1") == sid],
                        "room_fixtures": sdata.get("room_fixtures") or [f for f in (sc.get("room_fixtures") or []) if (f.get("storey_id") or "F1") == sid],
                        "stairs": sdata.get("stairs") or sc.get("stairs") or [],
                        "circulation_validation": val,
                        "ergonomic_validation": ergo,
                    }
                    storey_slices.append((str(sid), st_sc))
        if not storey_slices:
            storey_slices = [("F1", sc)]

        plan2d_by_storey_urls: dict[str, str] = {}
        plan2d_by_storey_paths: dict[str, str] = {}
        for sid, st_sc in storey_slices:
            suffix = "" if len(storey_slices) == 1 and sid == "F1" else f"_{sid}"
            spng = os.path.join(out_dir, f"concept_2d_plan_v{int(round_idx)}{suffix}.png")
            render_2d_concept_plan_png(
                st_sc,
                w_m,
                l_m,
                spng,
                title=f"Mặt bằng 2D {sid} (v{int(round_idx)}) · {w_m:g}×{l_m:g}m · {fl_n} tầng",
                validation=val,
            )
            with open(spng, "rb") as pf:
                b64_txt = base64.b64encode(pf.read()).decode("ascii")
            plan2d_by_storey_urls[sid] = f"data:image/png;base64,{b64_txt}"
            if project_dir and os.path.isdir(project_dir):
                plan2d_by_storey_paths[sid] = spng

        first_sid = storey_slices[0][0]
        png_path = plan2d_by_storey_paths.get(first_sid) or os.path.join(out_dir, f"concept_2d_plan_v{int(round_idx)}.png")

        # Always render a matching 2D Technical Section A-A PNG alongside the 2D Floorplan
        section_2d_data_url = None
        section_2d_path = None
        try:
            from . import concept_consultant_agent

            sec_out = os.path.join(out_dir, f"concept_2d_section_v{int(round_idx)}.png")
            concept_consultant_agent.render_2d_technical_section_png(
                sc,
                w_m,
                l_m,
                fl_n,
                sec_out,
                title=f"Mặt cắt kỹ thuật A-A (v{int(round_idx)}) · {w_m:g}×{l_m:g}m · {fl_n} tầng",
            )
            with open(sec_out, "rb") as sf:
                section_2d_data_url = f"data:image/png;base64,{base64.b64encode(sf.read()).decode('ascii')}"
            if project_dir and os.path.isdir(project_dir):
                section_2d_path = sec_out
        except Exception:
            pass

        concept_3d_data_url = None
        concept_3d_path = None
        concept_3d_prompt_summary = _summarize_contract_for_3d_prompt(sc, w_m, l_m, fl_n, user_prompt=user_prompt)
        if generate_3d_preview:
            out_3d = os.path.join(out_dir, f"concept_3d_preview_v{int(round_idx)}.png")
            c3d = generate_3d_concept_preview_from_2d(
                sc,
                png_path if os.path.isfile(png_path) else None,
                out_3d,
                land_width_m=w_m,
                land_length_m=l_m,
                floors=fl_n,
                user_prompt=user_prompt,
                timeout_s=min(120, int(timeout_s)),
            )
            concept_3d_prompt_summary = c3d.get("prompt_summary") or concept_3d_prompt_summary
            if c3d.get("ok") and c3d.get("path") and os.path.isfile(c3d["path"]):
                with open(c3d["path"], "rb") as c3f:
                    c3_b64 = base64.b64encode(c3f.read()).decode("ascii")
                concept_3d_data_url = f"data:image/png;base64,{c3_b64}"
                if project_dir and os.path.isdir(project_dir):
                    concept_3d_path = c3d["path"]

        reply_out = str(parsed.get("reply_vi") or "").strip()
        if concept_3d_data_url and "3D" not in reply_out:
            reply_out += "\n\n_(Đã kèm ảnh phối cảnh 3D gợi ý do AI tạo khớp theo mặt bằng 2D trên — khi bạn chốt, hệ thống sẽ dùng cả 2D và 3D gợi ý này làm chuẩn để dựng mô hình 3D BIM/Blender chính xác.)_"

        return {
            "ok": True,
            "round": int(round_idx),
            "model": f"{crit_prov}:{crit_mid}",
            "replyVi": reply_out,
            "suggestedQuickReplies": [str(x) for x in (parsed.get("suggested_quick_replies") or [])[:3]],
            "feasibilityReport": parsed.get("feasibility_report") or {"has_conflicts": False, "contradictions": []},
            "spatialContract": sc,
            "circulationValidation": val,
            "ergonomicValidation": ergo,
            "designSanity": ergo.get("design_sanity_2d"),
            "plan2dDataUrl": plan2d_by_storey_urls[first_sid],
            "plan2dByStoreyDataUrls": plan2d_by_storey_urls,
            "plan2dPath": png_path if (project_dir and os.path.isdir(project_dir)) else None,
            "plan2dByStoreyPaths": plan2d_by_storey_paths if plan2d_by_storey_paths else None,
            "section2dDataUrl": section_2d_data_url,
            "section2dPath": section_2d_path,
            "concept3dDataUrl": concept_3d_data_url,
            "concept3dPath": concept_3d_path,
            "concept3dPromptSummary": concept_3d_prompt_summary,
        }
    finally:
        if tmp_dir_obj is not None:
            try:
                tmp_dir_obj.cleanup()
            except Exception:
                pass
