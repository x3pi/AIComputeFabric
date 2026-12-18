"""3D Render Bridge (`dossier_renders/<sha256>/`) with mandatory crisp Python vector fallback."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics

from ..mep_drawings.iso3d_vector import _draw_iso_box, _iso_project


def spec_render_hash(spec: dict[str, Any]) -> str:
    """Stable short SHA-256 of architectural/structural geometry for render cache lookup."""
    payload = {
        "site": spec.get("site") or {},
        "storeys": spec.get("storeys") or [],
        "walls": spec.get("walls") or [],
        "openings": spec.get("openings") or [],
        "fixtures": spec.get("fixtures") or [],
        "stairs": spec.get("stairs") or [],
        "exterior": spec.get("exterior") or {},
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def _sovereign_fallback_candidates(view_name: str, rev_dir: str) -> list[str]:
    rdir = os.path.join(rev_dir, "sovereign_studio", "renders")
    if view_name in ("persp_45_left", "persp_hero"):
        return [
            os.path.join(rdir, "final_02_angle_34_192spp.png"),
            os.path.join(rdir, "02_angle_34_hero.png"),
            os.path.join(rdir, "01_hero_front.png"),
        ]
    if view_name == "persp_45_right":
        return [
            os.path.join(rdir, "03_aerial_axon.png"),
            os.path.join(rdir, "final_01_hero_front_192spp.png"),
            os.path.join(rdir, "01_hero_front.png"),
        ]
    if view_name.startswith("plan_color_"):
        sid = view_name.replace("plan_color_", "")
        return [
            os.path.join(rdir, f"09_plan_ortho_{sid}.png"),
            os.path.join(rdir, "09_plan_ortho_topdown.png"),
        ]
    if view_name.startswith("iso_3d_"):
        return [os.path.join(rdir, "08_floorplan_cutaway.png")]
    return []


def ensure_project_3d_renders(
    spec: dict[str, Any],
    rev_dir: str | None,
    *,
    allow_blender: bool | None = None,
    force: bool = False,
) -> dict[str, str]:
    """Trigger cached real 3D Blender OPTIX batch rendering unless DOSSIER_FAST_VECTOR_3D=1."""
    if not rev_dir or allow_blender is False:
        return {}
    if os.environ.get("DOSSIER_FAST_VECTOR_3D", "0") == "1":
        return {}
    from .blender_dossier_views import ensure_dossier_3d_renders

    return ensure_dossier_3d_renders(spec, rev_dir, force=force)


def get_or_render_view(
    spec: dict[str, Any],
    view_name: str,
    rev_dir: str | None = None,
    *,
    allow_blender: bool | None = None,
) -> dict[str, Any]:
    """Return cached PNG path if present, else clean vector fallback (`DOSSIER_FAST_VECTOR_3D=1` safe)."""
    h = spec_render_hash(spec)
    fast_vec = os.environ.get("DOSSIER_FAST_VECTOR_3D", "0") == "1"
    if allow_blender is False:
        fast_vec = True

    if rev_dir:
        cached = os.path.join(rev_dir, "dossier_renders", h, f"{view_name}.png")
        if os.path.isfile(cached) and os.path.getsize(cached) > 512:
            return {"mode": "png", "png_path": cached, "view_name": view_name, "cache_hash": h}
        if not fast_vec:
            for cand in _sovereign_fallback_candidates(view_name, rev_dir):
                if os.path.isfile(cand) and os.path.getsize(cand) > 512:
                    return {"mode": "png", "png_path": cand, "view_name": view_name, "cache_hash": h}

    return {"mode": "vector", "png_path": None, "view_name": view_name, "cache_hash": h}


def _draw_wc_cutaway_vector(c, spec: dict[str, Any], wc_space: dict[str, Any] | None, bx: float, by: float, bw: float, bh: float) -> None:
    rect = (wc_space or {}).get("rect_mm") or [0.0, 0.0, 2200.0, 2600.0]
    x0, y0, w, d = [float(v) for v in rect]
    sid = (wc_space or {}).get("storey_id", "F1")
    h_wall = 2400.0
    pts = [(x, y, z) for x in (x0, x0 + w) for y in (y0, y0 + d) for z in (-80.0, h_wall)]
    uvs = [_iso_project(x, y, z) for x, y, z in pts]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 36.0) / max(800.0, u1 - u0), (bh - 36.0) / max(800.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    _draw_iso_box(c, (x0, y0, -80.0), (w, d, 80.0), _proj, "#0284C7", "#E0F2FE", 0.7)
    _draw_iso_box(c, (x0, y0 + d - 120.0, 0.0), (w, 120.0, h_wall), _proj, "#334155", "#F8FAFC", 0.65)
    _draw_iso_box(c, (x0, y0, 0.0), (120.0, d, h_wall), _proj, "#334155", "#F1F5F9", 0.65)

    for fx in spec.get("fixtures") or []:
        if fx.get("storey_id") != sid:
            continue
        px, py = (fx.get("pos_mm") or [0, 0])[:2]
        if x0 - 150.0 <= px <= x0 + w + 150.0 and y0 - 150.0 <= py <= y0 + d + 150.0:
            sku = str(fx.get("sku") or "").upper()
            if "TOILET" in sku:
                _draw_iso_box(c, (px - 190, py - 340, 0.0), (380, 680, 740), _proj, "#1D4ED8", "#FFFFFF", 0.8)
            elif "BASIN" in sku or "LAVABO" in sku:
                _draw_iso_box(c, (px - 280, py - 220, 400.0), (560, 440, 420), _proj, "#0F766E", "#ECFEFF", 0.8)
            elif "SHOWER" in sku:
                _draw_iso_box(c, (px - 420, py - 420, 0.0), (840, 840, 2000.0), _proj, "#0284C7", "#E0F2FE", 0.55)


def _draw_stair_cutaway_vector(c, stair_it: dict[str, Any] | None, bx: float, by: float, bw: float, bh: float, mirror_x: bool = False) -> None:
    rect = (stair_it or {}).get("rect_mm") or [0.0, 0.0, 2400.0, 3800.0]
    w, d = float(rect[2]), float(rect[3])
    n_steps = 11
    h_tot = 3400.0
    step_d = d / n_steps
    step_h = h_tot / n_steps
    pts = [(x, y, z) for x in (0.0, w) for y in (0.0, d) for z in (0.0, h_tot)]
    uvs = [_iso_project((w - x) if mirror_x else x, y, z) for x, y, z in pts]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 30.0) / max(800.0, u1 - u0), (bh - 30.0) / max(800.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        xr = (w - x) if mirror_x else x
        u, v, _ = _iso_project(xr, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    for i in range(n_steps):
        _draw_iso_box(c, (0.0, i * step_d, i * step_h), (w * 0.48, step_d, step_h), _proj, "#0F172A", "#E2E8F0", 0.55)
    c.setStrokeColor(colors.HexColor("#92400E"))
    c.setLineWidth(1.4)
    p0, p1 = _proj(w * 0.46, 0.0, 900.0), _proj(w * 0.46, d, h_tot + 900.0)
    c.line(p0[0], p0[1], p1[0], p1[1])


def _fit_image_rect(ix: float, iy: float, iw: float, ih: float, w_px: float, h_px: float) -> tuple[float, float, float, float]:
    """Match ReportLab drawImage(..., preserveAspectRatio=True, anchor='c') exact rectangle."""
    if w_px <= 0 or h_px <= 0 or iw <= 0 or ih <= 0:
        return ix, iy, iw, ih
    sc = min(iw / float(w_px), ih / float(h_px))
    rw = float(w_px) * sc
    rh = float(h_px) * sc
    return ix + 0.5 * (iw - rw), iy + 0.5 * (ih - rh), rw, rh


def draw_3d_meta_overlay(
    c,
    png_path: str,
    ix: float,
    iy: float,
    iw: float,
    ih: float,
    f_reg: str,
    f_bld: str,
    *,
    compact: bool = False,
) -> None:
    """Render exact 0.0px Blender-projected vector dimensions (mm), room badges, & MEP pipe callouts."""
    if not png_path or not png_path.lower().endswith(".png"):
        return
    meta_path = png_path[:-4] + ".meta.json"
    if not os.path.isfile(meta_path):
        return
    try:
        with open(meta_path, "r", encoding="utf-8") as mf:
            meta = json.load(mf)
    except Exception:
        return
    if not isinstance(meta, dict):
        return

    rx0, ry0, rw, rh = _fit_image_rect(
        ix, iy, iw, ih,
        float(meta.get("width_px") or 1000.0),
        float(meta.get("height_px") or 1000.0),
    )

    def _uv(u: float, v: float) -> tuple[float, float]:
        return rx0 + float(u) * rw, ry0 + float(v) * rh

    kind = str(meta.get("kind") or "")
    c.saveState()

    if kind == "plan_color":
        fp_uv = meta.get("footprint_uv") or [0.1, 0.1, 0.9, 0.9]
        x0, y0 = _uv(fp_uv[0], fp_uv[1])
        x1, y1 = _uv(fp_uv[2], fp_uv[3])
        x_ticks = meta.get("x_ticks") or []
        y_ticks = meta.get("y_ticks") or []

        # Bottom 2-tier X dimension chain (mm)
        yt1 = max(iy + 21.0, y0 - 12.0)
        yt2 = max(iy + 8.0, y0 - 25.0)
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setFillColor(colors.HexColor("#0F172A"))
        if len(x_ticks) >= 2:
            c.setLineWidth(0.45)
            c.line(x0, yt1, x1, yt1)
            for t in x_ticks:
                tx, _ = _uv(t["u"], fp_uv[1])
                c.line(tx, min(y0 - 2.0, yt1 + 6.0), tx, yt1 - 3.0)
                c.line(tx - 2.0, yt1 - 2.0, tx + 2.0, yt1 + 2.0)
            c.setFont(f_reg, 4.7)
            for k in range(len(x_ticks) - 1):
                xa, _ = _uv(x_ticks[k]["u"], fp_uv[1])
                xb, _ = _uv(x_ticks[k + 1]["u"], fp_uv[1])
                dmm = int(round(x_ticks[k + 1]["mm"] - x_ticks[k]["mm"]))
                if xb - xa >= 15.0 and dmm > 0:
                    c.drawCentredString(0.5 * (xa + xb), yt1 + 2.2, str(dmm))
        c.setLineWidth(0.60)
        c.line(x0, yt2, x1, yt2)
        for tx in (x0, x1):
            c.line(tx, yt1 - 2.0, tx, yt2 - 3.0)
            c.line(tx - 2.2, yt2 - 2.2, tx + 2.2, yt2 + 2.2)
        c.setFont(f_bld, 5.4)
        c.drawCentredString(0.5 * (x0 + x1), yt2 + 2.2, f"{int(meta.get('w_mm') or 9000)} mm")

        # Left 2-tier Y dimension chain (mm)
        xt1 = max(ix + 16.0, x0 - 10.0)
        xt2 = max(ix + 6.5, x0 - 21.0)
        if len(y_ticks) >= 2:
            c.setLineWidth(0.45)
            c.line(xt1, y0, xt1, y1)
            for t in y_ticks:
                _, ty = _uv(fp_uv[0], t["v"])
                c.line(min(x0 - 2.0, xt1 + 6.0), ty, xt1 - 3.0, ty)
                c.line(xt1 - 2.0, ty - 2.0, xt1 + 2.0, ty + 2.0)
            c.setFont(f_reg, 4.7)
            for k in range(len(y_ticks) - 1):
                _, ya = _uv(fp_uv[0], y_ticks[k]["v"])
                _, yb = _uv(fp_uv[0], y_ticks[k + 1]["v"])
                dmm = int(round(y_ticks[k + 1]["mm"] - y_ticks[k]["mm"]))
                if yb - ya >= 16.0 and dmm > 0:
                    c.saveState()
                    c.translate(xt1 - 2.5, 0.5 * (ya + yb))
                    c.rotate(90)
                    c.drawCentredString(0.0, 0.0, str(dmm))
                    c.restoreState()
        c.setLineWidth(0.60)
        c.line(xt2, y0, xt2, y1)
        for ty in (y0, y1):
            c.line(xt1 - 2.0, ty, xt2 - 3.0, ty)
            c.line(xt2 - 2.2, ty - 2.2, xt2 + 2.2, ty + 2.2)
        c.saveState()
        c.translate(xt2 - 2.5, 0.5 * (y0 + y1))
        c.rotate(90)
        c.setFont(f_bld, 5.4)
        c.drawCentredString(0.0, 0.0, f"{int(meta.get('d_mm') or 11000)} mm")
        c.restoreState()

        # Subtle axis bubbles on top (A, B...) and right (1, 2...)
        y_ax = min(iy + ih - 7.5, y1 + 11.0)
        for ai, t in enumerate(x_ticks[:6]):
            tx, _ = _uv(t["u"], fp_uv[3])
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.45)
            c.circle(tx, y_ax, 4.3, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.3)
            c.drawCentredString(tx, y_ax - 1.5, chr(ord("A") + ai))
        x_ax = min(ix + iw - 7.5, x1 + 10.0)
        for yi, t in enumerate(y_ticks[:6]):
            _, ty = _uv(fp_uv[2], t["v"])
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.45)
            c.circle(x_ax, ty, 4.3, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.3)
            c.drawCentredString(x_ax, ty - 1.5, str(yi + 1))

        # Room labels + area (m2) + dims (mm)
        for rm in (meta.get("rooms") or []):
            rname = str(rm.get("name") or "")
            if not rname:
                continue
            rsub = f"{float(rm.get('area_m2') or 0):.1f} m² · {int(rm.get('w_mm') or 0)}×{int(rm.get('d_mm') or 0)}"
            rcx, rcy = _uv(rm["u"], rm["v"])
            pw = max(pdfmetrics.stringWidth(rname, f_bld, 4.8), pdfmetrics.stringWidth(rsub, f_reg, 4.2)) + 8.0
            ph = 14.5
            px0 = max(ix + 4.0, min(ix + iw - pw - 4.0, rcx - pw * 0.5))
            py0 = max(iy + 4.0, min(iy + ih - ph - 4.0, rcy - ph * 0.5))
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.88))
            c.setStrokeColor(colors.HexColor("#94A3B8"))
            c.setLineWidth(0.4)
            c.roundRect(px0, py0, pw, ph, 2.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.8)
            c.drawCentredString(px0 + pw * 0.5, py0 + 8.3, rname)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 4.2)
            c.drawCentredString(px0 + pw * 0.5, py0 + 2.6, rsub)

    elif kind in ("mep_callouts", "wc_mep_callouts"):
        legend = meta.get("legend") or []
        leg_h = 0.0
        if legend and not compact:
            leg_w = min(152.0, iw * 0.44)
            leg_h = 15.0 + len(legend) * 10.5
            lx0, ly0 = ix + 5.0, iy + ih - leg_h - 5.0
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.94))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.setLineWidth(0.55)
            c.rect(lx0, ly0, leg_w, leg_h, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.2)
            c.drawString(lx0 + 4.0, ly0 + leg_h - 9.5, "KÝ HIỆU & QUY CÁCH ỐNG (mm)")
            for idx_l, row in enumerate(legend):
                ry = ly0 + leg_h - 19.5 - idx_l * 10.5
                c.setFillColor(colors.HexColor(row[0]))
                c.rect(lx0 + 4.0, ry + 1.0, 11.0, 4.0, fill=1, stroke=0)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, 4.7)
                c.drawString(lx0 + 18.0, ry + 1.2, str(row[1]))
                c.setFillColor(colors.HexColor("#475569"))
                c.setFont(f_reg, 4.5)
                c.drawString(lx0 + 68.0, ry + 1.2, str(row[2]))
        elif meta.get("clear_dims"):
            cd_txt = str(meta["clear_dims"])
            cw_p = min(iw - 10.0, pdfmetrics.stringWidth(cd_txt, f_bld, 5.2) + 10.0)
            leg_h = 16.0
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.92))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.setLineWidth(0.5)
            c.roundRect(ix + 5.0, iy + ih - 17.5, cw_p, 12.5, 2.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.1)
            c.drawString(ix + 9.0, iy + ih - 13.5, cd_txt)

        # Partition callouts into Left (u < 0.46) and Right (u >= 0.46) with monotonic Y spacing
        left_items, right_items = [], []
        for ca in (meta.get("callouts") or []):
            px, py = _uv(ca.get("u", 0.5), ca.get("v", 0.5))
            if ix + 2.0 <= px <= ix + iw - 2.0 and iy + 2.0 <= py <= iy + ih - 2.0:
                entry = {**ca, "px": px, "py": py}
                if float(ca.get("u", 0.5)) < 0.46:
                    left_items.append(entry)
                else:
                    right_items.append(entry)

        f_sz = 4.9 if compact else 5.4
        min_gap = 11.5 if compact else 13.5

        def _layout_side(items: list[dict], y_top_limit: float, y_bot_limit: float):
            items.sort(key=lambda it: -it["py"])
            ys = [min(y_top_limit, max(y_bot_limit, it["py"])) for it in items]
            for i in range(1, len(ys)):
                if ys[i] > ys[i - 1] - min_gap:
                    ys[i] = ys[i - 1] - min_gap
            if ys and ys[-1] < y_bot_limit:
                shift = y_bot_limit - ys[-1]
                ys = [y + shift for y in ys]
                for i in range(len(ys) - 2, -1, -1):
                    if ys[i] < ys[i + 1] + min_gap:
                        ys[i] = ys[i + 1] + min_gap
            for it, ly in zip(items, ys):
                it["ly"] = max(y_bot_limit, min(y_top_limit, ly))

        _layout_side(left_items, iy + ih - leg_h - 14.0, iy + 10.0)
        _layout_side(right_items, iy + ih - 12.0, iy + 10.0)

        for side, items in (("L", left_items), ("R", right_items)):
            for it in items:
                px, py, ly = it["px"], it["py"], it["ly"]
                col_hex = str(it.get("color") or "#0F172A")
                lbl = str(it.get("label") or "")
                tw = pdfmetrics.stringWidth(lbl, f_bld, f_sz)
                pill_w = min(iw * 0.44, tw + 7.0)
                pill_h = f_sz + 4.8
                if side == "L":
                    lx0 = ix + 4.0
                    elbow_x = min(px - 4.0, lx0 + pill_w + 8.0)
                    shelf_x = lx0 + pill_w
                else:
                    lx0 = ix + iw - pill_w - 4.0
                    elbow_x = max(px + 4.0, lx0 - 8.0)
                    shelf_x = lx0

                # Leader line + anchor dot on exact 3D pipe/fixture pixel
                c.setStrokeColor(colors.HexColor(col_hex))
                c.setLineWidth(0.65)
                lp = c.beginPath()
                lp.moveTo(px, py)
                lp.lineTo(elbow_x, ly)
                lp.lineTo(shelf_x, ly)
                c.drawPath(lp, fill=0, stroke=1)
                c.setFillColor(colors.white)
                c.circle(px, py, 2.4, fill=1, stroke=0)
                c.setFillColor(colors.HexColor(col_hex))
                c.circle(px, py, 1.6, fill=1, stroke=0)

                # Pill label
                c.setFillColor(colors.Color(1, 1, 1, alpha=0.92))
                c.setStrokeColor(colors.HexColor(col_hex))
                c.setLineWidth(0.45)
                c.roundRect(lx0, ly - pill_h * 0.5, pill_w, pill_h, 1.8, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, f_sz)
                txt_draw = lbl
                while len(txt_draw) > 4 and pdfmetrics.stringWidth(txt_draw, f_bld, f_sz) > pill_w - 5.0:
                    txt_draw = txt_draw[:-2] + "…"
                c.drawString(lx0 + 3.5, ly - f_sz * 0.36, txt_draw)

        # Compact non-overlapping storey datum key at bottom-left on full MEP views
        datums = meta.get("datums") or []
        if datums and not compact:
            dt_str = "CỐT TẦNG: " + " · ".join(str(d.get("label") or "") for d in datums)
            dw_p = min(iw - 10.0, pdfmetrics.stringWidth(dt_str, f_reg, 4.7) + 8.0)
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.90))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.4)
            c.roundRect(ix + 5.0, iy + 4.0, dw_p, 10.5, 1.5, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 4.7)
            c.drawString(ix + 9.0, iy + 7.2, dt_str)

    c.restoreState()


def draw_view_in_box(
    c,
    spec: dict[str, Any],
    view_name: str,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    f_reg: str,
    f_bld: str,
    *,
    rev_dir: str | None = None,
    wc_space: dict[str, Any] | None = None,
    stair_it: dict[str, Any] | None = None,
    allow_blender: bool | None = None,
) -> str:
    """Draw cached PNG render if available, else crisp vector 3D fallback clipped inside `(bx, by, bw, bh)`."""
    info = get_or_render_view(spec, view_name, rev_dir=rev_dir, allow_blender=allow_blender)
    c.saveState()
    c.setFillColor(colors.white)
    if info["mode"] == "png" and info["png_path"]:
        c.rect(bx, by, bw, bh, fill=1, stroke=0)
        cp = c.beginPath()
        cp.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
        c.clipPath(cp, stroke=0, fill=0)
        c.drawImage(info["png_path"], bx + 3.0, by + 3.0, width=bw - 6.0, height=bh - 6.0, preserveAspectRatio=True, anchor="c")
        draw_3d_meta_overlay(c, info["png_path"], bx + 3.0, by + 3.0, bw - 6.0, bh - 6.0, f_reg, f_bld)
        if view_name.startswith("stair_3d_"):
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.6)
            c.rect(bx, by, bw, bh, fill=0, stroke=1)
        c.restoreState()
        return "png"

    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    cp = c.beginPath()
    cp.rect(bx + 1.5, by + 1.5, bw - 3.0, bh - 3.0)
    c.clipPath(cp, stroke=0, fill=0)

    # Crisp Python vector fallback by view_name
    if view_name.startswith("wc_3d_"):
        _draw_wc_cutaway_vector(c, spec, wc_space, bx, by, bw, bh)
    elif view_name.startswith("stair_3d_"):
        _draw_stair_cutaway_vector(c, stair_it, bx, by, bw, bh, mirror_x=view_name.endswith("cam2"))
    else:
        from .arch_sheets import _draw_iso_building

        explode = 2800.0 if view_name == "exploded_storeys" else 0.0
        mirror = view_name == "persp_45_right"
        sid = view_name.replace("iso_3d_", "") if view_name.startswith("iso_3d_") else None
        _draw_iso_building(
            c, spec, bx, by, bw, bh,
            explode_gap_z=explode, filter_sid=sid, mirror_x=mirror,
            view_name=view_name, f_reg=f_reg, f_bld=f_bld,
        )

    c.restoreState()
    return "vector"


__all__ = ["draw_3d_meta_overlay", "draw_view_in_box", "ensure_project_3d_renders", "get_or_render_view", "spec_render_hash"]
