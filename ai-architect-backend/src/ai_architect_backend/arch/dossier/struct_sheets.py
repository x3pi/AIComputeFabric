"""TCVN 5574:2018 & TCVN 5572:2012 Structural A3 Dossier (`KC-00..KC-NN`, legacy refs `S100..S110`).

Sequential dynamic planner + Groups S0–S3 + unified dispatcher to `struct_details` & `struct_bbs_sheets`.
Maintains strict `Null != 0` legal/contractual firewall and 100% `structural_design_rules.json` governance.
"""
from __future__ import annotations

import copy
import math
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..mep_drawings.canvas_kit import draw_mep_title_block, group_typical_storeys
from ..mep_drawings.iso3d_vector import _iso_project
from ..rebar_bbs import compute_approved_bbs, compute_prelim_rebar_bbs
from ..struct_detailing import (
    compute_structural_detailing,
    load_structural_design_rules,
    parse_rebar_layers,
)
from . import render_bridge as _rb
from . import sheet_kit as _sk
from . import struct_bbs_sheets as _sbbs
from . import struct_details as _sd
from .dossier_standard import derive_project_dossier_profile


# ---------------------------------------------------------------------------
# 1. Canonical Title Block, Spec Coordinate Extraction & Oriented Transforms
# ---------------------------------------------------------------------------
def _draw_struct_tb(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    approved = bool(bbs_info.get("approved"))
    code = str(item.get("code") or "KC-00")
    title = str(item.get("title") or "BẢN VẼ KẾT CẤU")
    scale_str = str(item.get("scale") or "1 : 75")
    sheet_idx = int(item.get("sheet_index") or 1)
    total_sheets = int(item.get("total_sheets") or 1)
    legacy = str(item.get("legacy_alias") or "")

    draw_mep_title_block(
        c,
        spec,
        code,
        title,
        scale_str,
        f_reg,
        f_bld,
        "PHẦN KẾT CẤU (TCVN 5574:2018)",
        std_line=f"TCVN 5574:2018 · TCVN 5572:2012{' · Ref ' + legacy if legacy else ''}",
        rev_note=f"Hồ sơ Kết cấu ({legacy})" if legacy else "Hồ sơ Kết cấu BTCT",
        lead_label="Chủ trì Kết cấu",
        sheet_index=sheet_idx,
        total_sheets=total_sheets,
        approval_status="APPROVED" if approved else "PRELIM",
    )
    if approved:
        banner = f"ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS: {bbs_info.get('approver_name')} — CHỨNG CHỈ {bbs_info.get('approval_id')}"
    else:
        banner = "BẢN VẼ KẾT CẤU SƠ BỘ THEO TCVN 5574:2018 — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT (NULL != 0)"
    _sk.draw_prelim_banner(c, banner, f_bld, approved=approved)


def _extract_axes_mm(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float, float]:
    grids = spec.get("grids") or {}
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5000.0)
    D = float(site.get("depth_mm") or 15500.0)

    def _norm(raw_axes: list[dict[str, Any]], fallback: list[dict[str, Any]]) -> list[dict[str, Any]]:
        src = raw_axes if raw_axes else fallback
        out = []
        for ax in src:
            coord = ax.get("coord_mm")
            if coord is None:
                coord = ax.get("pos_mm")
            out.append({"label": str(ax.get("label") or ""), "coord_mm": float(coord or 0.0)})
        return sorted(out, key=lambda a: a["coord_mm"])

    x_axes = _norm(grids.get("x_axes") or [], [{"label": "A", "coord_mm": 0.0}, {"label": "B", "coord_mm": W}])
    y_axes = _norm(grids.get("y_axes") or [], [{"label": "1", "coord_mm": 0.0}, {"label": "2", "coord_mm": D * 0.5}, {"label": "3", "coord_mm": D}])
    return x_axes, y_axes, W, D


def _extract_footing_box_mm(ft: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """Return `(x0, y0, bw, bl, bh)` using real `rect_mm` (fallback `center_mm` + `size_mm`)."""
    rect = ft.get("rect_mm")
    bh = float(ft.get("thickness_mm") or (ft.get("size_mm") or [1200, 1200, 450])[2] if len(ft.get("size_mm") or []) >= 3 else 450.0)
    if rect and len(rect) >= 4:
        return float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]), bh
    sz = ft.get("size_mm") or [1200.0, 1200.0, 450.0]
    bw, bl = float(sz[0]), float(sz[1])
    cm = ft.get("center_mm") or [bw * 0.5, bl * 0.5]
    return float(cm[0]) - bw * 0.5, float(cm[1]) - bl * 0.5, bw, bl, bh


def _make_oriented_struct_plan_transform(
    W: float,
    D: float,
    vx: float,
    vy: float,
    vw: float,
    vh: float,
    *,
    rotate_ratio: float = 1.35,
    pad_l: float = 72.0,
    pad_r: float = 36.0,
    pad_b: float = 88.0,
    pad_t: float = 34.0,
) -> dict[str, Any]:
    """Map building coordinates `(x_mm, y_mm)` into A3 paper box, auto-rotating long townhouses 90 deg."""
    rotated = D > rotate_ratio * max(1000.0, W)
    span_h_mm = D if rotated else W
    span_v_mm = W if rotated else D
    sc = min(
        max(40.0, vw - pad_l - pad_r) / max(1000.0, span_h_mm),
        max(40.0, vh - pad_b - pad_t) / max(1000.0, span_v_mm),
    )
    draw_w = span_h_mm * sc
    draw_h = span_v_mm * sc
    ox = vx + pad_l + max(0.0, (vw - pad_l - pad_r - draw_w) * 0.5)
    oy = vy + pad_b + max(0.0, (vh - pad_b - pad_t - draw_h) * 0.5)

    def _pt(x_mm: float, y_mm: float) -> tuple[float, float]:
        if rotated:
            return ox + y_mm * sc, oy + x_mm * sc
        return ox + x_mm * sc, oy + y_mm * sc

    def _rect(x0_mm: float, y0_mm: float, bw_mm: float, bl_mm: float) -> tuple[float, float, float, float]:
        if rotated:
            return ox + y0_mm * sc, oy + x0_mm * sc, bl_mm * sc, bw_mm * sc
        return ox + x0_mm * sc, oy + y0_mm * sc, bw_mm * sc, bl_mm * sc

    return {
        "rotated": rotated,
        "sc": sc,
        "ox": ox,
        "oy": oy,
        "draw_w": draw_w,
        "draw_h": draw_h,
        "span_h_mm": span_h_mm,
        "span_v_mm": span_v_mm,
        "W": W,
        "D": D,
        "pt": _pt,
        "rect": _rect,
    }


def _draw_oriented_struct_grid_and_dims(
    c,
    spec: dict[str, Any],
    xform: dict[str, Any],
    f_bld: str,
    f_reg: str,
    placer: _sk.SmartTagPlacer | None = None,
) -> None:
    """Draw grid lines, 4-sided axis bubbles, and 2-tier TCVN dim chains matching orientation."""
    x_axes, y_axes, W, D = _extract_axes_mm(spec)
    ox, oy = xform["ox"], xform["oy"]
    draw_w, draw_h = xform["draw_w"], xform["draw_h"]
    sc = xform["sc"]
    rotated = bool(xform["rotated"])

    h_axes = y_axes if rotated else x_axes
    v_axes = x_axes if rotated else y_axes

    c.saveState()
    c.setStrokeColor(colors.HexColor(_sk.Palette.GRID))
    c.setLineWidth(_sk.PenWeights.GRID_AXIS)
    c.setDash([6, 2, 1, 2], 0)
    for ax in h_axes:
        px = ox + ax["coord_mm"] * sc
        c.line(px, oy - 14.0, px, oy + draw_h + 14.0)
    for ay in v_axes:
        py = oy + ay["coord_mm"] * sc
        c.line(ox - 14.0, py, ox + draw_w + 14.0, py)
    c.setDash()

    # 4-sided circular axis bubbles (placed cleanly outside Tier-1 overall dims at -40pt / text at -48pt)
    r_b = 7.2
    for ax in h_axes:
        px = ox + ax["coord_mm"] * sc
        for by_b in (oy + draw_h + 21.0, oy - 54.0):
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor(_sk.Palette.INK))
            c.setLineWidth(0.7)
            c.circle(px, by_b, r_b, fill=1, stroke=1)
            _sk.draw_centred_text(c, px, by_b - 2.3, ax["label"], f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work")
            if placer is not None:
                placer.register_obstacle(px - r_b, by_b - r_b, px + r_b, by_b + r_b)
    for ay in v_axes:
        py = oy + ay["coord_mm"] * sc
        for bx_b in (ox - 58.0, ox + draw_w + 21.0):
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor(_sk.Palette.INK))
            c.setLineWidth(0.7)
            c.circle(bx_b, py, r_b, fill=1, stroke=1)
            _sk.draw_centred_text(c, bx_b, py - 2.3, ay["label"], f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work")
            if placer is not None:
                placer.register_obstacle(bx_b - r_b, py - r_b, bx_b + r_b, py + r_b)
    c.restoreState()

    _sk.draw_3tier_dims_tcvn(
        c, ox, oy, xform["span_h_mm"], xform["span_v_mm"], sc,
        h_axes, v_axes, f_reg, placer=placer,
    )


def _draw_f1_wall_underlay(c, spec: dict[str, Any], xform: dict[str, Any], storey_id: str) -> None:
    c.saveState()
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.75)
    for w in spec.get("walls") or []:
        if w.get("storey_id") != storey_id:
            continue
        ws, we = w.get("start_mm") or [0, 0], w.get("end_mm") or [0, 0]
        p1, p2 = xform["pt"](float(ws[0]), float(ws[1])), xform["pt"](float(we[0]), float(we[1]))
        c.line(*p1, *p2)
    c.restoreState()


def _shade_hex(hex_str: str, factor: float = 0.86) -> str:
    """Multiply RGB channels of `#RRGGBB` by `factor` for crisp isometric face contrast."""
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return hex_str
    r = max(0, min(255, int(round(int(h[0:2], 16) * factor))))
    g = max(0, min(255, int(round(int(h[2:4], 16) * factor))))
    b = max(0, min(255, int(round(int(h[4:6], 16) * factor))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _make_trimmed_beam_box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    b_mm: float,
    z0_mm: float,
    h_mm: float,
    col_points: list[tuple[float, float, float, float]],
    stroke: str,
    fill_top: str,
    fill_side: str,
) -> tuple[tuple[float, float, float], tuple[float, float, float], str, str, str] | None:
    """Trim a beam/tie-beam AABB cleanly to column faces so boxes are 100% disjoint with zero corner gaps."""
    def _col_span_at(px: float, py: float) -> tuple[float, float] | None:
        for cx, cy, cw, cd in col_points:
            if abs(px - cx) <= max(160.0, cw * 0.75) and abs(py - cy) <= max(160.0, cd * 0.75):
                return cw, cd
        return None

    dx_raw = abs(x2 - x1)
    dy_raw = abs(y2 - y1)
    if dx_raw >= dy_raw:
        xa, ya = (x1, y1) if x1 <= x2 else (x2, y2)
        xb, yb = (x2, y2) if x1 <= x2 else (x1, y1)
        ca = _col_span_at(xa, ya)
        cb = _col_span_at(xb, yb)
        x_start = xa + (ca[0] * 0.5 if ca else -b_mm * 0.5)
        x_end = xb - (cb[0] * 0.5 if cb else -b_mm * 0.5)
        if x_end - x_start <= 8.0:
            return None
        ym = 0.5 * (ya + yb)
        return ((x_start, ym - b_mm * 0.5, z0_mm), (x_end - x_start, b_mm, h_mm), stroke, fill_top, fill_side)

    xa, ya = (x1, y1) if y1 <= y2 else (x2, y2)
    xb, yb = (x2, y2) if y1 <= y2 else (x1, y1)
    ca = _col_span_at(xa, ya)
    cb = _col_span_at(xb, yb)
    y_start = ya + (ca[1] * 0.5 if ca else -b_mm * 0.5)
    y_end = yb - (cb[1] * 0.5 if cb else -b_mm * 0.5)
    if y_end - y_start <= 8.0:
        return None
    xm = 0.5 * (xa + xb)
    return ((xm - b_mm * 0.5, y_start, z0_mm), (b_mm, y_end - y_start, h_mm), stroke, fill_top, fill_side)


def _draw_painter_sorted_boxes(
    c,
    boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], str, str, str]],
    proj_fn,
) -> None:
    """Draw 3D isometric boxes in exact AABB occlusion order with only 3 camera-facing faces."""
    n = len(boxes)
    if n == 0:
        return

    # Precompute corners, 2D screen AABBs, and depth tie-breaker (back-bottom -> front-top)
    meta = []
    for pos, sz, stk, f_top, f_side in boxes:
        x0, y0, z0 = float(pos[0]), float(pos[1]), float(pos[2])
        dx, dy, dz = max(1.0, float(sz[0])), max(1.0, float(sz[1])), max(1.0, float(sz[2]))
        x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
        pts = {
            "b00": proj_fn(x0, y0, z0),
            "b10": proj_fn(x1, y0, z0),
            "b01": proj_fn(x0, y1, z0),
            "t00": proj_fn(x0, y0, z1),
            "t10": proj_fn(x1, y0, z1),
            "t11": proj_fn(x1, y1, z1),
            "t01": proj_fn(x0, y1, z1),
        }
        us = [p[0] for p in pts.values()]
        vs = [p[1] for p in pts.values()]
        depth_key = (x0 + x1) * 0.5 + (y0 + y1) * 0.5 - (z0 + z1) * 0.25
        meta.append((x0, y0, z0, x1, y1, z1, min(us), min(vs), max(us), max(vs), depth_key, pts, stk, f_top, f_side))

    # Build directed occlusion DAG: edge i -> j means box i is behind/below box j -> draw i before j
    adj: list[list[int]] = [[] for _ in range(n)]
    indeg = [0] * n
    eps_mm = 2.0
    for i in range(n):
        ax0, ay0, az0, ax1, ay1, az1, au0, av0, au1, av1, *_ = meta[i]
        for j in range(i + 1, n):
            bx0, by0, bz0, bx1, by1, bz1, bu0, bv0, bu1, bv1, *_ = meta[j]
            if au1 <= bu0 + 0.3 or bu1 <= au0 + 0.3 or av1 <= bv0 + 0.3 or bv1 <= av0 + 0.3:
                continue
            i_behind_j = (ax0 >= bx1 - eps_mm) or (ay0 >= by1 - eps_mm) or (az1 <= bz0 + eps_mm)
            j_behind_i = (bx0 >= ax1 - eps_mm) or (by0 >= ay1 - eps_mm) or (bz1 <= az0 + eps_mm)
            if i_behind_j and not j_behind_i:
                adj[i].append(j)
                indeg[j] += 1
            elif j_behind_i and not i_behind_j:
                adj[j].append(i)
                indeg[i] += 1

    import heapq
    heap: list[tuple[float, int]] = [(-meta[i][10], i) for i in range(n) if indeg[i] == 0]
    heapq.heapify(heap)
    order: list[int] = []
    done = [False] * n
    while len(order) < n:
        if not heap:
            rem = max((i for i in range(n) if not done[i]), key=lambda idx: meta[idx][10])
            heapq.heappush(heap, (-meta[rem][10], rem))
        _, u = heapq.heappop(heap)
        if done[u]:
            continue
        done[u] = True
        order.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0 and not done[v]:
                heapq.heappush(heap, (-meta[v][10], v))

    c.saveState()
    for idx in order:
        *_, pts, stk, f_top, f_side = meta[idx]
        c.setStrokeColor(colors.HexColor(stk))
        c.setLineWidth(0.55)
        f_side_right = _shade_hex(f_side, 0.88)
        # Strictly the 3 front-facing visible faces under (-x, -y, +z) iso camera:
        # front-left (x=x0), front-right (y=y0), and top (z=z1). Never draw hidden back faces!
        for face, fill_hex in (
            (("b00", "b01", "t01", "t00"), f_side),
            (("b00", "b10", "t10", "t00"), f_side_right),
            (("t00", "t10", "t11", "t01"), f_top),
        ):
            p = c.beginPath()
            p.moveTo(*pts[face[0]])
            for k in face[1:]:
                p.lineTo(*pts[k])
            p.close()
            c.setFillColor(colors.HexColor(fill_hex))
            c.drawPath(p, fill=1, stroke=1)
    c.restoreState()


def _draw_beam_card_mini(
    c,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    bw: int,
    bh: int,
    top_str: str,
    bot_str: str,
    stir_str: str,
    f_reg: str,
    f_bld: str,
) -> None:
    clip_r = (x, y, x + w, y + h)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setLineWidth(0.6)
    c.rect(x, y, w, h, fill=1, stroke=1)
    _sk.draw_text(c, x + 6.0, y + h - 12.0, title, f_bld, 5.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_r, max_w=w - 12.0, auto_shrink=True)
    _sd._draw_beam_section_box(
        c, x + 22.0, y + h * 0.44, bw, bh, top_str, bot_str, stir_str,
        f"{bw}×{bh}", f_reg, f_bld, scale_pt_per_mm=0.16, show_flange=False, clip_rect=clip_r,
    )


# ---------------------------------------------------------------------------
# 2. Elevated Structural Floor Mapping & Sequential Sheet Planner (`KC-00..KC-NN`)
# ---------------------------------------------------------------------------
def extract_elevated_structural_levels(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    """Map structural framing & suspended slabs strictly to `SÀN TẦNG 2 ..` + roof slab/ring-beam (never `SÀN TẦNG 1`)."""
    prof = derive_project_dossier_profile(spec)
    storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
    occ = [s for s in storeys if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")]
    roof_sts = [s for s in storeys if s.get("is_roof") or str(s.get("id", "")).upper().startswith("R")]
    roof_slabs = [sl for sl in (spec.get("slabs") or []) if str(sl.get("storey_id", "")).upper().startswith("R")]

    levels: list[dict[str, Any]] = []
    for i in range(1, len(occ)):
        st = occ[i]
        prev_st = occ[i - 1]
        levels.append({
            "label": f"Sàn Tầng {i + 1}",
            "slab_storey_id": str(st.get("id")),
            "beam_storey_id": str(prev_st.get("id")),
            "wall_storey_id": str(st.get("id")),
            "elevation_mm": float(st.get("elevation_mm") or (i * 3400.0)),
            "is_roof": False,
            "has_rc_slab": True,
        })

    if roof_sts or roof_slabs or occ:
        r_sid = str(roof_sts[-1]["id"]) if roof_sts else (str(roof_slabs[0]["storey_id"]) if roof_slabs else "ROOF")
        top_occ_elev = float(occ[-1].get("elevation_mm") or 0.0) + float(occ[-1].get("height_mm") or 3600.0) if occ else 3600.0
        r_elev = float(roof_sts[-1].get("elevation_mm") or top_occ_elev) if roof_sts else top_occ_elev
        top_occ_sid = str(occ[-1].get("id")) if occ else "F1"
        has_rc_rf = bool(prof["has_rc_roof_slab"])
        levels.append({
            "label": "Sàn Tầng Mái" if has_rc_rf else "Dầm Giằng Đỉnh Tường & Thu Hồi Mái",
            "slab_storey_id": r_sid,
            "beam_storey_id": top_occ_sid,
            "wall_storey_id": r_sid,
            "elevation_mm": r_elev,
            "is_roof": True,
            "has_rc_slab": has_rc_rf,
        })

    if mode == "compact" and len(levels) > 2:
        levels = [levels[0], levels[-1]]
    return levels


def plan_struct_sheets(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    """Build dynamic sequential sheet plan `KC-00 .. KC-NN` driven 100% by `spec` entities."""
    work_spec = spec if spec.get("structural_detailing") else compute_structural_detailing(copy.deepcopy(spec))
    prof = derive_project_dossier_profile(work_spec)
    sdet = work_spec.get("structural_detailing") or {}
    prelim_bbs = work_spec.get("prelim_rebar_bbs") or compute_prelim_rebar_bbs(work_spec)
    bbs_info = compute_approved_bbs(work_spec)
    rules = load_structural_design_rules(work_spec)
    beams_per_pg = max(2, min(4, int((rules.get("layout_rules") or {}).get("beams_per_detail_sheet") or 3)))

    is_pile = prof["foundation_type"] == "pile"
    found_plan_title = (
        "MẶT BẰNG ĐỊNH VỊ MÓNG CỌC (ĐÀI CỌC), TIM CỌC & ĐÀ KIỀNG"
        if is_pile
        else "MẶT BẰNG ĐỊNH VỊ MÓNG, CỔ CỘT & ĐÀ KIỀNG"
    )
    items: list[dict[str, Any]] = [
        {"title": "BÌA - DANH MỤC BẢN VẼ KẾT CẤU", "group": "S0", "kind": "COVER_TOC", "scale": "Không TL", "legacy_alias": "S100"},
        {"title": "GHI CHÚ CHUNG PHẦN KẾT CẤU (10 MỤC TCVN)", "group": "S0", "kind": "GENERAL_NOTES", "scale": "Không TL"},
        {"title": "BẢNG TRA NEO NỐI, TẢI TRỌNG & 4 SƠ ĐỒ NÚT CHUẨN", "group": "S0", "kind": "GUIDE_TABLES", "scale": "Không TL"},
        {"title": "PHỐI CẢNH 3D HỆ KHUNG BTCT TOÀN NHÀ", "group": "S0", "kind": "FRAME_3D", "scale": "Trục đo"},
        {"title": found_plan_title, "group": "S1", "kind": "FOUND_PLAN", "scale": "1 : 75", "legacy_alias": "S101"},
        {"title": "THẺ MẶT CẮT NGANG ĐÀ KIỀNG ĐIỂN HÌNH", "group": "S1", "kind": "TIE_BEAM_SECS", "scale": "1 : 10"},
        {"title": "PHỐI CẢNH 3D HỆ MÓNG - CỔ CỘT - ĐÀ KIỀNG", "group": "S1", "kind": "FOUND_3D", "scale": "Trục đo"},
    ]

    # S1: Footing / Pile-cap detail sheets & 3D rebar cage sheets (2 groups/sheet)
    f_details = sdet.get("footing_details") or []
    fdn_noun = "ĐÀI CỌC" if is_pile else "MÓNG"
    for i in range(0, max(1, len(f_details)), 2):
        chunk = f_details[i : i + 2]
        mks = ", ".join(f["mark"] for f in chunk) or "M1"
        items.append({
            "title": f"CHI TIẾT {fdn_noun} {mks} (MẶT BẰNG, MẶT CẮT 1-1)",
            "group": "S1",
            "kind": "FOOTING_DETAIL",
            "footings": chunk,
            "scale": "1 : 25",
            "legacy_alias": "S102" if i == 0 else "",
        })
    for i in range(0, max(1, len(f_details)), 2):
        chunk = f_details[i : i + 2]
        mks = ", ".join(f["mark"] for f in chunk) or "M1"
        items.append({
            "title": f"PHỐI CẢNH 3D LỒNG THÉP {fdn_noun} {mks}",
            "group": "S1",
            "kind": "FOOTING_REBAR_3D",
            "footings": chunk,
            "scale": "Trục đo",
        })
    if sdet.get("strip_wall_footings"):
        items.append({
            "title": "CHI TIẾT MÓNG XÂY / ĐÁ HỘC DƯỚI TƯỜNG TẦNG 1",
            "group": "S1",
            "kind": "STRIP_WALL_FOOTING",
            "scale": "1 : 20 / 1 : 25",
        })

    # S2: Columns
    cols_det = sdet.get("column_details") or []
    items.append({"title": "MẶT BẰNG ĐỊNH VỊ CỘT & BẢNG TIẾT DIỆN CỘT", "group": "S2", "kind": "COL_PLAN", "scale": "1 : 75"})
    items.append({"title": "MA TRẬN MẶT CẮT NGANG CỘT QUA CÁC TẦNG", "group": "S2", "kind": "COL_SEC_MATRIX", "scale": "1 : 10"})
    for i in range(0, max(1, len(cols_det)), 3):
        chunk = cols_det[i : i + 3]
        mks = ", ".join(c["mark"] for c in chunk) or "C1"
        items.append({
            "title": f"CHI TIẾT KHAI TRIỂN DỌC CỘT {mks} XUYÊN CÁC TẦNG",
            "group": "S2",
            "kind": "COL_ELEV",
            "columns": chunk,
            "scale": "1 : 50 / 1 : 20",
            "legacy_alias": "S106" if i == 0 else "",
        })

    # S3: Elevated floor framing + 2-layer slab rebar (only emit FLOOR_SLAB_REBAR for levels with a real RC slab!)
    levels = extract_elevated_structural_levels(work_spec, mode=mode)
    s108_assigned = False
    for li, lv in enumerate(levels):
        lbl_u = lv["label"].upper()
        has_sl = bool(lv.get("has_rc_slab", True))
        fr_title = f"MẶT BẰNG KẾT CẤU DẦM - {lbl_u}" if has_sl else f"MẶT BẰNG KẾT CẤU {lbl_u}"
        items.append({
            "title": fr_title,
            "group": "S3",
            "kind": "FLOOR_FRAMING",
            "level": lv,
            "scale": "1 : 75",
            "legacy_alias": f"S{103 + min(2, li)}",
        })
        if has_sl:
            items.append({
                "title": f"MẶT BẰNG BỐ TRÍ THÉP {lbl_u} (2 LỚP & GIA CƯỜNG TƯỜNG)",
                "group": "S3",
                "kind": "FLOOR_SLAB_REBAR",
                "level": lv,
                "scale": "1 : 75",
                "legacy_alias": "S108" if not s108_assigned else "",
            })
            s108_assigned = True
    sec_cards_title = (
        "THẺ THỐNG KÊ MẶT CẮT NGANG DẦM & SÀN ÂM / BAN CÔNG"
        if prof["has_any_suspended_rc_slab"]
        else "THẺ THỐNG KÊ MẶT CẮT NGANG DẦM GIẰNG & CẤU TẠO NỀN"
    )
    items.append({
        "title": sec_cards_title,
        "group": "S3",
        "kind": "BEAM_SLAB_SEC_CARDS",
        "scale": "1 : 10 / 1 : 15",
    })

    # S4: Beams (3/sheet)
    bm_det = sdet.get("beam_details") or []
    for i in range(0, max(1, len(bm_det)), beams_per_pg):
        chunk = bm_det[i : i + beams_per_pg]
        mks = ", ".join(b["mark"] for b in chunk) or "D1"
        items.append({
            "title": f"KHAI TRIỂN DẦM DỌC & MẶT CẮT GỐI/NHỊP ({mks})",
            "group": "S4",
            "kind": "BEAM_DETAIL",
            "beams": chunk,
            "scale": "1 : 25 / 1 : 10",
            "legacy_alias": "S107" if i == 0 else "",
        })

    # S5: Strictly Entity-Driven Details (zero fake stairs, zero fake cantilevers, zero fake RC septic!)
    if prof["has_cantilever"]:
        items.append({"title": "CHI TIẾT THÉP SÀN CÔNG XÔN / BAN CÔNG / Ô VĂNG", "group": "S5", "kind": "CANTILEVER_DETAIL", "scale": "1 : 10"})
    if prof["has_stairs"]:
        items.append({"title": "KẾT CẤU CẦU THANG BTCT (MC A-A, B-B & 3 NÚT PHÓNG TO)", "group": "S5", "kind": "STAIR_SECTIONS", "scale": "1 : 30 / 1 : 10", "legacy_alias": "S109"})
        items.append({"title": "MẶT BẰNG KẾT CẤU CẦU THANG BỘ & THUYẾT MINH", "group": "S5", "kind": "STAIR_PLAN", "scale": "1 : 20"})
    items.append({"title": "CHI TIẾT LANH TÔ - BỔ TRỤ - GIẰNG TƯỜNG XÂY", "group": "S5", "kind": "LINTEL_STIFFENER", "scale": "1 : 10 / 1 : 20"})
    if prof["has_rc_septic"]:
        items.append({"title": "KẾT CẤU BỂ TỰ HOẠI 3 NGĂN BTCT", "group": "S5", "kind": "SEPTIC_RC", "scale": "1 : 20 / 1 : 25"})

    rf = sdet.get("roof_struct_detail") or {}
    if rf.get("is_steel_framed_roof"):
        items.append({"title": "MẶT BẰNG KÈO - XÀ GỒ THÉP HỘP MÁI & KIỂM TRA TCVN 5575", "group": "S5", "kind": "ROOF_STEEL_PLAN", "scale": "1 : 70"})
        items.append({"title": "MẶT CẮT DỌC KÈO MÁI & CHI TIẾT BẢN MÃ - XÀ GỒ", "group": "S5", "kind": "ROOF_STEEL_DETAILS", "scale": "1 : 50 / 1 : 5"})
    else:
        items.append({"title": "CHI TIẾT KẾT CẤU MÁI BẰNG BTCT, SÊ NÔ & BỆ BỒN NƯỚC", "group": "S5", "kind": "ROOF_FLAT_RC", "scale": "1 : 15 / 1 : 20"})

    # S6: 2-Column BBS Pages & Final 4-Zone Summary Dashboard
    bbs_pages = _sbbs.paginate_bbs_into_2col_pages(work_spec, bbs_info, prelim_bbs)
    for pi, pg_data in enumerate(bbs_pages):
        items.append({
            "title": f"BẢNG THỐNG KÊ CỐT THÉP TCVN 5572:2012 (TỜ {pi + 1}/{len(bbs_pages)})",
            "group": "S6",
            "kind": "BBS_PAGE",
            "left_items": pg_data["left_items"],
            "right_items": pg_data["right_items"],
            "scale": "Bảng TK",
            "legacy_alias": "S110" if pi == 0 else "",
        })
    items.append({"title": "TỔNG HỢP BÊ TÔNG & MA TRẬN CỐT THÉP TOÀN NHÀ", "group": "S6", "kind": "SUMMARY_DASHBOARD", "scale": "Dashboard"})

    total = len(items)
    for idx, it in enumerate(items):
        it["code"] = f"KC-{idx:02d}"
        it["sheet_index"] = idx + 1
        it["total_sheets"] = total
    return items


# ---------------------------------------------------------------------------
# 3. Group S0 Renderers (`KC-00..KC-03`)
# ---------------------------------------------------------------------------
def _render_frame_3d_vector_in_box(
    c,
    spec: dict[str, Any],
    bx: float,
    by: float,
    bw: float,
    bh: float,
) -> None:
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5000.0), float(site.get("depth_mm") or 15500.0)
    storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
    st_z = {s["id"]: float(s.get("elevation_mm") or 0.0) for s in storeys}
    st_h = {s["id"]: float(s.get("height_mm") or 3400.0) for s in storeys}
    max_z = max([st_z[k] + st_h[k] for k in st_z] + [10000.0])

    pts_s = [(x, y, z) for x in (-150.0, W + 150.0) for y in (-150.0, D + 150.0) for z in (-1250.0, max_z + 400.0)]
    uvs = [_iso_project(x, y, z) for x, y, z in pts_s]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 44.0) / max(1000.0, u1 - u0), (bh - 44.0) / max(1000.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    sdet = spec.get("structural_detailing") or compute_structural_detailing(copy.deepcopy(spec)).get("structural_detailing") or {}

    c.saveState()
    cp = c.beginPath()
    cp.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
    c.clipPath(cp, stroke=0, fill=0)

    # Layer 0 + 1: Footings + Pedestals (cổ cột) + Disjoint Trimmed Ground Tie Beams
    occ_storeys = [s for s in storeys if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")]
    base_sid = str(occ_storeys[0]["id"]) if occ_storeys else "F1"
    f1_cols = [cl for cl in (spec.get("columns") or []) if cl.get("storey_id") == base_sid]
    col_by_id = {cl["id"]: cl for cl in (spec.get("columns") or [])}
    f1_col_pts = [
        (
            float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[0]),
            float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[1]),
            float((cl.get("size_mm") or [200, 300])[0]),
            float((cl.get("size_mm") or [200, 300])[1]),
        )
        for cl in f1_cols
    ]

    found_boxes = []
    pedestal_done: set[tuple[int, int]] = set()
    for ft in spec.get("footings") or []:
        fx0, fy0, fw, fl, fh = _extract_footing_box_mm(ft)
        found_boxes.append(((fx0, fy0, -fh - 450.0), (fw, fl, fh), "#334155", "#CBD5E1", "#94A3B8"))
        cid = str(ft.get("id") or "")[4:]
        if cid in col_by_id:
            cl = col_by_id[cid]
            cc = cl.get("center_mm") or cl.get("pos_mm") or [fx0 + fw * 0.5, fy0 + fl * 0.5]
            csz = cl.get("size_mm") or [200, 300]
            cx_m, cy_m, cw_m, cd_m = float(cc[0]), float(cc[1]), float(csz[0]), float(csz[1])
        else:
            cx_m, cy_m, cw_m, cd_m = fx0 + fw * 0.5, fy0 + fl * 0.5, 200.0, 300.0
        found_boxes.append(((cx_m - cw_m * 0.5, cy_m - cd_m * 0.5, -450.0), (cw_m, cd_m, 450.0), "#991B1B", "#FCA5A5", "#EF4444"))
        pedestal_done.add((int(round(cx_m)), int(round(cy_m))))
    for cx_m, cy_m, cw_m, cd_m in f1_col_pts:
        if (int(round(cx_m)), int(round(cy_m))) not in pedestal_done:
            found_boxes.append(((cx_m - cw_m * 0.5, cy_m - cd_m * 0.5, -450.0), (cw_m, cd_m, 450.0), "#991B1B", "#FCA5A5", "#EF4444"))
    for bm in sdet.get("tie_beam_details") or []:
        for seg in bm.get("segments") or []:
            x1, y1 = float(seg["start_mm"][0]), float(seg["start_mm"][1])
            x2, y2 = float(seg["end_mm"][0]), float(seg["end_mm"][1])
            tbw, tbh = float(bm.get("b_mm") or 200.0), float(bm.get("h_mm") or 400.0)
            box = _make_trimmed_beam_box(x1, y1, x2, y2, tbw, -tbh, tbh, f1_col_pts, "#1E3A8A", "#93C5FD", "#60A5FA")
            if box is not None:
                found_boxes.append(box)
    _draw_painter_sorted_boxes(c, found_boxes, _proj)

    def _draw_slab(sl: dict[str, Any], zf: float) -> None:
        x0, y0, sw, sd = [float(v) for v in (sl.get("rect_mm") or [0, 0, W, D])]
        pts = [_proj(x0, y0, zf), _proj(x0 + sw, y0, zf), _proj(x0 + sw, y0 + sd, zf), _proj(x0, y0 + sd, zf)]
        p = c.beginPath()
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
        p.close()
        c.setFillColor(colors.Color(0.85, 0.92, 1.0, alpha=0.35))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.7)
        c.drawPath(p, fill=1, stroke=1)
        for vr in sl.get("void_rects_mm") or []:
            vx0, vy0, vw_v, vd_v = [float(v) for v in vr[:4]]
            vp = [_proj(vx0, vy0, zf), _proj(vx0 + vw_v, vy0, zf), _proj(vx0 + vw_v, vy0 + vd_v, zf), _proj(vx0, vy0 + vd_v, zf)]
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.line(*vp[0], *vp[2]); c.line(*vp[1], *vp[3])

    elev_slabs = [
        sl for sl in (spec.get("slabs") or [])
        if sl.get("elevated") is not False
        and (derive_project_dossier_profile(spec)["has_rc_roof_slab"] or not str(sl.get("storey_id", "")).upper().startswith("R"))
    ]
    drawn_slabs: set[int] = set()

    # Layer 2..K: Strictly ascending per occupied storey (Columns + Trimmed Ceiling Beams -> Stairs -> Slab Above)
    for st in occ_storeys:
        sid = str(st.get("id") or "")
        z0 = float(st.get("elevation_mm") or 0.0)
        sh = float(st.get("height_mm") or 3400.0)
        z1 = z0 + sh
        st_cols = [cl for cl in (spec.get("columns") or []) if cl.get("storey_id") == sid]
        st_col_pts = [
            (
                float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[0]),
                float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[1]),
                float((cl.get("size_mm") or [220, 220])[0]),
                float((cl.get("size_mm") or [220, 220])[1]),
            )
            for cl in st_cols
        ]
        st_boxes = []
        for cl in st_cols:
            cx, cy = (cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[:2]
            cw, cd = [float(v) for v in (cl.get("size_mm") or [220, 220])[:2]]
            st_boxes.append(((cx - cw * 0.5, cy - cd * 0.5, z0), (cw, cd, sh), "#991B1B", "#FCA5A5", "#EF4444"))
        for bm in spec.get("beams") or []:
            if bm.get("storey_id") != sid:
                continue
            s_p, e_p = bm.get("start_mm") or [0, 0], bm.get("end_mm") or [0, 0]
            sz = bm.get("size_mm") or [200, 350]
            bw_m, bh_m = float(sz[0]), float(sz[1])
            box = _make_trimmed_beam_box(
                float(s_p[0]), float(s_p[1]), float(e_p[0]), float(e_p[1]),
                bw_m, z1 - bh_m, bh_m, st_col_pts, "#1E40AF", "#BFDBFE", "#93C5FD",
            )
            if box is not None:
                st_boxes.append(box)
        _draw_painter_sorted_boxes(c, st_boxes, _proj)

        c.setStrokeColor(colors.HexColor("#0F766E"))
        c.setLineWidth(1.3)
        for st_it in spec.get("stairs") or []:
            if str(st_it.get("storey_id") or "F1") != sid:
                continue
            sr = st_it.get("rect_mm") or [3100, 6000, 1700, 5200]
            q0 = _proj(float(sr[0]) + float(sr[2]) * 0.25, float(sr[1]) + 400.0, z0)
            q1 = _proj(float(sr[0]) + float(sr[2]) * 0.25, float(sr[1]) + float(sr[3]) - 400.0, z1)
            c.line(*q0, *q1)

        for idx_s, sl in enumerate(elev_slabs):
            if idx_s in drawn_slabs:
                continue
            zf = st_z.get(sl.get("storey_id", ""), max_z)
            if abs(zf - z1) <= 80.0:
                _draw_slab(sl, zf)
                drawn_slabs.add(idx_s)

    for idx_s, sl in enumerate(elev_slabs):
        if idx_s not in drawn_slabs:
            _draw_slab(sl, st_z.get(sl.get("storey_id", ""), max_z))
    c.restoreState()


def _render_kc00_cover_toc(c, spec: dict[str, Any], sdet: dict[str, Any], plan: list[dict[str, Any]], f_reg: str, f_bld: str) -> None:
    y_top = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lx, lw = _sk.WORK_X0, 345.0
    rx, rw = lx + lw + 12.0, _sk.WORK_X1 - (lx + lw + 12.0)
    clip_l = (lx, bot_y, lx + lw, y_top)

    # Left column: Big Title + Specs + Miniature 3D Frame Thumbnail + Legal Status
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(lx, y_top - 48.0, lw, 48.0, fill=1, stroke=0)
    _sk.draw_text(c, lx + 12.0, y_top - 22.0, "PHẦN KẾT CẤU", f_bld, 15.0, color_hex="#FFFFFF", region="work", clip_rect=clip_l)
    _sk.draw_text(c, lx + 12.0, y_top - 38.0, f"HỒ SƠ BẢN VẼ THI CÔNG · TỔNG SỐ {len(plan)} TỜ (KC-00..KC-{len(plan)-1:02d})", f_reg, 6.3, color_hex="#FDE68A", region="work", clip_rect=clip_l, max_w=lw - 24.0, auto_shrink=True)

    info_y = y_top - 66.0
    info_lines = [
        f"• Công trình: {spec.get('name', 'Nhà ở gia đình')}",
        f"• Vật liệu BT: {sdet.get('concrete_grade', 'B25')} | Lót móng: B10 (d=100mm)",
        f"• Cốt thép: {sdet.get('steel_grade', 'CB400-V')} (Rs={sdet.get('rs_mpa', 350)} MPa) | Đai: {sdet.get('stirrup_grade', 'CB240-T')}",
        f"• Cường độ đất nền giả định: R_tc = {sdet.get('soil_allowable_kPa', 150)} kPa",
        f"• Quy chuẩn: {sdet.get('rules_source', 'TCVN 5574:2018, TCVN 5572:2012')}",
    ]
    for li, ltxt in enumerate(info_lines):
        _sk.draw_text(c, lx + 4.0, info_y - li * 16.0, ltxt, f_reg, 5.9, region="work", clip_rect=clip_l, max_w=lw - 8.0, auto_shrink=True)

    # 3D Frame Thumbnail
    th_y0, th_h = bot_y + 72.0, (info_y - len(info_lines) * 16.0 - 12.0) - (bot_y + 72.0)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(lx, th_y0, lw, th_h, fill=1, stroke=1)
    _render_frame_3d_vector_in_box(c, spec, lx + 2.0, th_y0 + 18.0, lw - 4.0, th_h - 22.0)
    _sk.draw_centred_text(c, lx + lw * 0.5, th_y0 + 6.0, "MÔ HÌNH KHUNG BTCT KHÔNG GIAN 3D", f_bld, 5.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)

    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.rect(lx, bot_y, lw, 62.0, fill=1, stroke=1)
    _sk.draw_text(c, lx + 8.0, bot_y + 46.0, "KIỂM SOÁT HỒ SƠ & RANH GIỚI NULL != 0:", f_bld, 6.0, color_hex="#991B1B", region="work", clip_rect=clip_l)
    _sk.draw_text(c, lx + 8.0, bot_y + 30.0, "Thép sơ bộ chỉ phục vụ thẩm tra. Khối lượng thép hợp đồng giữ Null", f_reg, 5.5, region="work", clip_rect=clip_l, max_w=lw - 16.0, auto_shrink=True)
    _sk.draw_text(c, lx + 8.0, bot_y + 16.0, "cho tới khi Kỹ sư Kết cấu có CCHN thẩm tra & ký duyệt BBS.", f_reg, 5.5, region="work", clip_rect=clip_l, max_w=lw - 16.0, auto_shrink=True)

    # Right column: 2-Column TOC listing EVERY sheet KC-00..KC-NN
    _sk.draw_text(c, rx, y_top - 10.0, "DANH MỤC BẢN VẼ KẾT CẤU CHI TIẾT (ĐẦY ĐỦ TỪNG TỜ KC-00 .. KC-NN)", f_bld, 7.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work", max_w=rw, auto_shrink=True)
    col_w2 = (rw - 10.0) * 0.5
    mid_idx = math.ceil(len(plan) / 2.0)
    for ci, chunk in enumerate((plan[:mid_idx], plan[mid_idx:])):
        if not chunk:
            continue
        cx = rx + ci * (col_w2 + 10.0)
        tbl = _sk.VectorTable(
            [
                _sk.TableColumn("Mã tờ", 44.0, "center"),
                _sk.TableColumn("Tên bản vẽ kết cấu", col_w2 - 86.0, "left"),
                _sk.TableColumn("Tỉ lệ", 42.0, "center"),
            ],
            font_reg=f_reg, font_bld=f_bld, font_size=5.1, row_pad_y=1.6, max_lines_per_cell=1, min_row_h=11.5,
        )
        rows = [{"cells": [it["code"], it["title"], it["scale"]]} for it in chunk]
        tbl.draw_rows_fit(c, cx, y_top - 22.0, bot_y, rows)


def _render_kc01_general_notes(c, spec: dict[str, Any], sdet: dict[str, Any], bbs_info: dict[str, Any], f_reg: str, f_bld: str) -> None:
    del spec
    rules = load_structural_design_rules()
    cov = rules.get("cover_mm_tcvn5574_table19") or {}
    y_top = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    col_w = (_sk.WORK_W - 14.0) * 0.5

    sections_10 = [
        ("1. TIÊU CHUẨN THIẾT KẾ ÁP DỤNG", [
            "• TCVN 5574:2018 — Kết cấu bê tông và bê tông cốt thép. Tiêu chuẩn thiết kế.",
            "• TCVN 2737:2023 — Tải trọng và tác động. TCVN 9386:2012 — Thiết kế chịu động đất.",
            "• TCVN 5572:2012 — Hệ thống tài liệu thiết kế kết cấu BTCT. TCVN 4453:1995 — Thi công & nghiệm thu.",
        ]),
        ("2. VẬT LIỆU KẾT CẤU CHÍNH", [
            f"• Bê tông kết cấu chính (Móng, Cột, Dầm, Sàn, Thang): {sdet.get('concrete_grade', 'B25')}, độ sụt 12±2cm.",
            "• Bê tông lót móng, lót nền tầng 1, giằng tường phụ: B10 (M150) đá 1×2 dày 100mm.",
            f"• Cốt thép chịu lực (Ø>=10): {sdet.get('steel_grade', 'CB400-V')}; thép đai/cấu tạo (Ø<10): {sdet.get('stirrup_grade', 'CB240-T')}.",
        ]),
        ("3. TẢI TRỌNG & TỔ HỢP THIẾT KẾ", [
            "• Sàn phòng ở: tĩnh tải g_tc = 5.00 kN/m², hoạt tải p_tc = 1.50 kN/m² (TCVN 2737:2023).",
            "• Ban công/lô gia: p_tc = 2.00 kN/m²; Cầu thang/hành lang: p_tc = 3.00 kN/m²; Mái không sử dụng: 0.75 kN/m².",
        ]),
        ("4. NỀN MÓNG & CÔNG TÁC ĐẤT", [
            f"• Cường độ đất nền giả định sơ bộ: R_tc = {sdet.get('soil_allowable_kPa', 150)} kPa (cần đối chiếu hố đào thực tế).",
            "• Hố móng phải được vét sạch bùn nhão, đầm chặt nền đạt K >= 0.90 trước khi đổ BT lót B10.",
        ]),
        ("5. LỚP BÊ TÔNG BẢO VỆ CỐT THÉP (TCVN 5574 BẢNG 19)", [
            f"• Bản sàn & cầu thang trong nhà: c0 = {cov.get('slab_indoor', 20)}mm; Sàn công xôn/ban công: {cov.get('cantilever_canopy_balcony', 30)}mm.",
            f"• Dầm, cột, lanh tô: {cov.get('beam_column_lintel', 25)}mm; Đà kiềng ngầm: {cov.get('tie_beam_in_ground', 40)}mm; Móng có lót: {cov.get('footing_with_lean_concrete', 40)}mm.",
        ]),
        ("6. QUY ĐỊNH NEO & NỐI CHỒNG CỐT THÉP", [
            "• Không nối cốt thép tại vùng có nội lực lớn nhất. Không nối quá 50% số thanh trên cùng một mặt cắt.",
            "• Khoảng cách giữa 2 mối nối so le >= 1.3 × L_lap. Chiều dài neo/nối tra chi tiết tại tờ KC-02.",
        ]),
        ("7. QUY ĐỊNH CỐT ĐAI & VÙNG TĂNG CƯỜNG", [
            "• Toàn bộ cốt đai kín phải uốn móc 135°, đoạn thẳng sau móc >= max(10d, 75mm) và đặt so le.",
            "• Đầu dầm đoạn L/4 và đầu/chân cột đoạn H/6 bố trí đai dày a100; đoạn giữa dầm/cột a150–a200.",
        ]),
        ("8. SÀN, CẦU THANG, LANH TÔ & TƯỜNG XÂY", [
            "• Đặt con kê bê tông mác cao (M300) bước <= 800–1000mm để giữ đúng chiều cao thép mũ sàn lớp trên.",
            "• Góc lõm bản thang – chiếu nghỉ BẮT BUỘC đặt chéo thép >= 30d; cấm uốn liền gây bung lớp bảo vệ.",
            "• Dưới tường xây trên sàn không có dầm: đặt thép gia cường 2Ø12 (tường 200) / 1Ø12 (tường 100).",
        ]),
        ("9. THI CÔNG, BẢO DƯỠNG & THÁO VÁN KHUÔN (TCVN 4453:1995)", [
            "• Bảo dưỡng ẩm liên tục tối thiểu 7 ngày đầu sau đổ bê tông. Đầm dùi kỹ tại nút khung dầm-cột.",
            "• Ván khuôn thành cột/dầm tháo sau 2 ngày; đà giáo sàn/dầm thường sau 21 ngày; công xôn đủ 100% R28.",
        ]),
        ("10. TRẠNG THÁI PHÁP LÝ & KIỂM SOÁT NULL != 0", [
            f"• Trạng thái hiện tại: {'ĐÃ KÝ DUYỆT (' + str(bbs_info.get('approver_name')) + ')' if bbs_info.get('approved') else 'SƠ BỘ THAM KHẢO — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT (NULL != 0)'}.",
            "• Mọi thay đổi tiết diện hoặc đường kính thép ngoài hiện trường phải được Kỹ sư chủ trì xác nhận bằng văn bản.",
        ]),
    ]

    for ci, chunk in enumerate((sections_10[:5], sections_10[5:])):
        bx = _sk.WORK_X0 + ci * (col_w + 14.0)
        clip_c = (bx, bot_y, bx + col_w, y_top)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, bot_y, col_w, y_top - bot_y, fill=1, stroke=1)
        cur_y = y_top - 22.0
        for hdr, bullets in chunk:
            c.setFillColor(colors.HexColor("#EFF6FF"))
            c.rect(bx + 8.0, cur_y - 16.0, col_w - 16.0, 18.0, fill=1, stroke=0)
            _sk.draw_text(c, bx + 12.0, cur_y - 11.0, hdr, f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_c, max_w=col_w - 24.0, auto_shrink=True)
            cur_y -= 28.0
            for b in bullets:
                for wl in _sk.wrap_text_exact(b, f_reg, 6.0, col_w - 28.0, max_lines=3):
                    _sk.draw_text(c, bx + 14.0, cur_y, wl, f_reg, 6.0, region="work", clip_rect=clip_c)
                    cur_y -= 13.0
                cur_y -= 4.0
            cur_y -= 12.0


def _render_kc02_guide_tables(c, spec: dict[str, Any], plan: list[dict[str, Any]], f_reg: str, f_bld: str) -> None:
    rules = load_structural_design_rules(spec)
    y_top = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lw = 468.0
    rx = _sk.WORK_X0 + lw + 12.0
    rw = _sk.WORK_X1 - rx

    # --- LEFT COLUMN: 5 Compact JSON-driven Reference Tables ---
    cur_y = y_top
    # Table 1: Cover TCVN 5574 Bảng 19
    _sk.draw_text(c, _sk.WORK_X0, cur_y - 8.0, "1. LỚP BÊ TÔNG BẢO VỆ CỐT THÉP (TCVN 5574:2018 BẢNG 19)", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    cov = rules.get("cover_mm_tcvn5574_table19") or {}
    t1 = _sk.VectorTable([_sk.TableColumn("Cấu kiện kết cấu", 310.0, "left"), _sk.TableColumn("c0 (mm)", lw - 310.0, "right")], font_reg=f_reg, font_bld=f_bld, font_size=5.2, row_pad_y=1.4, max_lines_per_cell=1, min_row_h=11.0)
    cur_y, _ = t1.draw_rows_fit(c, _sk.WORK_X0, cur_y - 14.0, bot_y, [
        {"cells": ["Bản sàn, bản cầu thang trong nhà", str(cov.get("slab_indoor", 20))]},
        {"cells": ["Dầm, cột, lanh tô, bổ trụ", str(cov.get("beam_column_lintel", 25))]},
        {"cells": ["Sàn công xôn, ban công, ô văng ngoài trời", str(cov.get("cantilever_canopy_balcony", 30))]},
        {"cells": ["Móng (có lớp BT lót B10) & Đà kiềng ngầm", str(cov.get("footing_with_lean_concrete", 40))]},
    ])

    # Table 2: Design Loads TCVN 2737:2023
    cur_y -= 10.0
    _sk.draw_text(c, _sk.WORK_X0, cur_y, "2. TẢI TRỌNG THIẾT KẾ THAM KHẢO (TCVN 2737:2023)", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    t2 = _sk.VectorTable([_sk.TableColumn("Khu vực sử dụng", 258.0, "left"), _sk.TableColumn("g_tc", 52.0, "right"), _sk.TableColumn("p_tc", 52.0, "right"), _sk.TableColumn("Hệ số γ_p", lw - 362.0, "right")], font_reg=f_reg, font_bld=f_bld, font_size=5.1, row_pad_y=1.4, max_lines_per_cell=1, min_row_h=11.0)
    cur_y, _ = t2.draw_rows_fit(c, _sk.WORK_X0, cur_y - 6.0, bot_y, [
        {"cells": [r["zone"], f"{r['g_tc']:.2f}", f"{r['p_tc']:.2f}", f"{r['gamma_p']:.2f}"]}
        for r in (rules.get("design_loads_tcvn2737_2023") or [])[:5]
    ])

    # Table 3: Lintel Catalog
    cur_y -= 10.0
    _sk.draw_text(c, _sk.WORK_X0, cur_y, "3. BẢNG LANH TÔ ĐIỂN HÌNH (LT1–LT5)", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    t3 = _sk.VectorTable([_sk.TableColumn("Mã", 36.0, "center"), _sk.TableColumn("Cửa <=mm", 62.0, "right"), _sk.TableColumn("b×h", 58.0, "center"), _sk.TableColumn("Trên / Dưới", 98.0, "center"), _sk.TableColumn("Đai", 56.0, "center"), _sk.TableColumn("Ngàm", lw - 310.0, "right")], font_reg=f_reg, font_bld=f_bld, font_size=5.1, row_pad_y=1.4, max_lines_per_cell=1, min_row_h=11.0)
    cur_y, _ = t3.draw_rows_fit(c, _sk.WORK_X0, cur_y - 6.0, bot_y, [
        {"cells": [l["code"], str(l["span_max_mm"]), f"{l['b_mm']}×{l['h_mm']}", f"{l['top']} / {l['bot']}", l["stirrup"], f"{l['bearing_mm']}mm"]}
        for l in (rules.get("lintel_catalog") or [])[:5]
    ])

    # Table 4: Material Strengths
    cur_y -= 10.0
    _sk.draw_text(c, _sk.WORK_X0, cur_y, "4. CƯỜNG ĐỘ VẬT LIỆU BÊ TÔNG & CỐT THÉP (MPa)", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    mats = rules.get("material_strengths_mpa") or {}
    t4 = _sk.VectorTable([_sk.TableColumn("Vật liệu", 110.0, "left"), _sk.TableColumn("Rb / Rs (MPa)", 96.0, "right"), _sk.TableColumn("Rbt / Rsw", 78.0, "right"), _sk.TableColumn("Ghi chú", lw - 284.0, "left")], font_reg=f_reg, font_bld=f_bld, font_size=5.0, row_pad_y=1.3, max_lines_per_cell=1, min_row_h=10.5)
    m_rows = [{"cells": [x["grade"], f"{x['rb_mpa']}", f"{x['rbt_mpa']}", f"Eb={x['eb_gpa']} GPa"]} for x in (mats.get("concrete") or [])[1:4]]
    m_rows += [{"cells": [x["grade"], f"{x['rs_mpa']}", f"{x['rsw_mpa']}", x["usage"]]} for x in (mats.get("steel") or [])[:3]]
    cur_y, _ = t4.draw_rows_fit(c, _sk.WORK_X0, cur_y - 6.0, bot_y, m_rows)

    # Table 5: OpenBIM S100..S110 Cross-Reference Map
    cur_y -= 10.0
    _sk.draw_text(c, _sk.WORK_X0, cur_y, "5. KÝ HIỆU CẤU KIỆN & ĐỐI CHIẾU MÃ THAM CHIẾU OPENBIM (S100–S110)", f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work", max_w=lw, auto_shrink=True)
    alias_map = {it["legacy_alias"]: it["code"] for it in plan if it.get("legacy_alias")}
    s_refs = [
        ("S100", alias_map.get("S100", "KC-00"), "Bìa, Danh mục & Ghi chú TCVN 5574"),
        ("S101", alias_map.get("S101", "KC-04"), "Mặt bằng Định vị Móng & Đà kiềng"),
        ("S102", alias_map.get("S102", "KC-07"), "Chi tiết Móng 1:25 & Lồng thép 3D"),
        ("S103 / S104 / S105", alias_map.get("S103", "N/A"), "Mặt bằng Kết cấu Dầm - Sàn / Mái"),
        ("S106", alias_map.get("S106", "N/A"), "Kết cấu Cột BTCT & Mặt cắt Cột"),
        ("S107", alias_map.get("S107", "N/A"), "Khai triển Dầm dọc & MC Gối/Nhịp"),
        ("S108", alias_map.get("S108", "N/A (Không sàn treo)"), "Mặt bằng Thép Sàn 2 lớp & Sàn âm"),
        ("S109 / S110", f"{alias_map.get('S109', 'N/A (1 tầng)')} / {alias_map.get('S110', plan[-2]['code'] if len(plan) >= 2 else 'KC-NN')}", "Kết cấu Cầu thang & Thống kê Thép BBS"),
    ]
    t5 = _sk.VectorTable([_sk.TableColumn("Mã OpenBIM", 112.0, "center"), _sk.TableColumn("Mã KC", 72.0, "center"), _sk.TableColumn("Nội dung tương ứng", lw - 184.0, "left")], font_reg=f_reg, font_bld=f_bld, font_size=4.9, row_pad_y=1.2, max_lines_per_cell=1, min_row_h=10.2)
    t5.draw_rows_fit(c, _sk.WORK_X0, cur_y - 6.0, bot_y, [{"cells": [a, b, desc]} for a, b, desc in s_refs])

    # --- RIGHT COLUMN: Top Anchorage/Lap Table + Bottom 4 Distinct Standard Nodes ---
    _sk.draw_text(c, rx, y_top - 8.0, "6. BẢNG CHIỀU DÀI NEO (L_an) & NỐI CHỒNG (L_lap) THEO Ø8..Ø25 (mm)", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work", max_w=rw, auto_shrink=True)
    anch = rules.get("anchorage_lap_multipliers_tcvn5574_10_3_5") or {}
    dias = list(anch.get("bar_diameters_mm") or [8, 10, 12, 14, 16, 18, 20, 22, 25])
    b20 = anch.get("B20_CB300V") or {}
    b25 = anch.get("B25_CB400V") or {}
    min_an = int(anch.get("min_anchorage_mm") or 250)
    d_w = 30.0
    anch_tbl = _sk.VectorTable(
        [_sk.TableColumn("Mác / Vùng làm việc", rw - len(dias) * d_w - 38.0, "left"), _sk.TableColumn("Hệ số", 38.0, "center")]
        + [_sk.TableColumn(f"Ø{d}", d_w, "right") for d in dias],
        font_reg=f_reg, font_bld=f_bld, font_size=4.9, row_pad_y=1.6, max_lines_per_cell=1, min_row_h=11.5,
    )
    anch_specs = [
        ("B20·CB300V: Neo kéo", int(b20.get("tension_an_d", 30))),
        ("B20·CB300V: Nối kéo", int(b20.get("tension_lap_d", 40))),
        ("B20·CB300V: Nối nén", int(b20.get("comp_lap_d", 30))),
        ("B25·CB400V: Neo kéo", int(b25.get("tension_an_d", 36))),
        ("B25·CB400V: Nối kéo", int(b25.get("tension_lap_d", 45))),
        ("B25·CB400V: Nối nén", int(b25.get("comp_lap_d", 34))),
    ]
    y_after_anch, _ = anch_tbl.draw_rows_fit(
        c, rx, y_top - 14.0, bot_y + 380.0,
        [{"cells": [nm, f"{mult}d"] + [str(max(min_an, mult * d)) for d in dias]} for nm, mult in anch_specs],
    )

    # Bottom 2x2 grid of 4 genuinely distinct standard detail diagrams (KC02_NODE_1..4)
    grid_top = y_after_anch - 12.0
    box_w = (rw - 10.0) * 0.5
    box_h = (grid_top - bot_y - 10.0) * 0.5
    node_defs = [
        ("CT1: MÓC ĐAI KÍN 135°", "Đoạn thẳng >= max(10d, 75mm)"),
        ("CT2: THÉP MŨ SÀN QUA GỐI L/4", "Mũ lớp trên vươn L/4, bẻ móc"),
        ("CT3: NÚT DẦM - CỘT NEO >= 30d", "Thép dầm neo vào lõi cột >= 30d"),
        ("CT4: NỐI CHỒNG THÉP CỘT 40d", "Nối so le >= 1.3*L_lap trên sàn"),
    ]
    for ni, (nttl, ndesc) in enumerate(node_defs):
        ci, ri = ni % 2, ni // 2
        bx = rx + ci * (box_w + 10.0)
        by = grid_top - (ri + 1) * box_h - ri * 10.0
        clip_n = (bx, by, bx + box_w, by + box_h)
        _sk.register_region(c, f"KC02_NODE_{ni + 1}", clip_n)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, box_w, box_h, fill=1, stroke=1)
        _sk.draw_text(c, bx + 6.0, by + box_h - 13.0, nttl, f_bld, 5.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_n, max_w=box_w - 12.0, auto_shrink=True)
        cx_n, cy_n = bx + box_w * 0.5, by + box_h * 0.52

        c.saveState()
        if ni == 0:  # 135-deg stirrup hook + 4 corner dots + dims
            rw_s, rh_s = 74.0, 68.0
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(cx_n - rw_s * 0.5, cy_n - rh_s * 0.5, rw_s, rh_s, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.3)
            c.roundRect(cx_n - 29.0, cy_n - 26.0, 58.0, 52.0, 4.0, fill=0, stroke=1)
            c.line(cx_n - 29.0, cy_n + 26.0, cx_n - 11.0, cy_n + 8.0)
            c.line(cx_n - 24.0, cy_n + 26.0, cx_n - 7.0, cy_n + 12.0)
            c.setFillColor(colors.HexColor("#DC2626"))
            for dx, dy in ((-25, -22), (25, -22), (-25, 22), (25, 22)):
                c.circle(cx_n + dx, cy_n + dy, 2.8, fill=1, stroke=0)
            _sk.draw_linear_dim_tcvn(c, cx_n - rw_s * 0.5, cy_n - rh_s * 0.5, cx_n + rw_s * 0.5, cy_n - rh_s * 0.5, -10.0, "b", f_reg, font_size=4.8, clip_rect=clip_n)

        elif ni == 1:  # Slab top cap L/4 over beam
            _sk.draw_material_hatch_box(c, bx + 18.0, cy_n - 6.0, box_w - 36.0, 20.0, "rc", bg_hex="#F1F5F9", stroke_hex="#334155")
            _sk.draw_material_hatch_box(c, cx_n - 16.0, cy_n - 36.0, 32.0, 50.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.5)
            c.line(cx_n - 64.0, cy_n - 2.0, cx_n - 64.0, cy_n + 10.0)
            c.line(cx_n - 64.0, cy_n + 10.0, cx_n + 64.0, cy_n + 10.0)
            c.line(cx_n + 64.0, cy_n + 10.0, cx_n + 64.0, cy_n - 2.0)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.line(bx + 22.0, cy_n - 1.0, bx + box_w - 22.0, cy_n - 1.0)
            _sk.draw_linear_dim_tcvn(c, cx_n, cy_n + 14.0, cx_n + 64.0, cy_n + 14.0, 10.0, "L/4", f_reg, font_size=4.8, clip_rect=clip_n)

        elif ni == 2:  # Beam-column joint >= 30d
            _sk.draw_material_hatch_box(c, bx + 28.0, cy_n - 42.0, 36.0, 88.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
            _sk.draw_material_hatch_box(c, bx + 64.0, cy_n - 18.0, box_w - 88.0, 44.0, "rc", bg_hex="#F1F5F9", stroke_hex="#0F172A")
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.3)
            c.line(bx + 34.0, cy_n - 40.0, bx + 34.0, cy_n + 44.0)
            c.line(bx + 58.0, cy_n - 40.0, bx + 58.0, cy_n + 44.0)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.5)
            c.line(bx + box_w - 26.0, cy_n + 20.0, bx + 38.0, cy_n + 20.0)
            c.line(bx + 38.0, cy_n + 20.0, bx + 38.0, cy_n - 14.0)
            c.line(bx + box_w - 26.0, cy_n - 12.0, bx + 42.0, cy_n - 12.0)
            c.line(bx + 42.0, cy_n - 12.0, bx + 42.0, cy_n + 18.0)
            _sk.draw_linear_dim_tcvn(c, bx + 38.0, cy_n + 26.0, bx + 64.0, cy_n + 26.0, 10.0, ">=30d", f_reg, font_size=4.6, clip_rect=clip_n)

        else:  # Column 40d staggered splice above slab
            _sk.draw_material_hatch_box(c, bx + 28.0, cy_n - 26.0, box_w - 56.0, 18.0, "rc", bg_hex="#CBD5E1", stroke_hex="#334155")
            _sk.draw_material_hatch_box(c, cx_n - 18.0, cy_n - 42.0, 36.0, 88.0, "rc", bg_hex="#F1F5F9", stroke_hex="#0F172A")
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.4)
            c.line(cx_n - 12.0, cy_n - 40.0, cx_n - 12.0, cy_n + 18.0)
            c.line(cx_n + 12.0, cy_n - 40.0, cx_n + 12.0, cy_n + 8.0)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.line(cx_n - 9.0, cy_n - 4.0, cx_n - 9.0, cy_n + 44.0)
            c.line(cx_n + 9.0, cy_n - 14.0, cx_n + 9.0, cy_n + 44.0)
            for ys in range(-36, 42, 7):
                c.setStrokeColor(colors.HexColor("#475569"))
                c.setLineWidth(0.55)
                c.line(cx_n - 14.0, cy_n + ys, cx_n + 14.0, cy_n + ys)
            _sk.draw_linear_dim_tcvn(c, cx_n + 18.0, cy_n - 4.0, cx_n + 18.0, cy_n + 26.0, 12.0, "40d", f_reg, font_size=4.6, clip_rect=clip_n)
        c.restoreState()
        _sk.draw_text(c, bx + 6.0, by + 6.0, ndesc, f_reg, 5.1, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=clip_n, max_w=box_w - 12.0, auto_shrink=True)


def _render_kc03_frame_3d(c, spec: dict[str, Any], f_reg: str, f_bld: str, rev_dir: str | None) -> None:
    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 10.0, _sk.WORK_W, _sk.WORK_H - 36.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    rv = _rb.get_or_render_view(spec, "struct_frame_3d", rev_dir=rev_dir)
    if rv.get("mode") == "png" and rv.get("png_path"):
        c.drawImage(rv["png_path"], bx + 4.0, by + 26.0, width=bw - 8.0, height=bh - 30.0, preserveAspectRatio=True, anchor="c")
    else:
        _render_frame_3d_vector_in_box(c, spec, bx + 4.0, by + 24.0, bw - 8.0, bh - 28.0)

    leg = _sk.LegendCard(f_reg, f_bld)
    leg.draw(c, bx + 12.0, by + bh - 12.0, 165.0, "KÝ HIỆU KHUNG 3D", [
        ("#CBD5E1", "Đài móng & Cổ cột"),
        ("#93C5FD", "Đà kiềng & Dầm BTCT"),
        ("#FCA5A5", "Cột BTCT các tầng"),
        ("#E0F2FE", "Bản sàn treo & Lỗ thang"),
    ])
    _sk.draw_view_header(c, bx + bw * 0.5, by + 18.0, "MÔ HÌNH KHUNG BTCT KHÔNG GIAN 3D", "Trục đo", f_bld, f_reg=f_reg)


# ---------------------------------------------------------------------------
# 4. Group S1 Plan / Tie-Beam Cards / 3D Foundations (`KC-04..06`)
# ---------------------------------------------------------------------------
def _render_kc04_found_plan(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    _, _, W, D = _extract_axes_mm(spec)
    top_y = _sk.WORK_Y1 - 24.0
    plan_bot_y = _sk.WORK_Y0 + 246.0

    xform = _make_oriented_struct_plan_transform(W, D, _sk.WORK_X0, plan_bot_y, _sk.WORK_W, top_y - plan_bot_y)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, top_y))
    _draw_f1_wall_underlay(c, spec, xform, "F1")
    _draw_oriented_struct_grid_and_dims(c, spec, xform, f_bld, f_reg, placer=placer)

    # Reserve bottom dimension band so footing tags stay cleanly above dimension lines
    placer.register_obstacle(_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, xform["oy"] - 4.0)

    pending_tags: list[tuple[float, float, str, str, float, str, bool]] = []

    # Strip wall footing routes (MĐ*) geometry first
    for mdf in sdet.get("strip_wall_footings") or []:
        c.saveState()
        c.setStrokeColor(colors.HexColor("#B45309"))
        c.setLineWidth(3.0)
        c.setDash(5, 2)
        for seg in mdf.get("segments") or []:
            p1, p2 = xform["pt"](*seg["start_mm"]), xform["pt"](*seg["end_mm"])
            c.line(*p1, *p2)
            pending_tags.append((0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]), mdf["mark"], f_bld, 5.2, "#B45309", True))
        c.restoreState()

    # Ground tie beams (DK*) drawn as 2 parallel lines with true b_mm width BEFORE footings
    sc = xform["sc"]
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1E3A8A"))
    c.setLineWidth(1.0)
    for dk in sdet.get("tie_beam_details") or []:
        bw_dk = float(dk.get("b_mm") or 200.0)
        for si, seg in enumerate(dk.get("segments") or []):
            p1 = xform["pt"](seg["start_mm"][0], seg["start_mm"][1])
            p2 = xform["pt"](seg["end_mm"][0], seg["end_mm"][1])
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            L = max(1e-3, math.hypot(dx, dy))
            nx, ny = -dy / L * max(1.8, bw_dk * 0.5 * sc), dx / L * max(1.8, bw_dk * 0.5 * sc)
            c.line(p1[0] + nx, p1[1] + ny, p2[0] + nx, p2[1] + ny)
            c.line(p1[0] - nx, p1[1] - ny, p2[0] - nx, p2[1] - ny)
            if si < 4:
                pending_tags.append((0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]), f"{dk['mark']}({dk['b_mm']}×{dk['h_mm']})", f_reg, 4.6, "#1E3A8A", False))
    c.restoreState()

    # Footings at EXACT `rect_mm` + actual column starter position; register ALL footing obstacles BEFORE placing any labels
    ft_mark_map = sdet.get("footing_mark_by_id") or {}
    col_by_id = {cl["id"]: cl for cl in (spec.get("columns") or [])}
    ft_pending_tags: list[tuple[float, float, str, str, float, str, tuple[float, float, float, float]]] = []
    for idx_f, ft in enumerate(spec.get("footings") or [], start=1):
        fx0, fy0, fw, fl, _ = _extract_footing_box_mm(ft)
        px0, py0, pw_p, pl_p = xform["rect"](fx0, fy0, fw, fl)
        _sk.register_region(c, f"FOOTING_PLAN_{idx_f}", (px0, py0, px0 + pw_p, py0 + pl_p))

        c.saveState()
        c.setFillColor(colors.HexColor("#EFF6FF"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.9)
        c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)
        # Column starter in red at actual column XY
        cid = str(ft.get("id") or "")[4:]
        if cid in col_by_id:
            cc = col_by_id[cid].get("center_mm") or [fx0 + fw * 0.5, fy0 + fl * 0.5]
            csz = col_by_id[cid].get("size_mm") or [200, 300]
            cx_m, cy_m = float(cc[0]), float(cc[1])
            cw_m, cd_m = float(csz[0]), float(csz[1])
        else:
            cx_m, cy_m = fx0 + fw * 0.5, fy0 + fl * 0.5
            cw_m, cd_m = 200.0, 300.0
        cx_p, cy_p, cw_p, cd_p = xform["rect"](cx_m - cw_m * 0.5, cy_m - cd_m * 0.5, cw_m, cd_m)
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.4)
        for ax, ay in ((px0, py0), (px0 + pw_p, py0), (px0 + pw_p, py0 + pl_p), (px0, py0 + pl_p)):
            c.line(ax, ay, cx_p + cw_p * 0.5, cy_p + cd_p * 0.5)
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(cx_p, cy_p, max(3.0, cw_p), max(3.0, cd_p), fill=1, stroke=0)
        c.restoreState()

        placer.register_obstacle(px0 - 2.0, py0 - 2.0, px0 + pw_p + 2.0, py0 + pl_p + 2.0)
        mk = ft_mark_map.get(ft.get("id", ""), f"M{idx_f}")
        ft_pending_tags.append((cx_p + cw_p * 0.5, cy_p + cd_p * 0.5, f"{mk}({int(fw)}×{int(fl)})", f_bld, 4.9, "#0F172A", (px0, py0, px0 + pw_p, py0 + pl_p)))

    # Draw footing labels first (with prefer_offsets just outside their own footing edge), then tie-beam & strip tags with white halo
    mid_y_plan = xform["oy"] + xform["draw_h"] * 0.5
    for ax_p, ay_p, lbl_t, f_nm, f_sz, col_h, (fxp0, fyp0, fxp1, fyp1) in ft_pending_tags:
        dy_out = (fyp1 - ay_p + 8.0) if ay_p >= mid_y_plan else (fyp0 - ay_p - 16.0)
        dx_out = fxp1 - ax_p + 6.0
        prefs = (
            (-24.0, dy_out),
            (dx_out, 6.0),
            (fxp0 - ax_p - 54.0, 6.0),
            (-24.0, (fyp0 - ay_p - 16.0) if ay_p >= mid_y_plan else (fyp1 - ay_p + 8.0)),
        )
        placer.place_tag(c, ax_p, ay_p, lbl_t, f_nm, f_sz, color_hex=col_h, prefer_offsets=prefs, draw_bg=True, draw_leader=True)

    for ax_p, ay_p, lbl_t, f_nm, f_sz, col_h, _is_strip in pending_tags:
        placer.place_tag(c, ax_p, ay_p, lbl_t, f_nm, f_sz, color_hex=col_h, draw_bg=True, draw_leader=True)

    _sk.draw_view_header(c, xform["ox"] + xform["draw_w"] * 0.5, plan_bot_y + 12.0, "MẶT BẰNG ĐỊNH VỊ MÓNG, CỔ CỘT & ĐÀ KIỀNG", "1 : 75", f_bld, f_reg=f_reg)

    # Bottom Strip (3 Panels): Footing Table, Tie-Beam Table, Foundation Notes
    yb_top = plan_bot_y - 28.0
    w_t1, w_t2 = 395.0, 295.0
    x_t2 = _sk.WORK_X0 + w_t1 + 10.0
    x_t3 = x_t2 + w_t2 + 10.0
    w_t3 = _sk.WORK_X1 - x_t3

    _sk.draw_text(c, _sk.WORK_X0, yb_top, "1. BẢNG THỐNG KÊ MÓNG", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    ft_tbl = _sk.VectorTable(
        [_sk.TableColumn("Mã", 32.0, "center"), _sk.TableColumn("b×l×h (mm)", 86.0, "center"), _sk.TableColumn("SL", 24.0, "center"), _sk.TableColumn("Thép đáy X / Y", 136.0, "center"), _sk.TableColumn("p_tc / R_tc", w_t1 - 278.0, "right")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.0, row_pad_y=1.6, max_lines_per_cell=1, min_row_h=11.5,
    )
    ft_tbl.draw_rows_fit(c, _sk.WORK_X0, yb_top - 8.0, _sk.WORK_Y0 + 8.0, [
        {"cells": [ft["mark"], f"{ft['size_mm'][0]}×{ft['size_mm'][1]}×{ft['size_mm'][2]}", str(ft["count"]), f"{ft['bottom_mesh_x']} / {ft['bottom_mesh_y']}", f"{ft.get('p_net_kpa', 110)}/{ft.get('p_allowable_kpa', 150)}"]}
        for ft in (sdet.get("footing_details") or [])[:8]
    ])

    _sk.draw_text(c, x_t2, yb_top, "2. BẢNG THỐNG KÊ ĐÀ KIỀNG", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    dk_tbl = _sk.VectorTable(
        [_sk.TableColumn("Mã", 34.0, "center"), _sk.TableColumn("b×h", 52.0, "center"), _sk.TableColumn("SL", 24.0, "center"), _sk.TableColumn("Thép trên / dưới", 98.0, "center"), _sk.TableColumn("Đai", w_t2 - 208.0, "center")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.0, row_pad_y=1.6, max_lines_per_cell=1, min_row_h=11.5,
    )
    dk_tbl.draw_rows_fit(c, x_t2, yb_top - 8.0, _sk.WORK_Y0 + 8.0, [
        {"cells": [dk["mark"], f"{dk['b_mm']}×{dk['h_mm']}", str(dk["count"]), f"{dk['top_bars']} / {dk['bot_bars']}", dk["stirrup_end"]]}
        for dk in (sdet.get("tie_beam_details") or [])[:8]
    ])

    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(x_t3, _sk.WORK_Y0 + 8.0, w_t3, yb_top - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    _sk.draw_text(c, x_t3 + 6.0, yb_top - 12.0, "3. GHI CHÚ THI CÔNG MÓNG", f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=(x_t3, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, yb_top))
    for ni, nt in enumerate([
        "• Đổ BT lót B10 dày 100mm trên đất đầm K>=0.90.",
        "• Móng giáp RANH ĐẤT đặt lệch tâm sát biên, không lấn đất kế cận.",
        "• Thép chờ cổ cột ngàm xuống đáy móng >=40d, bẻ chân 250mm.",
        "• Đà kiềng neo thép dọc vào lõi cổ cột tối thiểu 30d.",
    ]):
        for wi, wl in enumerate(_sk.wrap_text_exact(nt, f_reg, 5.2, w_t3 - 12.0, max_lines=2)):
            _sk.draw_text(c, x_t3 + 6.0, yb_top - 28.0 - ni * 28.0 - wi * 10.5, wl, f_reg, 5.2, region="work", clip_rect=(x_t3, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, yb_top))


def _render_kc05_tie_beam_secs(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    del spec
    dks = sdet.get("tie_beam_details") or [{"mark": "DK1", "b_mm": 200, "h_mm": 400, "top_bars": "2Ø16", "bot_bars": "2Ø16", "stirrup_end": "Ø8a100", "stirrup_mid": "Ø8a180", "total_len_m": 16.0}]
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    cols_n = 3
    cw = (_sk.WORK_W - 20.0) / cols_n
    ch = (top_y - bot_y - 68.0) / 2.0

    for i, dk in enumerate(dks[:6]):
        ci, ri = i % cols_n, i // cols_n
        bx = _sk.WORK_X0 + ci * (cw + 10.0)
        by = top_y - (ri + 1) * ch - ri * 10.0
        clip_c = (bx, by, bx + cw, by + ch)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, ch, fill=1, stroke=1)
        _sk.draw_text(c, bx + 10.0, by + ch - 16.0, f"MC ĐÀ KIỀNG {dk['mark']} ({dk['b_mm']}×{dk['h_mm']}mm · L={dk['total_len_m']}m)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_c, max_w=cw - 20.0, auto_shrink=True)
        _sd._draw_beam_section_box(
            c, bx + 42.0, by + ch * 0.48,
            int(dk["b_mm"]), int(dk["h_mm"]),
            str(dk["top_bars"]), str(dk["bot_bars"]), f"{dk['stirrup_end']} / {dk['stirrup_mid']}",
            f"MC {dk['mark']} (1 : 10)", f_reg, f_bld,
            scale_pt_per_mm=0.25, show_flange=False, clip_rect=clip_c,
        )
    _sk.draw_text(c, _sk.WORK_X0, bot_y + 24.0, "• Ghi chú đà kiềng: Bê tông kết cấu B20/B25, lớp bảo vệ c0 = 40mm. Đáy đà kiềng đặt trên lớp lót B10 dày 100mm (hoặc đệm cát tôn nền).", f_reg, 6.2, region="work", max_w=_sk.WORK_W - 10.0, auto_shrink=True)


def _render_kc06_found_3d(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5000.0), float(site.get("depth_mm") or 15500.0)
    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 10.0, _sk.WORK_W, _sk.WORK_H - 36.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)

    uvs = [_iso_project(x, y, z) for x in (-150.0, W + 150.0) for y in (-150.0, D + 150.0) for z in (-1250.0, 450.0)]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc3 = min((bw - 60.0) / max(1000.0, u1 - u0), (bh - 60.0) / max(1000.0, v1 - v0))
    cx3, cy3, cu, cv = bx + bw * 0.5, by + bh * 0.5, 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _p3(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx3 + (u - cu) * sc3, cy3 + (v - cv) * sc3

    c.saveState()
    cp = c.beginPath()
    cp.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
    c.clipPath(cp, stroke=0, fill=0)

    boxes = []
    f1_cols = [cl for cl in (spec.get("columns") or []) if cl.get("storey_id") in ("F1", "")]
    col_by_id = {cl["id"]: cl for cl in (spec.get("columns") or [])}
    col_pts = [
        (
            float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[0]),
            float((cl.get("center_mm") or cl.get("pos_mm") or [0.0, 0.0])[1]),
            float((cl.get("size_mm") or [200, 300])[0]),
            float((cl.get("size_mm") or [200, 300])[1]),
        )
        for cl in f1_cols
    ]
    for ft in spec.get("footings") or []:
        fx0, fy0, fw, fl, fh = _extract_footing_box_mm(ft)
        # Lean B10 pad + RC footing pad + pedestal (flush at z=-450..0, then +300 starter stub)
        boxes.append(((fx0 - 100.0, fy0 - 100.0, -fh - 550.0), (fw + 200.0, fl + 200.0, 100.0), "#64748B", "#F1F5F9", "#CBD5E1"))
        boxes.append(((fx0, fy0, -fh - 450.0), (fw, fl, fh), "#0F172A", "#E2E8F0", "#94A3B8"))
        cid = str(ft.get("id") or "")[4:]
        if cid in col_by_id:
            cl = col_by_id[cid]
            cc = cl.get("center_mm") or cl.get("pos_mm") or [fx0 + fw * 0.5, fy0 + fl * 0.5]
            csz = cl.get("size_mm") or [200, 300]
            cx_m, cy_m, cw_m, cd_m = float(cc[0]), float(cc[1]), float(csz[0]), float(csz[1])
        else:
            cx_m, cy_m, cw_m, cd_m = fx0 + fw * 0.5, fy0 + fl * 0.5, 200.0, 300.0
        boxes.append(((cx_m - cw_m * 0.5, cy_m - cd_m * 0.5, -450.0), (cw_m, cd_m, 750.0), "#991B1B", "#FCA5A5", "#EF4444"))

    for dk in sdet.get("tie_beam_details") or []:
        for seg in dk.get("segments") or []:
            x1, y1 = float(seg["start_mm"][0]), float(seg["start_mm"][1])
            x2, y2 = float(seg["end_mm"][0]), float(seg["end_mm"][1])
            tbw, tbh = float(dk.get("b_mm") or 200.0), float(dk.get("h_mm") or 400.0)
            box = _make_trimmed_beam_box(x1, y1, x2, y2, tbw, -tbh, tbh, col_pts, "#1E3A8A", "#BFDBFE", "#60A5FA")
            if box is not None:
                boxes.append(box)

    _draw_painter_sorted_boxes(c, boxes, _p3)
    c.restoreState()

    leg = _sk.LegendCard(f_reg, f_bld)
    leg.draw(c, bx + 12.0, by + bh - 12.0, 165.0, "HỆ MÓNG - ĐÀ KIỀNG 3D", [
        ("#F1F5F9", "Bê tông lót B10 (d=100mm)"),
        ("#E2E8F0", "Đài móng BTCT"),
        ("#FCA5A5", "Cổ cột BTCT"),
        ("#BFDBFE", "Đà kiềng BTCT"),
    ])
    _sk.draw_view_header(c, bx + bw * 0.5, by + 18.0, "PHỐI CẢNH 3D HỆ MÓNG - CỔ CỘT - ĐÀ KIỀNG", "Trục đo", f_bld, f_reg=f_reg)


# ---------------------------------------------------------------------------
# 5. Group S2 Columns (`COL_PLAN`, `COL_SEC_MATRIX`, `COL_ELEV`)
# ---------------------------------------------------------------------------
def _draw_col_section_true_aspect(
    c,
    cx: float,
    cy: float,
    bx_m: int,
    by_m: int,
    n_bars: int,
    f_reg: str,
    *,
    max_box_pt: float = 64.0,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> tuple[float, float]:
    sc = min(max_box_pt / max(200.0, bx_m), max_box_pt / max(200.0, by_m))
    rw, rh = bx_m * sc, by_m * sc
    x0, y0 = cx - rw * 0.5, cy - rh * 0.5
    c.saveState()
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.0)
    c.rect(x0, y0, rw, rh, fill=1, stroke=1)
    cov = 4.8
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(0.9)
    c.roundRect(x0 + cov, y0 + cov, rw - 2.0 * cov, rh - 2.0 * cov, 2.0, fill=0, stroke=1)
    c.line(x0 + cov + 1.0, y0 + rh - cov - 1.0, x0 + cov + 5.0, y0 + rh - cov - 5.0)

    x_in0, x_in1 = x0 + cov + 2.6, x0 + rw - cov - 2.6
    y_in0, y_in1 = y0 + cov + 2.6, y0 + rh - cov - 2.6
    pts = [(x_in0, y_in0), (x_in1, y_in0), (x_in1, y_in1), (x_in0, y_in1)]
    if n_bars >= 6:
        if rh >= rw:
            pts += [(x_in0, cy), (x_in1, cy)]
        else:
            pts += [(cx, y_in0), (cx, y_in1)]
    if n_bars >= 8:
        pts += [(cx, y_in0), (cx, y_in1)] if rh >= rw else [(x_in0, cy), (x_in1, cy)]

    c.setFillColor(colors.HexColor("#DC2626"))
    for px_r, py_r in pts[:n_bars]:
        c.circle(px_r, py_r, 2.3, fill=1, stroke=0)
    c.restoreState()

    _sk.draw_linear_dim_tcvn(c, x0, y0, x0 + rw, y0, -9.0, str(bx_m), f_reg, font_size=4.6, clip_rect=clip_rect)
    _sk.draw_linear_dim_tcvn(c, x0, y0, x0, y0 + rh, -9.5, str(by_m), f_reg, font_size=4.6, clip_rect=clip_rect)
    return rw, rh


def _render_col_plan(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    _, _, W, D = _extract_axes_mm(spec)
    top_y = _sk.WORK_Y1 - 24.0
    plan_bot_y = _sk.WORK_Y0 + 246.0
    xform = _make_oriented_struct_plan_transform(W, D, _sk.WORK_X0, plan_bot_y, _sk.WORK_W, top_y - plan_bot_y)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, top_y))
    _draw_f1_wall_underlay(c, spec, xform, "F1")
    _draw_oriented_struct_grid_and_dims(c, spec, xform, f_bld, f_reg, placer=placer)

    col_mark_id = sdet.get("column_mark_by_id") or {}
    col_mark_xy = sdet.get("column_mark_by_xy") or {}
    seen_xy: set[tuple[int, int]] = set()
    for col in spec.get("columns") or []:
        cx_m, cy_m = (col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0])[:2]
        k = (int(round(cx_m)), int(round(cy_m)))
        if k in seen_xy:
            continue
        seen_xy.add(k)
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])[:2]]
        px0, py0, pw_p, pl_p = xform["rect"](cx_m - cw * 0.5, cy_m - cd * 0.5, cw, cd)
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(px0, py0, max(3.5, pw_p), max(3.5, pl_p), fill=1, stroke=0)
        placer.register_obstacle(px0, py0, px0 + pw_p, py0 + pl_p)
        mk = col_mark_id.get(col.get("id", "")) or col_mark_xy.get(f"{k[0]},{k[1]}") or "C1"
        placer.place_tag(c, px0 + pw_p * 0.5, py0 + pl_p * 0.5, f"{mk}({int(cw)}×{int(cd)})", f_bld, 5.0, color_hex="#991B1B")

    _sk.draw_view_header(c, xform["ox"] + xform["draw_w"] * 0.5, plan_bot_y + 12.0, "MẶT BẰNG ĐỊNH VỊ CỘT BTCT", "1 : 75", f_bld, f_reg=f_reg)

    # Bottom strip: Column schedule + 2 section preview cards
    yb_top = plan_bot_y - 12.0
    tbl_w = 570.0
    _sk.draw_text(c, _sk.WORK_X0, yb_top, "BẢNG THỐNG KÊ TIẾT DIỆN & CỐT THÉP CỘT", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã", 36.0, "center"),
            _sk.TableColumn("Tiết diện", 68.0, "center"),
            _sk.TableColumn("SL", 28.0, "center"),
            _sk.TableColumn("Thép chủ", 74.0, "center"),
            _sk.TableColumn("Hàm lượng μ", 62.0, "right"),
            _sk.TableColumn("Đai đầu / giữa", 136.0, "center"),
            _sk.TableColumn("Nối 40d", tbl_w - 404.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.2, row_pad_y=1.7, max_lines_per_cell=1, min_row_h=12.0,
    )
    cols_det = sdet.get("column_details") or []
    tbl.draw_rows_fit(c, _sk.WORK_X0, yb_top - 8.0, _sk.WORK_Y0 + 8.0, [
        {"cells": [cd_i["mark"], f"{cd_i['size_mm'][0]}×{cd_i['size_mm'][1]}", str(cd_i["count"]), cd_i["longitudinal"], f"{cd_i.get('mu_pct', 1.2)}%", f"{cd_i['stirrup_zone_end']} / {cd_i['stirrup_zone_mid']}", f"{cd_i['lap_length_mm']}mm"]}
        for cd_i in cols_det
    ])

    rx_c = _sk.WORK_X0 + tbl_w + 12.0
    rw_c = _sk.WORK_X1 - rx_c
    card_w = (rw_c - 8.0) * 0.5
    for ci, cd_i in enumerate(cols_det[:2]):
        cx_card = rx_c + ci * (card_w + 8.0)
        clip_cd = (cx_card, _sk.WORK_Y0 + 8.0, cx_card + card_w, yb_top)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(cx_card, _sk.WORK_Y0 + 8.0, card_w, yb_top - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
        _sk.draw_centred_text(c, cx_card + card_w * 0.5, yb_top - 12.0, f"MC {cd_i['mark']} (1:10)", f_bld, 5.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_cd)
        _draw_col_section_true_aspect(c, cx_card + card_w * 0.5, (_sk.WORK_Y0 + yb_top) * 0.5 + 4.0, int(cd_i["size_mm"][0]), int(cd_i["size_mm"][1]), int(cd_i.get("bar_count") or 4), f_reg, max_box_pt=56.0, clip_rect=clip_cd)
        _sk.draw_centred_text(c, cx_card + card_w * 0.5, _sk.WORK_Y0 + 16.0, f"{cd_i['longitudinal']} · {cd_i['stirrup_zone_end']}", f_reg, 5.0, region="work", clip_rect=clip_cd, max_w=card_w - 8.0, auto_shrink=True)


def _render_col_sec_matrix(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    del spec
    cols_det = sdet.get("column_details") or []
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    n_cols = max(1, min(4, len(cols_det)))
    cw = (_sk.WORK_W - (n_cols - 1) * 10.0) / n_cols
    max_storeys = max([len(cd.get("storey_sections") or []) for cd in cols_det] + [3])
    ch = (top_y - bot_y - 32.0) / max(1, max_storeys)

    for ci, cd_i in enumerate(cols_det[:4]):
        bx = _sk.WORK_X0 + ci * (cw + 10.0)
        _sk.draw_centred_text(c, bx + cw * 0.5, top_y - 12.0, f"NHÓM CỘT {cd_i['mark']} ({cd_i['size_mm'][0]}×{cd_i['size_mm'][1]})", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        secs = cd_i.get("storey_sections") or [{"storey_label": f"Tầng {k+1}", "size_mm": cd_i["size_mm"], "longitudinal": cd_i["longitudinal"], "bar_count": cd_i.get("bar_count", 4), "stirrup": cd_i["stirrup_zone_end"]} for k in range(3)]
        for si, sec in enumerate(reversed(secs[:4])):
            by = top_y - 24.0 - (si + 1) * ch
            clip_s = (bx, by, bx + cw, by + ch - 4.0)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.rect(bx, by, cw, ch - 4.0, fill=1, stroke=1)
            _sk.draw_text(c, bx + 8.0, by + ch - 18.0, str(sec["storey_label"]).upper(), f_bld, 6.2, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_s)
            _draw_col_section_true_aspect(c, bx + cw * 0.5, by + ch * 0.50, int(sec["size_mm"][0]), int(sec["size_mm"][1]), int(sec.get("bar_count") or 4), f_reg, max_box_pt=min(76.0, ch * 0.44), clip_rect=clip_s)
            _sk.draw_centred_text(c, bx + cw * 0.5, by + 8.0, f"{sec['longitudinal']} | Đai {sec['stirrup']}", f_reg, 5.4, color_hex="#1D4ED8", region="work", clip_rect=clip_s, max_w=cw - 12.0, auto_shrink=True)


def _render_col_elev_sheet(c, spec: dict[str, Any], sdet: dict[str, Any], item: dict[str, Any], f_reg: str, f_bld: str) -> None:
    del sdet
    chunk = item.get("columns") or []
    storeys = sorted([s for s in (spec.get("storeys") or []) if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")], key=lambda s: float(s.get("elevation_mm") or 0.0))
    n_st = max(2, len(storeys))
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    n_c = max(1, len(chunk))
    cw = (_sk.WORK_W - (n_c - 1) * 10.0) / n_c

    for ci, col_d in enumerate(chunk):
        bx = _sk.WORK_X0 + ci * (cw + 10.0)
        clip_c = (bx, bot_y, bx + cw, top_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, bot_y, cw, top_y - bot_y, fill=1, stroke=1)

        bx_m, by_m = [int(v) for v in (col_d.get("size_mm") or [200, 300])[:2]]
        _sk.draw_text(c, bx + 8.0, top_y - 16.0, f"CỘT {col_d['mark']} ({bx_m}×{by_m}mm) · {col_d['longitudinal']} · Đai {col_d['stirrup_zone_end']}", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_c, max_w=cw - 16.0, auto_shrink=True)

        # Left track inside card: vertical elevation 1:50 with storey height dims & level flags
        ev_x = bx + 68.0
        ev_y0 = bot_y + 42.0
        ev_h = (top_y - 46.0) - ev_y0
        seg_h = ev_h / n_st
        col_w_p = 28.0
        tot_h_mm = 0
        for si in range(n_st):
            sy = ev_y0 + si * seg_h
            st_it = storeys[si] if si < len(storeys) else {}
            h_mm = int(round(float(st_it.get("height_mm") or 3400.0)))
            elev_m = float(st_it.get("elevation_mm") or tot_h_mm) / 1000.0
            tot_h_mm += h_mm

            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(ev_x - col_w_p * 0.5, sy, col_w_p, seg_h, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(ev_x - 36.0, sy + seg_h - 12.0, 72.0, 12.0, fill=1, stroke=1)
            # Longitudinal bars & dense confinement ticks
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.2)
            c.line(ev_x - col_w_p * 0.5 + 4.5, sy, ev_x - col_w_p * 0.5 + 4.5, sy + seg_h)
            c.line(ev_x + col_w_p * 0.5 - 4.5, sy, ev_x + col_w_p * 0.5 - 4.5, sy + seg_h)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.5)
            for zt in range(4, int(seg_h * 0.25), 5):
                c.line(ev_x - col_w_p * 0.5 + 3.0, sy + zt, ev_x + col_w_p * 0.5 - 3.0, sy + zt)
                c.line(ev_x - col_w_p * 0.5 + 3.0, sy + seg_h - 12.0 - zt, ev_x + col_w_p * 0.5 - 3.0, sy + seg_h - 12.0 - zt)

            _sk.draw_linear_dim_tcvn(c, ev_x - col_w_p * 0.5, sy, ev_x - col_w_p * 0.5, sy + seg_h, -18.0, str(h_mm), f_reg, font_size=4.6, clip_rect=clip_c)
            _sk.draw_level_flag_tcvn(c, ev_x + 38.0, sy, f"{'+' if elev_m > 0 else '±' if elev_m == 0 else ''}{elev_m:.3f}" if elev_m != 0 else "±0.000", f_bld, side="right", font_size=4.6, clip_rect=clip_c)

        _sk.draw_linear_dim_tcvn(c, ev_x - col_w_p * 0.5, ev_y0, ev_x - col_w_p * 0.5, ev_y0 + ev_h, -34.0, f"H={tot_h_mm}", f_reg, font_size=4.7, clip_rect=clip_c)
        _sk.draw_view_header(c, ev_x, ev_y0 - 20.0, f"CỘT {col_d['mark']} DỌC", "1 : 50", f_bld, f_reg=f_reg, clip_rect=clip_c)

        # Right side of card: True-aspect 1:20 cross-sections 1-1, 2-2, 3-3
        sec_cx = bx + cw - 66.0
        for si in range(3):
            scy = top_y - 95.0 - si * 210.0
            if scy - 60.0 < bot_y:
                break
            _draw_col_section_true_aspect(c, sec_cx, scy, bx_m, by_m, int(col_d.get("bar_count") or 4), f_reg, max_box_pt=62.0, clip_rect=clip_c)
            _sk.draw_centred_text(c, sec_cx, scy - 58.0, f"MC {si + 1}-{si + 1} (1:20)", f_bld, 5.2, color_hex="#1D4ED8", region="work", clip_rect=clip_c)


# ---------------------------------------------------------------------------
# 6. Group S3 Elevated Floor Framing, 2-Layer Slab Rebar & Section Cards
# ---------------------------------------------------------------------------
def _compute_slab_bays(spec: dict[str, Any], slab_sid: str, W: float, D: float) -> tuple[list[tuple[float, float, float, float, str]], list[tuple[float, float, float, float]]]:
    """Subdivide floor slab area into real grid-bounded panels, excluding stairwell/skylight voids."""
    x_axes, y_axes, _, _ = _extract_axes_mm(spec)
    slabs = [sl for sl in (spec.get("slabs") or []) if sl.get("storey_id") == slab_sid and sl.get("elevated") is not False]
    if not slabs:
        return [], []
    rx0, ry0, sw, sd = [float(v) for v in (slabs[0].get("rect_mm") or [0.0, 1200.0, W, D - 2200.0])[:4]]
    voids = [tuple(float(v) for v in vr[:4]) for sl in slabs for vr in (sl.get("void_rects_mm") or [])]

    xs = sorted({rx0, rx0 + sw} | {ax["coord_mm"] for ax in x_axes if rx0 + 150.0 < ax["coord_mm"] < rx0 + sw - 150.0})
    ys = sorted({ry0, ry0 + sd} | {ay["coord_mm"] for ay in y_axes if ry0 + 150.0 < ay["coord_mm"] < ry0 + sd - 150.0})

    bays: list[tuple[float, float, float, float, str]] = []
    idx = 1
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            bx, by, bw_b, bd_b = xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]
            if bw_b < 300.0 or bd_b < 300.0:
                continue
            cx_b, cy_b = bx + bw_b * 0.5, by + bd_b * 0.5
            in_void = any(vx <= cx_b <= vx + vw and vy <= cy_b <= vy + vd for vx, vy, vw, vd in voids)
            if in_void:
                continue
            bays.append((bx, by, bw_b, bd_b, f"S1-{idx}"))
            idx += 1
    return bays, voids


def _render_floor_framing(c, spec: dict[str, Any], sdet: dict[str, Any], item: dict[str, Any], f_reg: str, f_bld: str) -> None:
    lv = item["level"]
    lbl_u = lv["label"].upper()
    slab_sid, beam_sid = lv["slab_storey_id"], lv["beam_storey_id"]
    _, _, W, D = _extract_axes_mm(spec)
    top_y = _sk.WORK_Y1 - 24.0
    plan_bot_y = _sk.WORK_Y0 + 225.0

    xform = _make_oriented_struct_plan_transform(W, D, _sk.WORK_X0, plan_bot_y, _sk.WORK_W, top_y - plan_bot_y)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, top_y))
    _draw_oriented_struct_grid_and_dims(c, spec, xform, f_bld, f_reg, placer=placer)

    sl_det = (sdet.get("slab_details") or [{"mark": "S1", "thickness_mm": 120}])[0]
    s_thick = int(sl_det.get("thickness_mm") or 120)
    bays, voids = _compute_slab_bays(spec, slab_sid, W, D)

    # Draw solid slab bays + WC/balcony depressed zones + void cross-hatching
    for bx, by, bw_b, bd_b, bmk in bays:
        px0, py0, pw_p, pl_p = xform["rect"](bx, by, bw_b, bd_b)
        c.setFillColor(colors.HexColor("#EFF6FF"))
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)
        placer.place_tag(c, px0 + pw_p * 0.5, py0 + pl_p * 0.5, f"{bmk}(h={s_thick})", f_bld, 5.1, color_hex="#1E3A8A", draw_leader=False)

    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != slab_sid or not sp.get("rect_mm"):
            continue
        if sp.get("kind") in ("wc", "balcony", "loggia"):
            sx, sy, sw_s, sd_s = [float(v) for v in sp["rect_mm"][:4]]
            px0, py0, pw_p, pl_p = xform["rect"](sx, sy, sw_s, sd_s)
            c.setFillColor(colors.Color(0.75, 0.88, 1.0, alpha=0.45))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setDash(3, 2)
            c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)
            c.setDash()
            drop_txt = "WC -50" if sp.get("kind") == "wc" else "BC -30"
            placer.place_tag(c, px0 + pw_p * 0.5, py0 + pl_p * 0.5, drop_txt, f_bld, 4.8, color_hex="#0369A1", draw_leader=False)

    for vx0, vy0, vw_v, vd_v in voids:
        px0, py0, pw_p, pl_p = xform["rect"](vx0, vy0, vw_v, vd_v)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)
        c.line(px0, py0, px0 + pw_p, py0 + pl_p)
        c.line(px0, py0 + pl_p, px0 + pw_p, py0)
        placer.place_tag(c, px0 + pw_p * 0.5, py0 + pl_p * 0.5, "THÔNG TẦNG", f_bld, 4.9, color_hex="#DC2626", draw_leader=False)

    # Beams supporting this suspended floor (2 parallel lines at true b_mm width)
    bm_mark_map = sdet.get("beam_mark_by_id") or {}
    sc = xform["sc"]
    storey_beams = [
        bm for bm in (spec.get("beams") or [])
        if bm.get("storey_id") == beam_sid or (lv.get("is_roof") and str(bm.get("storey_id", "")).upper().startswith("R"))
    ]
    c.saveState()
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(0.95)
    for bm in storey_beams:
        p1, p2 = xform["pt"](bm["start_mm"][0], bm["start_mm"][1]), xform["pt"](bm["end_mm"][0], bm["end_mm"][1])
        sz = bm.get("size_mm") or [200, 350]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = max(1e-3, math.hypot(dx, dy))
        nx, ny = -dy / L * max(1.6, float(sz[0]) * 0.5 * sc), dx / L * max(1.6, float(sz[0]) * 0.5 * sc)
        c.line(p1[0] + nx, p1[1] + ny, p2[0] + nx, p2[1] + ny)
        c.line(p1[0] - nx, p1[1] - ny, p2[0] - nx, p2[1] - ny)
        mk_b = bm_mark_map.get(bm.get("id", ""), "D1")
        placer.place_tag(c, 0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]), f"{mk_b}({sz[0]}×{sz[1]})", f_reg, 4.6, color_hex="#0F172A")
    c.restoreState()

    # Solid red RC columns from supporting storey
    col_mark_id = sdet.get("column_mark_by_id") or {}
    for col in spec.get("columns") or []:
        if col.get("storey_id") != beam_sid:
            continue
        cc = col.get("center_mm") or [0, 0]
        csz = col.get("size_mm") or [200, 300]
        px0, py0, pw_p, pl_p = xform["rect"](float(cc[0]) - float(csz[0]) * 0.5, float(cc[1]) - float(csz[1]) * 0.5, float(csz[0]), float(csz[1]))
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(px0, py0, max(3.5, pw_p), max(3.5, pl_p), fill=1, stroke=0)

    _sk.draw_view_header(c, xform["ox"] + xform["draw_w"] * 0.5, plan_bot_y + 12.0, f"MẶT BẰNG KẾT CẤU DẦM - {lbl_u}", "1 : 75", f_bld, f_reg=f_reg)

    # Bottom Strip: Beam Schedule + 2 Representative Beam Section Cards
    yb_top = plan_bot_y - 12.0
    tbl_w = 520.0
    _sk.draw_text(c, _sk.WORK_X0, yb_top, f"BẢNG THỐNG KÊ DẦM {lbl_u}", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    bm_tbl = _sk.VectorTable(
        [_sk.TableColumn("Mã", 34.0, "center"), _sk.TableColumn("b×h", 56.0, "center"), _sk.TableColumn("SL", 26.0, "center"), _sk.TableColumn("Thép trên gối", 118.0, "center"), _sk.TableColumn("Thép dưới nhịp", 118.0, "center"), _sk.TableColumn("Đai gối / nhịp", tbl_w - 352.0, "center")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.0, row_pad_y=1.6, max_lines_per_cell=1, min_row_h=11.5,
    )
    bm_dets = sdet.get("beam_details") or []
    bm_tbl.draw_rows_fit(c, _sk.WORK_X0, yb_top - 8.0, _sk.WORK_Y0 + 8.0, [
        {"cells": [b["mark"], f"{b['b_mm']}×{b['h_mm']}", str(b["count"]), b["top_support_total"], b["bot_midspan_total"], f"{b['stirrup_end']} / {b['stirrup_mid']}"]}
        for b in bm_dets[:8]
    ])
    x_cards = _sk.WORK_X0 + tbl_w + 10.0
    cw_c = (_sk.WORK_X1 - x_cards - 8.0) * 0.5
    for bi, b in enumerate(bm_dets[:2]):
        _draw_beam_card_mini(c, x_cards + bi * (cw_c + 8.0), _sk.WORK_Y0 + 8.0, cw_c, yb_top - _sk.WORK_Y0 - 6.0, f"MC DẦM {b['mark']}", int(b["b_mm"]), int(b["h_mm"]), b["top_support_total"], b["bot_midspan_total"], b["stirrup_end"], f_reg, f_bld)


def _render_floor_slab_rebar(c, spec: dict[str, Any], sdet: dict[str, Any], item: dict[str, Any], f_reg: str, f_bld: str) -> None:
    lv = item["level"]
    lbl_u = lv["label"].upper()
    slab_sid, wall_sid = lv["slab_storey_id"], lv["wall_storey_id"]
    _, _, W, D = _extract_axes_mm(spec)
    top_y = _sk.WORK_Y1 - 24.0
    plan_bot_y = _sk.WORK_Y0 + 246.0

    xform = _make_oriented_struct_plan_transform(W, D, _sk.WORK_X0, plan_bot_y, _sk.WORK_W, top_y - plan_bot_y)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, top_y))
    _draw_oriented_struct_grid_and_dims(c, spec, xform, f_bld, f_reg, placer=placer)

    sl_det = (sdet.get("slab_details") or [{"mark": "S1", "thickness_mm": 120, "bottom_mesh": "Ø10a150", "top_support_mesh": "Ø10a150", "top_extend_mm": 850}])[0]
    ext_mm = int(sl_det.get("top_extend_mm") or 850)
    bays, voids = _compute_slab_bays(spec, slab_sid, W, D)

    # Draw bottom X/Y bars (1)(2) & top L/4 cap bars (3)(4) inside EVERY bay!
    for bx, by, bw_b, bd_b, bmk in bays:
        px0, py0, pw_p, pl_p = xform["rect"](bx, by, bw_b, bd_b)
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)
        # Bottom X & Y bars (blue solid + end hooks)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.1)
        ym = py0 + pl_p * 0.5
        xm = px0 + pw_p * 0.5
        c.line(px0 + 4.0, ym, px0 + pw_p - 4.0, ym)
        c.line(px0 + 4.0, ym, px0 + 4.0, ym + 4.0)
        c.line(px0 + pw_p - 4.0, ym, px0 + pw_p - 4.0, ym + 4.0)
        c.line(xm, py0 + 4.0, xm, py0 + pl_p - 4.0)
        c.line(xm, py0 + 4.0, xm + 4.0, py0 + 4.0)
        c.line(xm, py0 + pl_p - 4.0, xm + 4.0, py0 + pl_p - 4.0)
        # Top L/4 cap bars (red dashed) over all 4 edges
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setDash(3, 2)
        cap_x = min(pw_p * 0.26, max(12.0, ext_mm * xform["sc"]))
        cap_y = min(pl_p * 0.26, max(12.0, ext_mm * xform["sc"]))
        c.line(px0 - 4.0, py0 + pl_p * 0.30, px0 + cap_x, py0 + pl_p * 0.30)
        c.line(px0 + pw_p - cap_x, py0 + pl_p * 0.30, px0 + pw_p + 4.0, py0 + pl_p * 0.30)
        c.line(px0 + pw_p * 0.30, py0 - 4.0, px0 + pw_p * 0.30, py0 + cap_y)
        c.line(px0 + pw_p * 0.30, py0 + pl_p - cap_y, px0 + pw_p * 0.30, py0 + pl_p + 4.0)
        c.setDash()
        c.restoreState()
        placer.place_tag(c, xm, ym + 6.0, f"{bmk}:(1)(2)", f_reg, 4.4, color_hex="#1D4ED8", draw_leader=False)

    # Void perimeter trimmer bars (purple)
    for vx0, vy0, vw_v, vd_v in voids:
        px0, py0, pw_p, pl_p = xform["rect"](vx0, vy0, vw_v, vd_v)
        c.saveState()
        c.setStrokeColor(colors.HexColor("#7C3AED"))
        c.setLineWidth(1.4)
        c.rect(px0 - 3.0, py0 - 3.0, pw_p + 6.0, pl_p + 6.0, fill=0, stroke=1)
        c.restoreState()
        placer.place_tag(c, px0 + pw_p * 0.5, py0 + pl_p * 0.5, "2Ø12 VIỀN LỖ", f_bld, 4.5, color_hex="#7C3AED", draw_leader=False)

    # Under-wall extra bars (amber bold) for walls standing on this slab
    c.saveState()
    c.setStrokeColor(colors.HexColor("#D97706"))
    c.setLineWidth(1.8)
    for w in (spec.get("walls") or []):
        if w.get("storey_id") == wall_sid:
            p1, p2 = xform["pt"](*w["start_mm"]), xform["pt"](*w["end_mm"])
            c.line(*p1, *p2)
    c.restoreState()

    _sk.draw_view_header(c, xform["ox"] + xform["draw_w"] * 0.5, plan_bot_y + 12.0, f"MẶT BẰNG THÉP SÀN 2 LỚP {lbl_u}", "1 : 75", f_bld, f_reg=f_reg)

    # Bottom Strip: Slab Panel Table + 1:20 Under-wall Extra Rebar Section + Slab Notes
    yb_top = plan_bot_y - 12.0
    w_tbl, w_sec = 460.0, 265.0
    x_sec = _sk.WORK_X0 + w_tbl + 10.0
    x_not = x_sec + w_sec + 10.0
    w_not = _sk.WORK_X1 - x_not

    _sk.draw_text(c, _sk.WORK_X0, yb_top, f"1. BẢNG THÉP CÁC Ô BẢN {lbl_u}", f_bld, 6.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    sl_tbl = _sk.VectorTable(
        [_sk.TableColumn("Ô sàn", 44.0, "center"), _sk.TableColumn("lx×ly (mm)", 86.0, "center"), _sk.TableColumn("h", 30.0, "center"), _sk.TableColumn("Dưới X/Y (1)(2)", 125.0, "center"), _sk.TableColumn("Mũ trên (3)(4)", w_tbl - 285.0, "center")],
        font_reg=f_reg, font_bld=f_bld, font_size=4.9, row_pad_y=1.5, max_lines_per_cell=1, min_row_h=11.0,
    )
    sl_tbl.draw_rows_fit(c, _sk.WORK_X0, yb_top - 8.0, _sk.WORK_Y0 + 8.0, [
        {"cells": [bmk, f"{int(round(bw_b))}×{int(round(bd_b))}", str(sl_det.get("thickness_mm", 120)), sl_det["bottom_mesh"], f"{sl_det['top_support_mesh']} (L/4={ext_mm})"]}
        for _, _, bw_b, bd_b, bmk in bays[:8]
    ])

    # Middle: 1:20 Section of Under-Wall Extra Rebar (2Ø12 for 200mm wall, 1Ø12 for 100mm wall)
    clip_sec = (x_sec, _sk.WORK_Y0 + 8.0, x_sec + w_sec, yb_top)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(x_sec, _sk.WORK_Y0 + 8.0, w_sec, yb_top - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    _sk.draw_text(c, x_sec + 8.0, yb_top - 12.0, "2. MC 1:20 THÉP DƯỚI TƯỜNG (2Ø12 / 1Ø12)", f_bld, 5.8, color_hex="#B45309", region="work", clip_rect=clip_sec, max_w=w_sec - 16.0, auto_shrink=True)
    sy_sl = _sk.WORK_Y0 + 54.0
    _sk.draw_material_hatch_box(c, x_sec + 18.0, sy_sl, w_sec - 36.0, 22.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, x_sec + 68.0, sy_sl + 22.0, 32.0, 72.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, x_sec + 178.0, sy_sl + 22.0, 18.0, 72.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    c.setFillColor(colors.HexColor("#DC2626"))
    c.circle(x_sec + 76.0, sy_sl + 6.0, 2.5, fill=1, stroke=0)
    c.circle(x_sec + 92.0, sy_sl + 6.0, 2.5, fill=1, stroke=0)
    c.circle(x_sec + 187.0, sy_sl + 6.0, 2.5, fill=1, stroke=0)
    _sk.draw_centred_text(c, x_sec + 84.0, sy_sl + 102.0, "TƯỜNG 200 (2Ø12)", f_bld, 4.9, color_hex="#B45309", region="work", clip_rect=clip_sec)
    _sk.draw_centred_text(c, x_sec + 187.0, sy_sl + 102.0, "TƯỜNG 100 (1Ø12)", f_bld, 4.9, color_hex="#B45309", region="work", clip_rect=clip_sec)

    # Right: Slab notes
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(x_not, _sk.WORK_Y0 + 8.0, w_not, yb_top - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    _sk.draw_text(c, x_not + 6.0, yb_top - 12.0, "3. GHI CHÚ THÉP SÀN", f_bld, 5.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=(x_not, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, yb_top))
    for ni, nt in enumerate([
        f"• Lớp dưới (1)(2): {sl_det['bottom_mesh']}, bẻ móc 90mm vào dầm.",
        f"• Mũ gối (3)(4): {sl_det['top_support_mesh']}, vươn L/4={ext_mm}mm.",
        "• Kê con kê M300 + chân chó Ø8a1000 giữ lớp trên.",
        "• Dưới tường xây không dầm tăng cường 2Ø12 / 1Ø12.",
    ]):
        for wi, wl in enumerate(_sk.wrap_text_exact(nt, f_reg, 5.0, w_not - 12.0, max_lines=2)):
            _sk.draw_text(c, x_not + 6.0, yb_top - 28.0 - ni * 28.0 - wi * 10.0, wl, f_reg, 5.0, region="work", clip_rect=(x_not, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, yb_top))


def _render_beam_slab_sec_cards(c, spec: dict[str, Any], sdet: dict[str, Any], f_reg: str, f_bld: str) -> None:
    prof = derive_project_dossier_profile(spec)
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    bm_dets = sdet.get("beam_details") or []
    sl_det = (sdet.get("slab_details") or [{"bottom_mesh": "Ø10a150", "top_support_mesh": "Ø10a150", "thickness_mm": prof["ground_slab_thk_mm"]}])[0]

    # Top 60%: Beam section cards grid
    mid_y = bot_y + (top_y - bot_y) * 0.40
    n_b = max(1, min(4, len(bm_dets)))
    cw = (_sk.WORK_W - (n_b - 1) * 10.0) / n_b
    for bi, bm in enumerate(bm_dets[:4]):
        bx = _sk.WORK_X0 + bi * (cw + 10.0)
        clip_b = (bx, mid_y + 8.0, bx + cw, top_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, mid_y + 8.0, cw, top_y - (mid_y + 8.0), fill=1, stroke=1)
        _sk.draw_text(c, bx + 8.0, top_y - 16.0, f"THẺ MC DẦM {bm['mark']} ({bm['b_mm']}×{bm['h_mm']})", f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_b, max_w=cw - 16.0, auto_shrink=True)
        _sd._draw_beam_section_box(
            c, bx + 36.0, mid_y + (top_y - mid_y) * 0.52,
            int(bm["b_mm"]), int(bm["h_mm"]),
            bm["top_support_total"], bm["bot_midspan_total"], bm["stirrup_end"],
            f"MC {bm['mark']} (1 : 10)", f_reg, f_bld,
            scale_pt_per_mm=0.22, show_flange=True, clip_rect=clip_b,
        )

    # Bottom 40%: Slab Drop / Edge Joint Sections adaptive to actual building features
    left_card = (
        ("MC SÀN ÂM WC HẠ CỐT -50MM (1 : 15)", -50)
        if (prof["has_wc"] and prof["has_any_suspended_rc_slab"])
        else ("MC NỀN TRỆT & ĐÀ KIỀNG BIÊN LIÊN KẾT (1 : 15)", 0)
    )
    if prof["has_balcony"] and prof["has_any_suspended_rc_slab"]:
        right_card = ("MC SÀN BAN CÔNG HẠ CỐT -30MM (1 : 15)", -30)
    elif prof["has_any_suspended_rc_slab"]:
        right_card = ("MC SÀN BIÊN & DẦM BO MẶT NGOÀI (1 : 15)", 0)
    else:
        right_card = ("MC DẦM GIẰNG ĐỈNH TƯỜNG & LIÊN KẾT BIÊN (1 : 15)", 0)

    hw = (_sk.WORK_W - 12.0) * 0.5
    for si, (ttl, drop_mm) in enumerate((left_card, right_card)):
        sx0 = _sk.WORK_X0 + si * (hw + 12.0)
        clip_s = (sx0, bot_y, sx0 + hw, mid_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(sx0, bot_y, hw, mid_y - bot_y, fill=1, stroke=1)
        _sk.draw_text(c, sx0 + 10.0, mid_y - 16.0, ttl, f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_s, max_w=hw - 20.0, auto_shrink=True)

        y_sl = bot_y + 115.0
        _sk.draw_material_hatch_box(c, sx0 + 28.0, y_sl, 170.0, 26.0, "rc", bg_hex="#F1F5F9", stroke_hex="#0F172A")
        _sk.draw_material_hatch_box(c, sx0 + 198.0, y_sl - 46.0, 36.0, 72.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
        drop_pt = 12.0 if drop_mm == -50 else (8.0 if drop_mm == -30 else 0.0)
        _sk.draw_material_hatch_box(c, sx0 + 234.0, y_sl - drop_pt, 185.0, 24.0, "rc", bg_hex="#E0F2FE", stroke_hex="#0284C7")
        c.saveState()
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.3)
        c.line(sx0 + 34.0, y_sl + 5.0, sx0 + 226.0, y_sl + 5.0)
        c.line(sx0 + 206.0, y_sl - drop_pt + 5.0, sx0 + 412.0, y_sl - drop_pt + 5.0)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.line(sx0 + 140.0, y_sl + 20.0, sx0 + 228.0, y_sl + 20.0)
        c.restoreState()
        cap_txt = (
            f"• Lớp dưới: {sl_det['bottom_mesh']} · Mũ gối: {sl_det['top_support_mesh']} · Hạ cốt {drop_mm}mm neo dầm >= 35d."
            if drop_mm < 0
            else f"• Thép liên kết: {sl_det['bottom_mesh']} · Neo vào dầm/đà kiềng >= 35d · Bê tông {prof['concrete_code']}."
        )
        _sk.draw_text(c, sx0 + 14.0, bot_y + 24.0, cap_txt, f_reg, 5.5, region="work", clip_rect=clip_s, max_w=hw - 28.0, auto_shrink=True)


# ---------------------------------------------------------------------------
# 7. Unified Single-Sheet Dispatcher & Dossier Entrypoint
# ---------------------------------------------------------------------------
def render_single_struct_sheet_item(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    plan: list[dict[str, Any]],
    sdet: dict[str, Any],
    prelim_bbs: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    rev_dir: str | None = None,
) -> str:
    """Render any single `KC-*` sheet from `plan` (used by both full dossier & <2s cold single-sheet renderer)."""
    _draw_struct_tb(c, spec, item, bbs_info, f_reg, f_bld)
    kind = str(item.get("kind") or "")

    if kind == "COVER_TOC":
        _render_kc00_cover_toc(c, spec, sdet, plan, f_reg, f_bld)
    elif kind == "GENERAL_NOTES":
        _render_kc01_general_notes(c, spec, sdet, bbs_info, f_reg, f_bld)
    elif kind == "GUIDE_TABLES":
        _render_kc02_guide_tables(c, spec, plan, f_reg, f_bld)
    elif kind == "FRAME_3D":
        _render_kc03_frame_3d(c, spec, f_reg, f_bld, rev_dir)
    elif kind == "FOUND_PLAN":
        _render_kc04_found_plan(c, spec, sdet, f_reg, f_bld)
    elif kind == "TIE_BEAM_SECS":
        _render_kc05_tie_beam_secs(c, spec, sdet, f_reg, f_bld)
    elif kind == "FOUND_3D":
        _render_kc06_found_3d(c, spec, sdet, f_reg, f_bld)
    elif kind == "FOOTING_DETAIL":
        _sd.render_footing_detail_sheet(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "FOOTING_REBAR_3D":
        _sd.render_footing_rebar_3d_sheet(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "STRIP_WALL_FOOTING":
        _sd.render_strip_wall_footing_sheet(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "COL_PLAN":
        _render_col_plan(c, spec, sdet, f_reg, f_bld)
    elif kind == "COL_SEC_MATRIX":
        _render_col_sec_matrix(c, spec, sdet, f_reg, f_bld)
    elif kind == "COL_ELEV":
        _render_col_elev_sheet(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "FLOOR_FRAMING":
        _render_floor_framing(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "FLOOR_SLAB_REBAR":
        _render_floor_slab_rebar(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "BEAM_SLAB_SEC_CARDS":
        _render_beam_slab_sec_cards(c, spec, sdet, f_reg, f_bld)
    elif kind == "BEAM_DETAIL":
        _sd.render_beam_detail_sheet(c, spec, sdet, item, f_reg, f_bld)
    elif kind == "CANTILEVER_DETAIL":
        _sd.render_cantilever_detail_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "STAIR_SECTIONS":
        _sd.render_stair_sections_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "STAIR_PLAN":
        _sd.render_stair_plan_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "LINTEL_STIFFENER":
        _sd.render_lintel_stiffener_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "SEPTIC_RC":
        _sd.render_septic_rc_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "ROOF_STEEL_PLAN":
        _sd.render_roof_steel_plan_sheet(c, spec, sdet, f_reg, f_bld, _draw_oriented_struct_grid_and_dims, _make_oriented_struct_plan_transform)
    elif kind == "ROOF_STEEL_DETAILS":
        _sd.render_roof_steel_details_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "ROOF_FLAT_RC":
        _sd.render_roof_flat_rc_sheet(c, spec, sdet, f_reg, f_bld)
    elif kind == "BBS_PAGE":
        _sbbs.render_bbs_page_sheet(c, spec, item, bbs_info, prelim_bbs, f_reg, f_bld)
    elif kind == "SUMMARY_DASHBOARD":
        item["_summary_matrix_total_kg"] = _sbbs.render_summary_dashboard_sheet(c, spec, sdet, bbs_info, prelim_bbs, f_reg, f_bld)

    c.showPage()
    return str(item.get("code") or "KC-00")


def generate_struct_dossier_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    out_dir: str,
    *,
    mode: str = "full",
    rev_dir: str | None = None,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate full `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` (`KC-00..KC-NN` + `S100..S110` cross-refs)."""
    import os
    from ..drawings_2d import _register_pdf_fonts

    del qto_data, est_data
    os.makedirs(out_dir, exist_ok=True)
    if not f_reg or not f_bld:
        f_reg, f_bld = _register_pdf_fonts()

    work_spec = copy.deepcopy(spec)
    compute_structural_detailing(work_spec)
    sdet = work_spec.get("structural_detailing") or {}
    prelim_bbs = work_spec.get("prelim_rebar_bbs") or compute_prelim_rebar_bbs(work_spec)
    bbs_info = compute_approved_bbs(work_spec)

    plan = plan_struct_sheets(work_spec, mode=mode)
    eff_rev_dir = rev_dir or (
        os.path.dirname(os.path.abspath(out_dir))
        if os.path.basename(os.path.abspath(out_dir)).lower() == "drawings"
        else os.path.abspath(out_dir)
    )

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Ket_Cau_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    codes: list[str] = []
    summary_kg = 0.0
    for item in plan:
        sc = render_single_struct_sheet_item(
            c, work_spec, item, plan, sdet, prelim_bbs, bbs_info, f_reg, f_bld, rev_dir=eff_rev_dir,
        )
        codes.append(sc)
        if "_summary_matrix_total_kg" in item:
            summary_kg = float(item["_summary_matrix_total_kg"])
    c.save()

    scale_log = [{"sheet_code": it["code"], "scale": it["scale"], "page": it["sheet_index"]} for it in plan]
    legacy_plans = [it["legacy_alias"] for it in plan if str(it.get("legacy_alias", "")).startswith("S10")]

    return {
        "pdf_path": pdf_path,
        "sheet_count": len(codes),
        "sheet_codes": codes,
        "sheet_plan": plan,
        "legacy_plan_codes": legacy_plans,
        "sheet_scale_log": scale_log,
        "ledger": ledger,
        "ledger_audit": ledger.audit_all(),
        "prelim_rebar_bbs_total_kg": prelim_bbs.get("total_mass_kg_prelim", 0.0),
        "summary_matrix_total_kg": summary_kg,
        "bbs_approved": bool(bbs_info.get("approved")),
    }


__all__ = [
    "extract_elevated_structural_levels",
    "generate_struct_dossier_pdf",
    "plan_struct_sheets",
    "render_single_struct_sheet_item",
]
