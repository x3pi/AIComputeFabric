"""Core Architectural A3 Landscape Dossier (`KT-01..KT-NN`, Canonical Sequential Planner & Groups 0-5).

Covers:
- Group 0: `KT-01` Cover + 2-Column TOC (up to 88+ sheets/page) + 3D Perspective Thumbnail + Metrics;
           `KT-02` 4-Column TCVN 5570 Graphic Legend (10 Notes, 16 Abbreviations + 6 Lineweights,
           12 Vector Material Hatches, 14 Live CAD Graphic Symbols).
- Group 1: 45° Exterior Perspectives (`KT-03`, `KT-04`), Exploded Storeys (`KT-05`),
           Colored Functional Plans (`KT-06`), Site Masterplan 1:100 (`KT-07`),
           Technical Gate Plan & `C1` Elevation (`KT-08`) + Fence Elevation & Foundation `MC A-A` (`KT-09`).
- Group 2: Per-Storey Thematic Plans (`ARCH` with 45° brick wall hatch, `(Đn)/(Sn)` bubbles, typed
           dynamic cross-refs, on-sheet legend & compass rose; `ISO`; `FURN`; `WALL` with `<2t>/<1t>`;
           `TILE` with `⊕` origin & `⊗` drain slope; `DOOR` with canonical `Đn/Sn` & detail sheet refs;
           `CEIL`) + Building Furniture Schedule + Detailed Roof Plan.
- Group 3: 4 Separate A3 Elevations (with `(Đn)/(Sn)` bubbles & storey level flags) +
           2 Distinct Dynamic Facade Wall-Section Sheets (100% driven by `spec['storeys']`) +
           Transverse Cross-Sections (`MC ..`).
- Groups 4 & 5: Delegated via `arch_details` & `opening_details`.
"""
from __future__ import annotations

import copy
import math
import os
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..cad_symbols_2d import (
    door_hinge_frame,
    draw_door_swing_pdf,
    draw_fixture_symbol_pdf,
    draw_level_marker_pdf,
)
from ..drawings_2d import _register_pdf_fonts, opening_mark_map, opening_schedule_rows
from ..elevations_2d import elevation_scene, section_planes, section_scene
from ..kit.vn_gate_fence import compile_vn_gate_fence
from ..lib_store import load_catalog
from ..mep_drawings.canvas_kit import group_typical_storeys
from ..mep_drawings.iso3d_vector import _draw_iso_box, _iso_project
from . import arch_details as _ad
from . import opening_details as _od
from . import render_bridge as _rb
from . import sheet_kit as _sk
from .dossier_standard import derive_project_dossier_profile

_TOC_CAPACITY_SINGLE_PAGE = 88


def _fmt_elev_m(elev_mm: float) -> str:
    val = float(elev_mm or 0.0) / 1000.0
    if abs(val) < 1e-4:
        return "±0.000"
    return f"{'+' if val > 0 else ''}{val:.3f}"


def hydrate_arch_finishes(spec: dict[str, Any]) -> dict[str, Any]:
    """Non-destructively populate `floor_finishes` and `ceiling_zones` from `spaces` if missing."""
    work = copy.deepcopy(spec)
    spaces = work.get("spaces") or []

    if not work.get("floor_finishes"):
        finishes: list[dict[str, Any]] = []
        for sp in spaces:
            kind = str(sp.get("kind") or "").lower()
            nm = str(sp.get("name") or "").lower()
            if kind in ("courtyard", "yard", "driveway", "garden"):
                code, tile, desc = "S-SAN", "300×300", "Đá cubic / gạch sân chống trơn"
                slope = 1.5
            elif kind in ("wc", "bath", "toilet") or "wc" in nm or "vệ sinh" in nm:
                code, tile, desc = "ST4", "300×600", "Gạch porcelain nhám chống trơn WC + Chống thấm 2 lớp"
                slope = 2.0
            elif kind in ("balcony", "terrace", "loggia") or "ban công" in nm or "sân" in nm:
                code, tile, desc = "ST3", "300×600", "Gạch chống trơn ngoài trời + Chống thấm sê-nô"
                slope = 1.5
            elif kind in ("bedroom", "master_bedroom") or "ngủ" in nm:
                code, tile, desc = "ST2", "150×900", "Sàn gỗ công nghiệp 12mm chống ẩm AC4"
                slope = 0.0
            else:
                code, tile, desc = "ST1", "800×800", "Gạch porcelain bóng kính 800×800, mạch 2mm"
                slope = 0.0
            finishes.append({
                "space_id": sp.get("id", ""),
                "storey_id": sp.get("storey_id", "F1"),
                "space_name": sp.get("name", ""),
                "code": code,
                "tile_mm": tile,
                "grout_mm": 2,
                "start_corner": "SW",
                "slope_pct": slope,
                "substrate_layers": desc,
            })
        work["floor_finishes"] = finishes

    if not work.get("ceiling_zones"):
        zones: list[dict[str, Any]] = []
        storeys = {s.get("id"): float(s.get("height_mm") or 3400.0) for s in (work.get("storeys") or [])}
        for sp in spaces:
            kind = str(sp.get("kind") or "").lower()
            if kind in ("courtyard", "yard", "driveway", "garden"):
                continue
            sid = sp.get("storey_id", "F1")
            st_h = storeys.get(sid, 3400.0)
            is_wet = kind in ("wc", "bath", "toilet", "balcony")
            ctype = "Trần thạch cao chống ẩm" if is_wet else "Trần thạch cao giật cấp hắt LED"
            drop_mm = 350 if is_wet else 250
            rect = sp.get("rect_mm") or [0, 0, 3500, 3500]
            perim_m = round(2.0 * (float(rect[2]) + float(rect[3])) / 1000.0, 1)
            zones.append({
                "space_id": sp.get("id", ""),
                "storey_id": sid,
                "space_name": sp.get("name", ""),
                "ceiling_type": ctype,
                "height_clear_mm": int(max(2400, st_h - drop_mm)),
                "drop_mm": drop_mm,
                "cove_led_m": 0.0 if is_wet else round(perim_m * 0.75, 1),
                "frame_spacing_mm": "406×800",
                "gyproc_board_mm": 9,
            })
        work["ceiling_zones"] = zones
    return work


def _occupied_storeys(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    raw = [
        s for s in sorted((spec.get("storeys") or []), key=lambda x: float(x.get("elevation_mm") or 0.0))
        if not str(s.get("id", "")).upper().startswith("R") and not s.get("is_roof")
    ]
    if mode == "compact":
        groups = [g for g in group_typical_storeys(spec) if not g.get("is_roof")]
        rep_ids = {g["rep_id"] for g in groups}
        filtered = [s for s in raw if s.get("id") in rep_ids]
        return filtered or raw
    return raw


def _has_gate_or_front_yard(spec: dict[str, Any]) -> bool:
    return bool(derive_project_dossier_profile(spec)["has_gate_fence"])


def plan_arch_sheets(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    """Dynamically plan architectural drawing sheets with strictly sequential `KT-01 .. KT-NN` numbering."""
    prof = derive_project_dossier_profile(spec)
    occ = _occupied_storeys(spec, mode=mode)
    exploded_title = (
        "PHỐI CẢNH TÁCH LỚP MÁI & KHÔNG GIAN TẦNG TRỆT"
        if prof["is_single_storey"]
        else "PHỐI CẢNH TÁCH TẦNG THEO TRỤC Z"
    )
    color_plan_title = (
        "MẶT BẰNG PHỐI MÀU CÔNG NĂNG TẦNG TRỆT"
        if prof["is_single_storey"]
        else "MẶT BẰNG PHỐI MÀU CÔNG NĂNG CÁC TẦNG"
    )
    items: list[dict[str, Any]] = [
        {"title": "BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC", "group": "G0", "kind": "COVER_TOC", "toc_page": 0, "scale": "Không TL"},
        {"title": "KÝ HIỆU CHUNG, TỪ VIẾT TẮT & HATCH VẬT LIỆU", "group": "G0", "kind": "LEGEND_SYMBOLS", "scale": "Không TL"},
        {"title": "PHỐI CẢNH TỔNG THỂ 45° GÓC TRÁI", "group": "G1", "kind": "AXON_VIEW", "view_name": "persp_45_left", "scale": "Phối cảnh"},
        {"title": "PHỐI CẢNH TỔNG THỂ 45° GÓC PHẢI", "group": "G1", "kind": "AXON_VIEW", "view_name": "persp_45_right", "scale": "Phối cảnh"},
        {"title": exploded_title, "group": "G1", "kind": "AXON_VIEW", "view_name": "exploded_storeys", "scale": "Trục đo"},
        {"title": color_plan_title, "group": "G1", "kind": "PLAN_COLOR", "scale": "Theo BV"},
        {"title": "MẶT BẰNG TỔNG THỂ KHU ĐẤT & CHỈ TIÊU KT", "group": "G1", "kind": "SITE_PLAN", "scale": "1 : 100"},
    ]
    if _has_gate_or_front_yard(spec):
        items.append({
            "title": "CHI TIẾT MẶT BẰNG ĐỊNH VỊ & MẶT ĐỨNG CỔNG CHÍNH C1",
            "group": "G1",
            "kind": "GATE_PLAN_ELEV",
            "scale": "1 : 50 / 1 : 25",
        })
        if mode != "permit":
            items.append({
                "title": "CHI TIẾT MẶT ĐỨNG TƯỜNG RÀO & MẶT CẮT MÓNG RÀO A-A",
                "group": "G1",
                "kind": "FENCE_ELEV_SEC",
                "scale": "1 : 25 / 1 : 20",
            })

    thematic = [
        ("ARCH", "MẶT BẰNG KIẾN TRÚC", "1 : 75"),
        ("ISO", "PHỐI CẢNH CẮT LỚP 3D", "Trục đo"),
        ("FURN", "MẶT BẰNG BỐ TRÍ NỘI THẤT & THIẾT BỊ", "1 : 75"),
        ("WALL", "MẶT BẰNG ĐỊNH VỊ TƯỜNG XÂY & BÓC TƯỜNG", "1 : 75"),
        ("TILE", "MẶT BẰNG LÁT SÀN & DỐC THOÁT NƯỚC", "1 : 75"),
        ("DOOR", "MẶT BẰNG ĐỊNH VỊ CỬA ĐI - CỬA SỔ", "1 : 75"),
        ("CEIL", "MẶT BẰNG TRẦN THẠCH CAO & BỐ TRÍ ĐÈN", "1 : 75"),
    ]
    for st in occ:
        sid = st.get("id", "F1")
        st_lbl = str(st.get("name_vi") or st.get("name") or sid).upper()
        for kind, title_vi, sc in thematic:
            if mode == "permit" and kind not in ("ARCH", "WALL"):
                continue
            items.append({
                "title": f"{title_vi} — {st_lbl}",
                "group": "G2",
                "storey_id": sid,
                "kind": kind,
                "scale": sc,
            })

    items.append({
        "title": "BẢNG THỐNG KÊ NỘI THẤT & THIẾT BỊ TOÀN NHÀ",
        "group": "G2",
        "kind": "FURN_SCHED",
        "scale": "Bảng TK",
    })
    if mode != "permit":
        items.append({
            "title": "PHỐI CẢNH NỘI THẤT 3D CÁC KHÔNG GIAN CHÍNH",
            "group": "G2",
            "kind": "INTERIOR_PERSP",
            "scale": "Phối cảnh 3D",
        })
    items.append({
        "title": "MẶT BẰNG MÁI & HỆ THOÁT NƯỚC MÁI CHI TIẾT",
        "group": "G2",
        "kind": "ROOF",
        "scale": "1 : 75",
        "legacy_alias": "KT-02B",
    })

    elev_sides = [
        ("front", f"MẶT ĐỨNG CHÍNH (TRỤC {prof['front_axis_span']})"),
        ("right", f"MẶT ĐỨNG BÊN PHẢI (TRỤC {prof['right_axis_span']})"),
        ("rear", f"MẶT ĐỨNG SAU (TRỤC {prof['rear_axis_span']})"),
        ("left", f"MẶT ĐỨNG BÊN TRÁI (TRỤC {prof['left_axis_span']})"),
    ]
    for side, nm in elev_sides:
        it_el: dict[str, Any] = {"title": nm, "group": "G3", "kind": "ELEV", "side": side, "scale": "1 : 75"}
        if side == "front":
            it_el["legacy_alias"] = "KT-05"
        items.append(it_el)

    items.append({
        "title": "KHAI TRIỂN MẶT CẮT TƯỜNG MẶT TIỀN QUA TRỤC SẢNH & CỬA CHÍNH",
        "group": "G3",
        "kind": "WALL_SEC",
        "idx": 0,
        "scale": "1 : 25",
    })
    ws2_title = (
        "KHAI TRIỂN MẶT CẮT TƯỜNG BAN CÔNG, GỜ NƯỚC & LAM CHẮN NẮNG"
        if (prof["has_balcony"] or prof["has_louvers"])
        else "KHAI TRIỂN MẶT CẮT TƯỜNG NGOÀI, BẬU CỬA SỔ & DIỀM MÁI THU NƯỚC"
    )
    items.append({
        "title": ws2_title,
        "group": "G3",
        "kind": "WALL_SEC",
        "idx": 1,
        "scale": "1 : 25",
    })

    sec_planes = section_planes(spec) or [("1-1", 2500.0, "qua cầu thang"), ("2-2", 7500.0, "qua phòng chính")]
    for si, sp_item in enumerate(sec_planes[:3]):
        lbl_sec = f"MẶT CẮT {sp_item[0]}" if isinstance(sp_item, (list, tuple)) and len(sp_item) > 0 else f"MẶT CẮT {si + 1}-{si + 1}"
        it_sec: dict[str, Any] = {
            "title": f"{lbl_sec} QUA NHÀ & CẤU TẠO SÀN",
            "group": "G3",
            "kind": "SECTION",
            "idx": si,
            "section_label": str(sp_item[0]) if isinstance(sp_item, (list, tuple)) and sp_item else f"{si + 1}-{si + 1}",
            "y_cut_mm": float(sp_item[1]) if isinstance(sp_item, (list, tuple)) and len(sp_item) > 1 else 4500.0,
            "scale": "1 : 75",
        }
        if si == 0:
            it_sec["legacy_alias"] = "KT-06"
        items.append(it_sec)

    cat_items = (load_catalog() or {}).get("items") or {}
    g45 = _ad.plan_group4_and_5_sheets(spec, cat_items, 1, mode=mode)
    items.extend(g45)

    # Insert sequential TOC continuation sheet (no letter suffixes!) only if total > 88 sheets
    if len(items) > _TOC_CAPACITY_SINGLE_PAGE:
        n_extra = (len(items) - 1) // _TOC_CAPACITY_SINGLE_PAGE
        for ep in range(n_extra):
            items.insert(
                1 + ep,
                {
                    "title": f"BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC (TIẾP TRANG {ep + 2})",
                    "group": "G0",
                    "kind": "COVER_TOC",
                    "toc_page": ep + 1,
                    "scale": "Không TL",
                },
            )

    # Canonical sequential numbering KT-01 .. KT-NN
    for idx, item in enumerate(items, start=1):
        item["code"] = f"KT-{idx:02d}"
        item["sheet_index"] = idx
    return items


def _draw_arch_tb(
    c,
    spec: dict[str, Any],
    code: str,
    title: str,
    scale_str: str,
    f_reg: str,
    f_bld: str,
    *,
    sheet_index: int = 1,
    total_sheets: int = 1,
    company_dir: str | None = None,
    legacy_code: str = "",
) -> None:
    del legacy_code  # Strict One Canonical Sheet Code Per Page (never printed in title block)
    meta = _sk.SheetMeta(
        code=code,
        title=title,
        discipline="Kiến trúc",
        scale_str=scale_str,
        sheet_index=sheet_index,
        total_sheets=total_sheets,
        stage="TK THI CÔNG",
        spec_notes=[
            "• PHẦN KIẾN TRÚC (TCVN 5671:2012)",
            "• Đơn vị kích thước: milimét (mm)",
            "• Cao độ tính theo mét (m), ±0.000 cốt nền T1",
            "• Đồng bộ OpenBIM IFC4 <-> BOQ <-> 3D",
        ],
        rev_rows=[("01", "Auto-BIM", f"Hồ sơ kiến trúc ({code})")],
        approval_status="PRELIM",
    )
    _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld, company_dir=company_dir)


def _plan_xform(W: float, D: float, vx: float, vy: float, vw: float, vh: float, pad: float = 68.0):
    sc = min((vw - 2.0 * pad) / max(1000.0, W), (vh - 2.0 * pad) / max(1000.0, D))
    ox = vx + (vw - W * sc) * 0.5
    oy = vy + (vh - D * sc) * 0.5

    def _pt(x_mm: float, y_mm: float) -> tuple[float, float]:
        return ox + x_mm * sc, oy + y_mm * sc

    return _pt, ox, oy, sc


def _axis_coord_mm(ax: dict[str, Any], default: float = 0.0) -> float:
    if ax.get("coord_mm") is not None:
        return float(ax["coord_mm"])
    if ax.get("pos_mm") is not None:
        return float(ax["pos_mm"])
    return default


def _draw_grid_and_3tier(
    c,
    spec: dict[str, Any],
    pt_fn,
    ox: float,
    oy: float,
    sc: float,
    f_reg: str,
    f_bld: str,
    placer: _sk.SmartTagPlacer | None = None,
) -> tuple[float, float]:
    grids = spec.get("grids") or {}
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    raw_x = grids.get("x_axes") or [{"label": "A", "coord_mm": 0.0}, {"label": "B", "coord_mm": W}]
    raw_y = grids.get("y_axes") or [{"label": "1", "coord_mm": 0.0}, {"label": "2", "coord_mm": D}]
    x_axes = [{"label": str(a.get("label") or ""), "coord_mm": _axis_coord_mm(a)} for a in raw_x]
    y_axes = [{"label": str(a.get("label") or ""), "coord_mm": _axis_coord_mm(a)} for a in raw_y]

    x0, y0 = pt_fn(0.0, 0.0)
    x1, y1 = pt_fn(W, D)
    c.saveState()
    c.setStrokeColor(colors.HexColor(_sk.Palette.GRID))
    c.setLineWidth(_sk.PenWeights.GRID_AXIS)
    c.setDash([6, 2, 1, 2], 0)
    for ax in x_axes:
        px, _ = pt_fn(ax["coord_mm"], 0.0)
        c.line(px, y0 - 6.0, px, y1 + 10.0)
    for ay in y_axes:
        _, py = pt_fn(0.0, ay["coord_mm"])
        c.line(x0 - 6.0, py, x1 + 10.0, py)
    c.setDash()
    # Grid axis bubbles at top (X axes) and right (Y axes)
    c.setLineWidth(0.55)
    last_bx = -1e9
    for ax in x_axes:
        px, _ = pt_fn(ax["coord_mm"], 0.0)
        if px - last_bx < 14.0:
            continue
        by_b = y1 + 16.5
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor(_sk.Palette.INK))
        c.circle(px, by_b, 6.2, fill=1, stroke=1)
        box = _sk.draw_centred_text(c, px, by_b - 1.9, ax["label"], f_bld, 4.9, region="work")
        if placer is not None:
            placer.register_obstacle(px - 7.0, by_b - 7.0, px + 7.0, by_b + 7.0)
            placer.placed.append(box)
        last_bx = px
    last_by = -1e9
    for ay in y_axes:
        _, py = pt_fn(0.0, ay["coord_mm"])
        if py - last_by < 14.0:
            continue
        bx_b = x1 + 16.5
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor(_sk.Palette.INK))
        c.circle(bx_b, py, 6.2, fill=1, stroke=1)
        box = _sk.draw_centred_text(c, bx_b, py - 1.9, ay["label"], f_bld, 4.9, region="work")
        if placer is not None:
            placer.register_obstacle(bx_b - 7.0, py - 7.0, bx_b + 7.0, py + 7.0)
            placer.placed.append(box)
        last_by = py
    c.restoreState()
    _sk.draw_3tier_dims_tcvn(c, ox, oy, W, D, sc, x_axes, y_axes, f_reg, placer=placer)
    return W, D


def _draw_storey_shell(
    c,
    spec: dict[str, Any],
    sid: str,
    pt_fn,
    sc: float,
    *,
    faded: bool = False,
    hatch_walls: bool = False,
    highlight_walls: bool = False,
    highlight_openings: bool = False,
    mark_map: dict[str, str] | None = None,
    show_opening_marks: bool = False,
    f_bld: str = "Helvetica-Bold",
    clip_rect: tuple[float, float, float, float] | None = None,
    placer: _sk.SmartTagPlacer | None = None,
) -> None:
    walls = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
    cols = [col for col in (spec.get("columns") or []) if col.get("storey_id") == sid]
    ops = [op for op in (spec.get("openings") or []) if op.get("storey_id") == sid]

    c.saveState()
    for w in walls:
        sx, sy = w["start_mm"][:2]
        ex, ey = w["end_mm"][:2]
        thk = max(2.2, float(w.get("thickness_mm") or 200.0) * sc)
        p1, p2 = pt_fn(sx, sy), pt_fn(ex, ey)
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        if L < 1.0:
            continue
        nx, ny = (-dy / L) * thk * 0.5, (dx / L) * thk * 0.5
        poly = [(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny), (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)]
        if hatch_walls and not faded:
            _sk.draw_wall_polygon_hatch_45(c, poly, spacing=5.2, fill_hex="#F8FAFC", hatch_hex="#475569", border_hex="#0F172A", border_w=0.8)
        else:
            pth = c.beginPath()
            pth.moveTo(*poly[0])
            for pt in poly[1:]:
                pth.lineTo(*pt)
            pth.close()
            if highlight_walls:
                c.setFillColor(colors.HexColor("#FDE68A" if float(w.get("thickness_mm") or 200) >= 180 else "#FED7AA"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
            elif faded:
                c.setFillColor(colors.HexColor("#F1F5F9"))
                c.setStrokeColor(colors.HexColor("#94A3B8"))
            else:
                c.setFillColor(colors.HexColor("#E2E8F0"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.75 if not faded else 0.4)
            c.drawPath(pth, fill=1, stroke=1)
        if placer is not None:
            xs_p = [pt[0] for pt in poly]
            ys_p = [pt[1] for pt in poly]
            if min( max(xs_p) - min(xs_p), max(ys_p) - min(ys_p) ) < 16.0:
                placer.register_obstacle(min(xs_p), min(ys_p), max(xs_p), max(ys_p), pad=0.5)

    for col in cols:
        cx_m, cy_m = (col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0])[:2]
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])[:2]]
        q0, q1 = pt_fn(cx_m - cw * 0.5, cy_m - cd * 0.5), pt_fn(cx_m + cw * 0.5, cy_m + cd * 0.5)
        c.setFillColor(colors.HexColor("#DC2626" if not faded else "#CBD5E1"))
        c.rect(q0[0], q0[1], max(3.5, q1[0] - q0[0]), max(3.5, q1[1] - q0[1]), fill=1, stroke=0)

    # Openings + optional canonical (Đn)/(Sn) bubbles
    walls_by_id = {w.get("id"): w for w in walls}
    for op in ops:
        w = walls_by_id.get(op.get("host_wall_id"))
        if not w:
            continue
        p1, p2 = pt_fn(w["start_mm"][0], w["start_mm"][1]), pt_fn(w["end_mm"][0], w["end_mm"][1])
        ux, uy = p2[0] - p1[0], p2[1] - p1[1]
        L_pt = math.hypot(ux, uy) or 1.0
        ux, uy = ux / L_pt, uy / L_pt
        off_pt = float(op.get("offset_mm") or 0.0) * sc
        w_pt = float(op.get("width_mm") or 900.0) * sc
        ox1, oy1 = p1[0] + ux * off_pt, p1[1] + uy * off_pt
        ox2, oy2 = ox1 + ux * w_pt, oy1 + uy * w_pt
        mx, my = 0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)
        if op.get("kind") == "door":
            if highlight_openings:
                hp, fp, ux_d, uy_d, s_dir = door_hinge_frame(op, (ox1, oy1), (ox2, oy2), ux, uy)
                draw_door_swing_pdf(c, hp[0], hp[1], fp[0], fp[1], ux_d, uy_d, w_pt, w_pt * 0.85, s_dir, code_tag="", f_bld=f_bld)
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(1.6)
                c.line(ox1, oy1, ox2, oy2)
            elif not faded:
                hp, fp, ux_d, uy_d, s_dir = door_hinge_frame(op, (ox1, oy1), (ox2, oy2), ux, uy)
                draw_door_swing_pdf(c, hp[0], hp[1], fp[0], fp[1], ux_d, uy_d, w_pt, w_pt * 0.90, s_dir, code_tag="", f_bld=f_bld)
            else:
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.setLineWidth(0.9)
                c.line(ox1, oy1, ox2, oy2)
        else:
            c.setStrokeColor(colors.HexColor("#FFFFFF"))
            c.setLineWidth(3.0)
            c.line(ox1, oy1, ox2, oy2)
            c.setStrokeColor(colors.HexColor("#DC2626" if highlight_openings else "#0284C7"))
            c.setLineWidth(1.5 if highlight_openings else 0.95)
            c.line(ox1, oy1, ox2, oy2)
            nx, ny = -uy * 1.5, ux * 1.5
            c.setLineWidth(0.45)
            c.line(ox1 + nx, oy1 + ny, ox2 + nx, oy2 + ny)
            c.line(ox1 - nx, oy1 - ny, ox2 - nx, oy2 - ny)

        if show_opening_marks and mark_map:
            mk = mark_map.get(str(op.get("id") or ""))
            if mk:
                n_off_x, n_off_y = -uy * 10.5, ux * 10.5
                _sk.draw_opening_mark_bubble(
                    c, mx + n_off_x, my + n_off_y, mk, f_bld,
                    r=5.6, clip_rect=clip_rect, placer=placer, anchor_pt=(mx, my),
                )

    # 2D U-turn staircase treads, landing & walk-line arrow
    for st in (spec.get("stairs") or []):
        if str(st.get("storey_id") or "") != str(sid):
            continue
        rm = st.get("rect_mm") or []
        if len(rm) < 4:
            continue
        sx, sy, sw, sd = [float(v) for v in rm[:4]]
        q0, q1 = pt_fn(sx, sy), pt_fn(sx + sw, sy + sd)
        c.setFillColor(colors.HexColor("#FAF8F5" if not faded else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#475569" if not faded else "#94A3B8"))
        c.setLineWidth(0.65 if not faded else 0.4)
        c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=1)
        fl_w = min(sd * 0.46, float(st.get("flight_width_mm") or 1120.0))
        l_dep = min(sw * 0.35, float(st.get("landing_depth_mm") or 1150.0))
        run_x = max(400.0, sw - l_dep)
        n_fl = max(4, int(st.get("num_risers") or 22) // 2)
        lp = pt_fn(sx + run_x, sy)
        c.line(lp[0], q0[1], lp[0], q1[1])
        c.setLineWidth(0.40)
        for fy0, fy1 in ((sy, sy + fl_w), (sy + sd - fl_w, sy + sd)):
            a0, a1 = pt_fn(sx, fy0), pt_fn(sx + run_x, fy1)
            c.rect(a0[0], a0[1], a1[0] - a0[0], a1[1] - a0[1], fill=0, stroke=1)
            for ti in range(1, n_fl):
                tx, _ = pt_fn(sx + ti * (run_x / n_fl), fy0)
                c.line(tx, a0[1], tx, a1[1])
        w1 = pt_fn(sx + run_x * 0.12, sy + fl_w * 0.5)
        w2 = pt_fn(sx + run_x + l_dep * 0.5, sy + fl_w * 0.5)
        w3 = pt_fn(sx + run_x + l_dep * 0.5, sy + sd - fl_w * 0.5)
        w4 = pt_fn(sx + run_x * 0.15, sy + sd - fl_w * 0.5)
        c.setStrokeColor(colors.HexColor("#0F766E" if not faded else "#94A3B8"))
        c.setLineWidth(0.65)
        wp = c.beginPath()
        wp.moveTo(*w1)
        wp.lineTo(*w2)
        wp.lineTo(*w3)
        wp.lineTo(*w4)
        c.drawPath(wp, fill=0, stroke=1)
        c.line(w4[0], w4[1], w4[0] + 4.0, w4[1] + 2.4)
        c.line(w4[0], w4[1], w4[0] + 4.0, w4[1] - 2.4)
    c.restoreState()


def _draw_iso_building(
    c,
    spec: dict[str, Any],
    bx: float,
    by: float,
    bw: float,
    bh: float,
    *,
    explode_gap_z: float = 0.0,
    filter_sid: str | None = None,
    mirror_x: bool = False,
    view_name: str | None = None,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> None:
    from .arch_iso3d import draw_architectural_axonometric

    resolved_view = view_name or (
        "exploded_storeys"
        if explode_gap_z > 100.0
        else (f"iso_3d_{filter_sid}" if filter_sid else ("persp_45_right" if mirror_x else "persp_45_left"))
    )
    draw_architectural_axonometric(
        c,
        spec,
        bx,
        by,
        bw,
        bh,
        view_name=resolved_view,
        filter_sid=filter_sid,
        mirror_x=mirror_x,
        f_reg=f_reg,
        f_bld=f_bld,
    )


# ---------------------------------------------------------------------------
# Phase 5.1: KT-01 Cover Sheet (2-Column Parallel TOC + 3D Perspective + Metrics)
# ---------------------------------------------------------------------------
def _render_cover_toc_sheet(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    plan: list[dict[str, Any]],
    f_reg: str,
    f_bld: str,
    rev_dir: str | None,
) -> None:
    toc_page = int(item.get("toc_page") or 0)
    x0 = _sk.WORK_X0
    y_top = _sk.WORK_Y1 - 4.0

    if toc_page == 0:
        # Top Header Banner + Planning Summary Card (left 642pt) + 3D Exterior Perspective Thumbnail (right 304pt)
        hdr_h = 154.0
        hdr_bot = y_top - hdr_h
        lw_hdr = 640.0
        l_clip = (x0, hdr_bot, x0 + lw_hdr, y_top)
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.75)
        c.rect(x0, hdr_bot, lw_hdr, hdr_h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
        c.rect(x0, y_top - 26.0, lw_hdr, 26.0, fill=1, stroke=0)
        _sk.draw_text(
            c, x0 + 10.0, y_top - 17.5,
            "PHẦN KIẾN TRÚC — HỒ SƠ THIẾT KẾ BẢN VẼ THI CÔNG & DANH MỤC BẢN VẼ",
            f_bld, 9.6, color_hex="#FFFFFF", region="work", clip_rect=(x0, y_top - 26.0, x0 + lw_hdr, y_top),
            max_w=lw_hdr - 20.0, auto_shrink=True,
        )

        site = spec.get("site") or {}
        W = float(site.get("width_mm") or 5200.0)
        D = float(site.get("depth_mm") or 16000.0)
        fsb = float(site.get("front_setback_mm") or 0.0)
        rsb = float(site.get("rear_setback_mm") or 0.0)
        occ = _occupied_storeys(spec)
        bldg_area = max(10.0, (W * max(2000.0, D - fsb - rsb)) / 1_000_000.0)
        lot_area = (W * D) / 1_000_000.0
        gfa = bldg_area * max(1, len(occ))

        metrics_left = [
            ("Quy mô khu đất:", f"{W/1000:.2f}m × {D/1000:.2f}m ({lot_area:.1f} m²)"),
            ("Diện tích xây dựng / Tổng sàn:", f"{bldg_area:.1f} m² / ~{gfa:.1f} m²"),
            ("Số tầng cao & Mái:", f"{len(occ)} tầng chính + Tầng mái"),
            ("Khoảng lùi Trước / Sau:", f"{fsb/1000:.2f}m / {rsb/1000:.2f}m"),
        ]
        metrics_right = [
            ("Tổng số bản vẽ Kiến trúc:", f"{len(plan)} tờ A3 ngang (KT-01..KT-{len(plan):02d})"),
            ("Số không gian / Số bộ cửa:", f"{len(spec.get('spaces') or [])} phòng / {len(spec.get('openings') or [])} cửa"),
            ("Cốt chuẩn ±0.000:", "Mặt sàn hoàn thiện Tầng 1"),
            ("Tiêu chuẩn áp dụng:", "TCVN 5671:2012 · QCVN 01:2021/BXD"),
        ]
        for mi, (mk, mv) in enumerate(metrics_left):
            yy = y_top - 42.0 - mi * 18.5
            _sk.draw_text(c, x0 + 10.0, yy, mk, f_reg, 5.8, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=l_clip)
            _sk.draw_text(c, x0 + 124.0, yy, mv, f_bld, 5.9, color_hex="#1E3A8A", region="work", clip_rect=l_clip, max_w=185.0, auto_shrink=True)
        for mi, (mk, mv) in enumerate(metrics_right):
            yy = y_top - 42.0 - mi * 18.5
            _sk.draw_text(c, x0 + 322.0, yy, mk, f_reg, 5.8, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=l_clip)
            _sk.draw_text(c, x0 + 448.0, yy, mv, f_bld, 5.9, color_hex=_sk.Palette.ACCENT_RED if mi == 0 else "#0F172A", region="work", clip_rect=l_clip, max_w=184.0, auto_shrink=True)

        _sk.draw_text(
            c, x0 + 10.0, hdr_bot + 10.0,
            "Ghi chú chung: Toàn bộ kích thước bản vẽ ghi bằng milimét (mm), cao độ ghi bằng mét (m). Kiểm tra đối chiếu đồng bộ KT - KC - MEP tại hiện trường trước khi gia công lắp dựng.",
            f_reg, 5.4, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=l_clip, max_w=lw_hdr - 20.0, auto_shrink=True,
        )
        c.restoreState()

        # Right 3D Thumbnail (`persp_45_left`)
        rx_3d = x0 + lw_hdr + 10.0
        rw_3d = _sk.WORK_X1 - rx_3d
        _rb.draw_view_in_box(c, spec, "persp_45_left", rx_3d, hdr_bot + 16.0, rw_3d, hdr_h - 16.0, f_reg, f_bld, rev_dir=rev_dir)
        _sk.draw_centred_text(
            c, rx_3d + rw_3d * 0.5, hdr_bot + 4.5,
            "PHỐI CẢNH TỔNG THỂ CÔNG TRÌNH 3D", f_bld, 5.8,
            color_hex="#1E3A8A", region="work", clip_rect=(rx_3d, hdr_bot, _sk.WORK_X1, hdr_bot + 16.0),
        )
        toc_top_y = hdr_bot - 8.0
    else:
        _sk.draw_text(
            c, x0, y_top - 10.0,
            f"DANH MỤC BẢN VẼ HỒ SƠ KIẾN TRÚC THI CÔNG (TIẾP TRANG {toc_page + 1})",
            f_bld, 8.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
        )
        toc_top_y = y_top - 20.0

    # 2-Column Parallel VectorTable TOC (holds up to 88-96 rows cleanly on 1 A3 page)
    slice_start = toc_page * _TOC_CAPACITY_SINGLE_PAGE
    slice_items = plan[slice_start : slice_start + _TOC_CAPACITY_SINGLE_PAGE]

    group_names = {
        "G0": "NHÓM 0 · BÌA, DANH MỤC & KÝ HIỆU CHUNG",
        "G1": "NHÓM 1 · PHỐI CẢNH 3D, TỔNG MẶT BẰNG & CỔNG RÀO",
        "G2": "NHÓM 2 · MẶT BẰNG CHUYÊN ĐỀ CÁC TẦNG & MÁI",
        "G3": "NHÓM 3 · MẶT ĐỨNG, MẶT CẮT & KHAI TRIỂN TƯỜNG",
        "G4": "NHÓM 4 · CHI TIẾT KHU WC, THANG, LAN CAN & CHỐNG THẤM",
        "G5": "NHÓM 5 · THỐNG KÊ & CHI TIẾT CỬA ĐI - CỬA SỔ",
    }
    toc_rows: list[dict[str, Any]] = []
    use_group_headers = len(slice_items) <= 78
    last_grp = None
    for idx_rel, p_it in enumerate(slice_items, start=slice_start + 1):
        grp = str(p_it.get("group") or "")
        if use_group_headers and grp != last_grp and grp in group_names:
            toc_rows.append({
                "cells": ["—", grp, group_names[grp], "—"],
                "bold": True,
                "bg": "#EFF6FF",
                "fg": "#1E3A8A",
            })
            last_grp = grp
        toc_rows.append({
            "cells": [str(idx_rel), p_it["code"], p_it["title"], p_it.get("scale", "1 : 75")],
            "cell_colors": {1: _sk.Palette.ACCENT_RED},
        })

    col_gap = 12.0
    col_w = (_sk.WORK_W - col_gap) * 0.5
    half_n = (len(toc_rows) + 1) // 2
    left_rows = toc_rows[:half_n]
    right_rows = toc_rows[half_n:]

    def _make_toc_tbl() -> _sk.VectorTable:
        return _sk.VectorTable(
            [
                _sk.TableColumn("STT", 28.0, "center"),
                _sk.TableColumn("Mã BV", 52.0, "center"),
                _sk.TableColumn("Tên bản vẽ kiến trúc", col_w - 138.0, "left"),
                _sk.TableColumn("Tỉ lệ", 58.0, "center"),
            ],
            font_reg=f_reg,
            font_bld=f_bld,
            font_size=5.1,
            row_pad_y=1.15,
            max_lines_per_cell=1,
            min_row_h=11.4,
        )

    tbl_l = _make_toc_tbl()
    tbl_r = _make_toc_tbl()
    tbl_l.draw_rows_fit(c, x0, toc_top_y, _sk.WORK_Y0 + 6.0, left_rows)
    if right_rows:
        tbl_r.draw_rows_fit(c, x0 + col_w + col_gap, toc_top_y, _sk.WORK_Y0 + 6.0, right_rows)


# ---------------------------------------------------------------------------
# Phase 5.2: KT-02 4-Column TCVN Graphic Legend (Notes, Abbr+6 Lines, 12 Hatches, 14 Icons)
# ---------------------------------------------------------------------------
def _render_graphic_legend_sheet(
    c,
    spec: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    gap = 9.0
    col_w = (_sk.WORK_W - 3.0 * gap) / 4.0
    y_bot = _sk.WORK_Y0 + 6.0
    col_h = _sk.WORK_H - 12.0
    hdr_h = 20.0

    col_titles = [
        "1. GHI CHÚ CHUNG THI CÔNG KIẾN TRÚC",
        "2. TỪ VIẾT TẮT & NÉT VẼ TCVN 5570",
        "3. KÝ HIỆU MẶT CẮT VẬT LIỆU (HATCH)",
        "4. KÝ HIỆU ĐỒ HỌA TRÊN BẢN VẼ",
    ]
    col_boxes: list[tuple[float, float, float, float]] = []
    c.saveState()
    for ci, cttl in enumerate(col_titles):
        bx = _sk.WORK_X0 + ci * (col_w + gap)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.7)
        c.rect(bx, y_bot, col_w, col_h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
        c.rect(bx, y_bot + col_h - hdr_h, col_w, hdr_h, fill=1, stroke=0)
        _sk.draw_centred_text(
            c, bx + col_w * 0.5, y_bot + col_h - 13.5, cttl,
            f_bld, 6.1, color_hex="#FFFFFF", region="work",
            clip_rect=(bx, y_bot + col_h - hdr_h, bx + col_w, y_bot + col_h),
            max_w=col_w - 8.0, auto_shrink=True,
        )
        col_boxes.append((bx, y_bot, bx + col_w, y_bot + col_h - hdr_h))

    # --- COLUMN 1: 10 General Architectural Construction Notes ---
    c1x0, c1y0, c1x1, c1y1 = col_boxes[0]
    notes_10 = [
        "1. Bản vẽ thi công Kiến trúc phải được đọc phối hợp đồng bộ với bản vẽ Kết cấu (KC), Điện - Nước (MEP) và Dự toán (DT).",
        "2. Mọi kích thước dài ghi bằng milimét (mm); cao độ ghi bằng mét (m) với ba chữ số thập phân (±0.000 là cốt nền hoàn thiện Tầng 1).",
        "3. Nhà thầu bắt buộc đo đạc kiểm tra kích thước thực tế tại công trường trước khi đặt hàng gia công cửa, đá ốp lát, lan can & nội thất.",
        "4. Tường xây gạch đặc / gạch ống vữa xi măng M75; vị trí lỗ mở cửa phải đổ lanh tô BTCT gối vào tường hai bên tối thiểu >= 200mm.",
        "5. Tường xây tiếp giáp cột/vách BTCT phải khoan cấy thép râu Ø6@500mm sâu vào bê tông và đóng lưới mắt cáo chống nứt mạch trát.",
        "6. Toàn bộ sàn khu ướt (WC, ban công, sê-nô, mái) phải thi công tối thiểu 02 lớp chống thấm gốc xi măng-polyme, vén chân tường >= 250mm và ngâm thử nước 48 giờ trước khi lát.",
        "7. Hạ cốt sàn khu WC âm -20..-50mm kèm ngạch đá Granite chân cửa; đánh dốc nền i = 1.5%..2.0% hướng thẳng về phễu thu sàn.",
        "8. Mặt dưới các bản ô văng, ban công, gờ phào lộ thiên bắt buộc soi rãnh chỉ nhỏ giọt (drip groove) 15×10mm ngăn nước chảy ngược.",
        "9. Kính lắp cho cửa đi, vách mặt tiền và lan can bắt buộc dùng kính dán an toàn hoặc kính cường lực theo đúng quy cách bảng cửa.",
        "10. Mọi thay đổi vật liệu hoặc kích thước trong quá trình thi công phải có biên bản xác nhận của Chủ đầu tư và Chủ trì thiết kế.",
    ]
    ny = c1y1 - 14.0
    for n_str in notes_10:
        wrapped = _sk.wrap_text_exact(n_str, f_reg, 5.45, col_w - 14.0, max_lines=5)
        for wl in wrapped:
            if ny < c1y0 + 10.0:
                break
            _sk.draw_text(c, c1x0 + 7.0, ny, wl, f_reg, 5.45, region="work", clip_rect=col_boxes[0], max_w=col_w - 14.0, auto_shrink=True)
            ny -= 9.6
        ny -= 5.2

    # --- COLUMN 2: 16 Abbreviations Table + 6 TCVN 5570:2012 Lineweight Samples ---
    c2x0, c2y0, c2x1, c2y1 = col_boxes[1]
    abbr_16 = [
        ("BTCT", "Bê tông cốt thép"),
        ("TKTC", "Thiết kế bản vẽ thi công"),
        ("CĐHT", "Cao độ mặt hoàn thiện"),
        ("KT / KC", "Kiến trúc / Kết cấu"),
        ("MEP", "Hệ thống Cơ điện & Cấp thoát nước"),
        ("PK / BẾP", "Phòng khách / Khu bếp - ăn"),
        ("PN / WC", "Phòng ngủ / Khu vệ sinh"),
        ("BC / ST", "Ban công / Sân thượng - Mái"),
        ("Đ1..Đn", "Ký hiệu mã cửa đi"),
        ("S1..Sn", "Ký hiệu mã cửa sổ / vách kính"),
        ("TT / PB", "Kích thước Thông thủy / Phủ bì"),
        ("LL / BCỬA", "Đáy lanh tô / Bậu cửa sổ"),
        ("ST1..ST4", "Mã quy cách gạch/gỗ lát sàn"),
        ("CT1..CT3", "Mã nút chi tiết cấu tạo phóng đại"),
        ("GĐ / PThu", "Ga thu đáy / Phễu thu nước sàn"),
        ("NLMT", "Máy nước nóng năng lượng mặt trời"),
    ]
    abbr_tbl = _sk.VectorTable(
        [_sk.TableColumn("Viết tắt", 60.0, "center"), _sk.TableColumn("Diễn giải đầy đủ", col_w - 72.0, "left")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.1, row_pad_y=1.35, max_lines_per_cell=1, min_row_h=12.4,
    )
    y_after_abbr, _ = abbr_tbl.draw_rows_fit(
        c, c2x0 + 6.0, c2y1 - 8.0, c2y0 + 225.0,
        [{"cells": [k, v], "cell_colors": {0: _sk.Palette.ACCENT_RED}} for k, v in abbr_16],
    )

    # 6 Standard TCVN 5570:2012 Line Styles drawn with true vector weights
    ly_hdr = y_after_abbr - 14.0
    _sk.draw_text(c, c2x0 + 6.0, ly_hdr, "QUY ƯỚC 06 LOẠI NÉT VẼ (TCVN 5570:2012):", f_bld, 5.7, color_hex="#1E3A8A", region="work", clip_rect=col_boxes[1])
    line_specs = [
        ("Nét liền đậm (b = 1.4pt): Bao cắt chính", 1.45, (), "#0F172A"),
        ("Nét liền vừa (0.8pt): Cạnh thấy cấu kiện", 0.85, (), "#0F172A"),
        ("Nét liền mảnh (0.35pt): Kích thước / Hatch", 0.35, (), "#475569"),
        ("Nét đứt mảnh (0.55pt): Cạnh khuất / Trần", 0.55, (4, 2.2), "#0284C7"),
        ("Nét chấm gạch mảnh (0.35pt): Trục định vị", 0.35, (6, 2, 1.2, 2), "#64748B"),
        ("Nét chấm gạch đậm (1.1pt): Mặt phẳng cắt", 1.10, (8, 2.5, 2, 2.5), "#DC2626"),
    ]
    for li, (l_desc, lw_v, l_dash, l_hex) in enumerate(line_specs):
        ry_l = ly_hdr - 18.0 - li * 29.5
        if ry_l < c2y0 + 12.0:
            break
        c.setStrokeColor(colors.HexColor(l_hex))
        c.setLineWidth(lw_v)
        if l_dash:
            c.setDash(list(l_dash), 0)
        else:
            c.setDash()
        c.line(c2x0 + 8.0, ry_l + 9.5, c2x1 - 10.0, ry_l + 9.5)
        c.setDash()
        _sk.draw_text(c, c2x0 + 8.0, ry_l, l_desc, f_reg, 5.1, region="work", clip_rect=col_boxes[1], max_w=col_w - 16.0, auto_shrink=True)

    # --- COLUMN 3: 12 Vector Material Hatch Boxes (`TCVN_MATERIAL_HATCHES`) ---
    c3x0, c3y0, c3x1, c3y1 = col_boxes[2]
    step_h3 = (c3y1 - c3y0 - 16.0) / len(_sk.TCVN_MATERIAL_HATCHES)
    for hi, (mat_key, mat_label) in enumerate(_sk.TCVN_MATERIAL_HATCHES):
        hy_top = c3y1 - 10.0 - hi * step_h3
        sw_y = hy_top - 24.0
        _sk.draw_material_hatch_box(c, c3x0 + 8.0, sw_y, 46.0, 22.0, mat_key, border_w=0.7)
        w_lines = _sk.wrap_text_exact(mat_label, f_reg, 5.4, col_w - 66.0, max_lines=2)
        for wli, wtxt in enumerate(w_lines):
            _sk.draw_text(
                c, c3x0 + 60.0, sw_y + 12.5 - wli * 8.5, wtxt, f_bld if wli == 0 else f_reg, 5.35,
                region="work", clip_rect=col_boxes[2], max_w=col_w - 66.0, auto_shrink=True,
            )

    # --- COLUMN 4: 14 Graphic CAD Symbols rendered by live `sheet_kit` primitives ---
    c4x0, c4y0, c4x1, c4y1 = col_boxes[3]
    symbols_14 = [
        ("axis", "Trục định vị kết cấu / tường"),
        ("dim", "Đường ghi kích thước (mm)"),
        ("elev_flag", "Cờ ký hiệu cao độ mặt cắt (m)"),
        ("floor_lvl", "Ký hiệu cốt hoàn thiện mặt bằng"),
        ("door_mk", "Bong bóng ký hiệu mã cửa đi"),
        ("win_mk", "Ký hiệu mã cửa sổ / vách kính"),
        ("door_sw", "Cánh cửa đi mở quay 90°"),
        ("sec_cut", "Nét cắt & hướng nhìn mặt cắt"),
        ("elev_arr", "Mũi tên hướng nhìn mặt đứng"),
        ("callout", "Khung trích chi tiết tỉ lệ lớn"),
        ("slope", "Ký hiệu hướng & độ dốc thoát nước"),
        ("tile_org", "Điểm đặt viên gạch lát nguyên (+)"),
        ("drain", "Phễu thu nước sàn / thu mái (x)"),
        ("compass", "Hoa gió định vị hướng Bắc (B)"),
    ]
    step_s4 = (c4y1 - c4y0 - 12.0) / len(symbols_14)
    for si, (skind, slbl) in enumerate(symbols_14):
        sy_c = c4y1 - 8.0 - (si + 0.5) * step_s4
        sx_c = c4x0 + 32.0
        icon_clip = (c4x0 + 2.0, sy_c - step_s4 * 0.48, c4x0 + 64.0, sy_c + step_s4 * 0.48)

        if skind == "axis":
            c.setStrokeColor(colors.HexColor(_sk.Palette.GRID))
            c.setLineWidth(0.4)
            c.setDash([5, 2, 1, 2], 0)
            c.line(c4x0 + 8.0, sy_c, sx_c - 7.0, sy_c)
            c.setDash()
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor(_sk.Palette.INK))
            c.setLineWidth(0.7)
            c.circle(sx_c + 4.0, sy_c, 6.5, fill=1, stroke=1)
            _sk.draw_centred_text(c, sx_c + 4.0, sy_c - 2.0, "A", f_bld, 5.2, region="work", clip_rect=icon_clip)
        elif skind == "dim":
            _sk.draw_linear_dim_tcvn(c, c4x0 + 10.0, sy_c - 3.0, c4x0 + 54.0, sy_c - 3.0, 0.0, "1200", f_reg, font_size=4.8, clip_rect=icon_clip, draw_ext=False)
        elif skind == "elev_flag":
            _sk.draw_level_flag_tcvn(c, c4x0 + 14.0, sy_c - 5.0, "+3.600", f_bld, side="right", font_size=4.8, clip_rect=icon_clip)
        elif skind == "floor_lvl":
            draw_level_marker_pdf(c, c4x0 + 18.0, sy_c, "±0.000", f_bld, size_pt=4.2)
        elif skind == "door_mk":
            _sk.draw_opening_mark_bubble(c, sx_c, sy_c, "Đ1", f_bld, r=6.2, clip_rect=icon_clip)
        elif skind == "win_mk":
            _sk.draw_opening_mark_bubble(c, sx_c, sy_c, "S1", f_bld, r=6.0, clip_rect=icon_clip)
        elif skind == "door_sw":
            draw_door_swing_pdf(c, c4x0 + 16.0, sy_c - 8.0, c4x0 + 36.0, sy_c - 8.0, 1.0, 0.0, 20.0, 16.0, "in_pos", code_tag="", f_bld=f_bld)
        elif skind == "sec_cut":
            c.setStrokeColor(colors.HexColor(_sk.Palette.ACCENT_RED_BRIGHT))
            c.setLineWidth(0.9)
            c.setDash([5, 2, 1.5, 2], 0)
            c.line(c4x0 + 8.0, sy_c, sx_c - 6.0, sy_c)
            c.setDash()
            c.setFillColor(colors.white)
            c.circle(sx_c + 4.0, sy_c, 7.5, fill=1, stroke=1)
            c.line(sx_c - 3.5, sy_c, sx_c + 11.5, sy_c)
            _sk.draw_centred_text(c, sx_c + 4.0, sy_c + 1.8, "1", f_bld, 4.4, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=icon_clip)
            _sk.draw_centred_text(c, sx_c + 4.0, sy_c - 5.4, "KT", f_bld, 4.2, region="work", clip_rect=icon_clip)
        elif skind == "elev_arr":
            _sk.draw_elevation_arrow(c, sx_c - 2.0, sy_c, 0.0, "KT", f_bld, record_ref=False)
        elif skind == "callout":
            c.setStrokeColor(colors.HexColor(_sk.Palette.ACCENT_RED_BRIGHT))
            c.setLineWidth(0.8)
            c.setDash([3, 2], 0)
            c.roundRect(c4x0 + 10.0, sy_c - 7.0, 22.0, 14.0, 2.5, fill=0, stroke=1)
            c.setDash()
            c.circle(c4x0 + 44.0, sy_c, 6.5, fill=0, stroke=1)
            _sk.draw_centred_text(c, c4x0 + 44.0, sy_c - 1.8, "WC", f_bld, 4.3, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=icon_clip)
        elif skind == "slope":
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(0.85)
            c.line(c4x0 + 10.0, sy_c - 3.0, c4x0 + 50.0, sy_c - 3.0)
            c.line(c4x0 + 50.0, sy_c - 3.0, c4x0 + 44.0, sy_c + 0.5)
            c.line(c4x0 + 50.0, sy_c - 3.0, c4x0 + 44.0, sy_c - 6.5)
            _sk.draw_centred_text(c, c4x0 + 30.0, sy_c + 0.5, "i=2%", f_bld, 4.6, color_hex="#0284C7", region="work", clip_rect=icon_clip)
        elif skind == "tile_org":
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.8)
            c.circle(sx_c, sy_c, 5.2, fill=0, stroke=1)
            c.line(sx_c - 7.5, sy_c, sx_c + 7.5, sy_c)
            c.line(sx_c, sy_c - 7.5, sx_c, sy_c + 7.5)
        elif skind == "drain":
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(0.8)
            c.circle(sx_c, sy_c, 5.5, fill=0, stroke=1)
            c.line(sx_c - 3.9, sy_c - 3.9, sx_c + 3.9, sy_c + 3.9)
            c.line(sx_c - 3.9, sy_c + 3.9, sx_c + 3.9, sy_c - 3.9)
        elif skind == "compass":
            _sk.draw_compass_rose_tcvn(c, sx_c, sy_c - 2.0, 6.2, f_bld, clip_rect=icon_clip)

        _sk.draw_text(
            c, c4x0 + 66.0, sy_c - 2.2, slbl, f_reg, 5.3,
            region="work", clip_rect=col_boxes[3], max_w=col_w - 72.0, auto_shrink=True,
        )
    c.restoreState()


# ---------------------------------------------------------------------------
# Phase 5.3: KT-08 & KT-09 Technical Gate, Fence & Front Courtyard Sheets
# ---------------------------------------------------------------------------
def _resolve_gate_fence_metrics(spec: dict[str, Any]) -> dict[str, Any]:
    gf = spec.get("vn_gate_fence")
    if not isinstance(gf, dict) or not gf.get("metrics"):
        try:
            gf = compile_vn_gate_fence(spec).get("vn_gate_fence") or {}
        except Exception:
            gf = {}
    m = gf.get("metrics") if isinstance(gf, dict) else {}
    m = m if isinstance(m, dict) else {}
    site = spec.get("site") or {}
    W_mm = float(site.get("width_mm") or 5000.0)
    fsb_mm = max(1200.0, float(site.get("front_setback_mm") or 2400.0))
    gate_w = float(m.get("gate_width_mm") or min(W_mm - 900.0, max(2400.0, W_mm * 0.62)))
    gate_h = float(m.get("gate_height_mm") or 2400.0)
    fence_h = float(m.get("fence_height_mm") or 2200.0)
    pier_w = float(m.get("pillar_width_mm") or 400.0)
    n_leaves = int(m.get("leaves") or (4 if gate_w >= 2600.0 else 2))
    rem_w = max(0.0, W_mm - gate_w - 2.0 * pier_w)
    side_gate_w = 900.0 if rem_w >= 1300.0 else 0.0
    return {
        "W_mm": W_mm,
        "yard_d_mm": fsb_mm,
        "gate_w_mm": gate_w,
        "gate_h_mm": gate_h,
        "fence_h_mm": fence_h,
        "pier_w_mm": pier_w,
        "pier_h_mm": gate_h + 250.0,
        "n_leaves": 4 if n_leaves >= 4 else 2,
        "side_gate_w_mm": side_gate_w,
        "style_label": str(m.get("style_label") or "Cổng sắt hộp mạ kẽm cắt CNC / nan sơn tĩnh điện"),
        "fence_label": str(m.get("fence_label") or "Tường rào xây gạch chân + song sắt hộp mạ kẽm"),
    }


def _render_gate_plan_and_elev_sheet(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    """`KT-08`: Gate & Front Yard Positioning Plan (1:50) + Main Gate `C1` Elevation (1:25) with slats & dims."""
    gm = _resolve_gate_fence_metrics(spec)
    W_mm = gm["W_mm"]
    gw = gm["gate_w_mm"]
    gh = gm["gate_h_mm"]
    pw = gm["pier_w_mm"]
    ph = gm["pier_h_mm"]
    yd = gm["yard_d_mm"]
    n_lv = gm["n_leaves"]

    lx, ly = _sk.WORK_X0, _sk.WORK_Y0 + 8.0
    lw = 620.0
    # Top Box: Main Gate C1 Elevation (1:25)
    ey0, eh = _sk.WORK_Y0 + 392.0, _sk.WORK_H - 398.0
    e_clip = (lx, ey0, lx + lw, ey0 + eh)
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, ey0, lw, eh, fill=1, stroke=1)

    sc_e = min((lw - 130.0) / max(3200.0, W_mm), (eh - 128.0) / max(2600.0, ph + 300.0))
    ox_e = lx + 65.0 + 0.5 * ((lw - 130.0) - W_mm * sc_e)
    oy_e = ey0 + 74.0
    # Ground line
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.4)
    c.line(ox_e - 20.0, oy_e, ox_e + W_mm * sc_e + 20.0, oy_e)

    x_left_pier = (W_mm - gw - 2.0 * pw - gm["side_gate_w_mm"]) * 0.5
    x_gate0 = x_left_pier + pw
    x_right_pier = x_gate0 + gw
    # Draw Front Fence wing(s) + Stone-clad RC Pillars
    if x_left_pier > 120.0:
        _sk.draw_material_hatch_box(c, ox_e, oy_e, x_left_pier * sc_e, 750.0 * sc_e, "brick", border_w=0.7)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.rect(ox_e, oy_e + 750.0 * sc_e, x_left_pier * sc_e, (gm["fence_h_mm"] - 750.0) * sc_e, fill=1, stroke=1)
    pier_xs = [x_left_pier, x_right_pier]
    if gm["side_gate_w_mm"] > 0:
        pier_xs.append(min(W_mm - pw, x_right_pier + pw + gm["side_gate_w_mm"]))
    for px_m in pier_xs:
        _sk.draw_material_hatch_box(c, ox_e + px_m * sc_e, oy_e, pw * sc_e, ph * sc_e, "stone_tile", bg_hex="#CBD5E1", border_w=0.85)
        # Pillar coping cap
        c.setFillColor(colors.HexColor("#475569"))
        c.rect(ox_e + (px_m - 40.0) * sc_e, oy_e + ph * sc_e, (pw + 80.0) * sc_e, 90.0 * sc_e, fill=1, stroke=1)

    # Gate C1 Leaves with rails & vertical louver/steel slats
    leaf_w_mm = gw / n_lv
    for li in range(n_lv):
        lx_m = x_gate0 + li * leaf_w_mm
        lx_pt = ox_e + lx_m * sc_e + 0.8
        lw_pt = leaf_w_mm * sc_e - 1.6
        lh_pt = (gh - 50.0) * sc_e
        ly_pt = oy_e + 50.0 * sc_e
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.85)
        c.rect(lx_pt, ly_pt, lw_pt, lh_pt, fill=1, stroke=1)
        fr_in = max(2.2, 60.0 * sc_e)
        c.setFillColor(colors.white)
        c.rect(lx_pt + fr_in, ly_pt + fr_in, max(4.0, lw_pt - 2 * fr_in), max(8.0, lh_pt - 2 * fr_in), fill=1, stroke=1)
        # Lower solid kick plate + middle lock rail + vertical slats
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.rect(lx_pt + fr_in, ly_pt + fr_in, max(4.0, lw_pt - 2 * fr_in), lh_pt * 0.22, fill=1, stroke=1)
        c.rect(lx_pt + fr_in, ly_pt + lh_pt * 0.46, max(4.0, lw_pt - 2 * fr_in), fr_in * 0.85, fill=1, stroke=1)
        n_slats = max(4, int(leaf_w_mm // 110.0))
        c.setLineWidth(0.45)
        for si_s in range(1, n_slats):
            sx_sl = lx_pt + fr_in + (lw_pt - 2 * fr_in) * (si_s / n_slats)
            c.line(sx_sl, ly_pt + fr_in + lh_pt * 0.22, sx_sl, ly_pt + lh_pt - fr_in)

    # Gate Elevation Dimensions & Level Flags
    _sk.draw_linear_dim_tcvn(c, ox_e + x_gate0 * sc_e, oy_e, ox_e + (x_gate0 + gw) * sc_e, oy_e, -14.0, f"{int(round(gw))} (Cổng C1)", f_reg, font_size=4.9, clip_rect=e_clip)
    _sk.draw_linear_dim_tcvn(c, ox_e, oy_e, ox_e + W_mm * sc_e, oy_e, -28.0, f"{int(round(W_mm))} (Rộng mặt tiền đất)", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=e_clip)
    _sk.draw_linear_dim_tcvn(c, ox_e, oy_e, ox_e, oy_e + ph * sc_e, -18.0, f"{int(round(ph))}", f_reg, font_size=4.9, clip_rect=e_clip)
    _sk.draw_level_flag_tcvn(c, ox_e + W_mm * sc_e + 8.0, oy_e, "-0.150", f_bld, side="right", font_size=4.8, clip_rect=e_clip)
    _sk.draw_level_flag_tcvn(c, ox_e + W_mm * sc_e + 8.0, oy_e + gh * sc_e, f"+{(gh - 150)/1000:.3f}", f_bld, side="right", font_size=4.8, clip_rect=e_clip)
    _sk.draw_view_header(c, lx + lw * 0.5, ey0 + 18.5, f"MẶT ĐỨNG CHI TIẾT CỔNG CHÍNH C1 ({n_lv} CÁNH)", "1 : 25", f_bld, f_reg=f_reg, clip_rect=e_clip)

    # Bottom Box: Gate Positioning & 45°/90° Swing Plan + Front Courtyard (1:50)
    ph_box = 374.0
    p_clip = (lx, ly, lx + lw, ly + ph_box)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, ly, lw, ph_box, fill=1, stroke=1)
    sc_p = min((lw - 130.0) / max(3200.0, W_mm), (ph_box - 130.0) / max(2200.0, yd + 900.0))
    ox_p = lx + 65.0 + 0.5 * ((lw - 130.0) - W_mm * sc_p)
    oy_p = ly + 74.0

    # Front Courtyard tiled area + slope arrow + building front wall line
    c.setFillColor(colors.HexColor("#FAFBFD"))
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(ox_p, oy_p, W_mm * sc_p, yd * sc_p, fill=1, stroke=1)
    step_yard = max(8.0, 600.0 * sc_p)
    gx_y = ox_p + step_yard
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.35)
    while gx_y < ox_p + W_mm * sc_p - 1.0:
        c.line(gx_y, oy_p, gx_y, oy_p + yd * sc_p)
        gx_y += step_yard
    gy_y = oy_p + step_yard
    while gy_y < oy_p + yd * sc_p - 1.0:
        c.line(ox_p, gy_y, ox_p + W_mm * sc_p, gy_y)
        gy_y += step_yard
    _sk.draw_material_hatch_box(c, ox_p, oy_p + yd * sc_p, W_mm * sc_p, max(6.0, 200.0 * sc_p), "brick", border_w=0.75)
    # RC Pillars in Plan + Gate Swing Arcs into Yard
    for px_m in pier_xs:
        _sk.draw_material_hatch_box(c, ox_p + px_m * sc_p, oy_p - pw * 0.5 * sc_p, pw * sc_p, pw * sc_p, "rc", border_w=0.8)
    g_x1 = ox_p + x_gate0 * sc_p
    g_x2 = ox_p + (x_gate0 + gw) * sc_p
    g_half = 0.5 * (g_x2 - g_x1)
    r_arc = min(g_half, yd * sc_p * 0.78)
    draw_door_swing_pdf(c, g_x1, oy_p, g_x1 + g_half, oy_p, 1.0, 0.0, g_half, r_arc, "in_pos", code_tag="", f_bld=f_bld)
    draw_door_swing_pdf(c, g_x2, oy_p, g_x1 + g_half, oy_p, -1.0, 0.0, g_half, r_arc, "in_neg", code_tag="", f_bld=f_bld)
    _sk.draw_opening_mark_bubble(c, 0.5 * (g_x1 + g_x2), oy_p - 14.0, "C1", f_bld, r=6.0, clip_rect=p_clip)
    _sk.draw_compass_rose_tcvn(c, lx + lw - 28.0, ly + ph_box - 30.0, 11.0, f_bld, clip_rect=p_clip)

    _sk.draw_linear_dim_tcvn(c, ox_p + (x_left_pier + pw * 0.5) * sc_p, oy_p, ox_p + (x_right_pier + pw * 0.5) * sc_p, oy_p, -26.0, f"{int(round(gw + pw))} (Tim trụ)", f_reg, font_size=4.9, clip_rect=p_clip)
    _sk.draw_linear_dim_tcvn(c, ox_p, oy_p, ox_p, oy_p + yd * sc_p, -18.0, f"{int(round(yd))} (Sân)", f_reg, font_size=4.9, clip_rect=p_clip)
    _sk.draw_centred_text(c, ox_p + W_mm * sc_p * 0.5, oy_p + yd * sc_p * 0.55, "SÂN TRƯỚC LÁT ĐÁ CHỐNG TRƠN (DỐC i = 1.5% RA RÃNH THU)", f_bld, 5.5, color_hex="#1E3A8A", region="work", clip_rect=p_clip)
    _sk.draw_view_header(c, lx + lw * 0.5, ly + 18.5, "MẶT BẰNG ĐỊNH VỊ CỔNG C1 & SÂN TRƯỚC", "1 : 50", f_bld, f_reg=f_reg, clip_rect=p_clip)
    c.restoreState()

    # Right Column: Technical Schedule & Gate Specs
    rx = lx + lw + 12.0
    rw = _sk.WORK_X1 - rx
    tbl = _sk.VectorTable(
        [_sk.TableColumn("Hạng mục Cổng & Sân", 132.0, "left"), _sk.TableColumn("Thông số kỹ thuật thi công", rw - 132.0, "left")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.7, row_pad_y=2.2, max_lines_per_cell=2,
    )
    tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 10.0, _sk.WORK_Y0 + 180.0, [
        {"cells": ["Ký hiệu & Quy mô cổng", f"Cổng chính C1 ({n_lv} cánh mở quay) · {int(gw)}×{int(gh)} mm"]},
        {"cells": ["Vật liệu khung & nan", gm["style_label"]]},
        {"cells": ["Trụ cổng BTCT", f"Tiết diện {int(pw)}×{int(pw)} mm, cao {int(ph)} mm ốp đá Granite"]},
        {"cells": ["Bản lề & Phụ kiện", "Bản lề cối xoay chịu tải nặng + Chốt âm sàn + Khóa điện từ"]},
        {"cells": ["Kết cấu sân trước", f"Sâu {int(yd)} mm · Gạch/đá chống trơn trên BT lót B10 dày 100mm"]},
        {"cells": ["Thoát nước sân", "Rãnh thu nước mặt có song chắn rác Inox trước ngưỡng cổng"]},
    ])


def _render_fence_elev_and_sec_sheet(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    """`KT-09`: Typical Perimeter Fence Elevation (1:25) + Foundation Cross-Section `MC A-A` (1:20)."""
    gm = _resolve_gate_fence_metrics(spec)
    fh_mm = gm["fence_h_mm"]
    pw_mm = gm["pier_w_mm"]

    # Left Box: Fence Typical Bay Elevation (1:25)
    lx, ly, lw, lh = _sk.WORK_X0, _sk.WORK_Y0 + 8.0, 390.0, _sk.WORK_H - 14.0
    l_clip = (lx, ly, lx + lw, ly + lh)
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, ly, lw, lh, fill=1, stroke=1)
    bay_mm = 2800.0
    tot_w_mm = bay_mm + 2.0 * pw_mm
    sc_f = min((lw - 95.0) / tot_w_mm, (lh - 140.0) / (fh_mm + 350.0))
    ox_f = lx + 50.0 + 0.5 * ((lw - 95.0) - tot_w_mm * sc_f)
    oy_f = ly + 110.0
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.3)
    c.line(ox_f - 14.0, oy_f, ox_f + tot_w_mm * sc_f + 14.0, oy_f)
    # 2 RC Pillars + Lower Masonry Plinth (800mm) + Upper Steel Louver Grille
    plinth_h = 800.0
    _sk.draw_material_hatch_box(c, ox_f, oy_f, pw_mm * sc_f, (fh_mm + 150.0) * sc_f, "rc", border_w=0.8)
    _sk.draw_material_hatch_box(c, ox_f + (pw_mm + bay_mm) * sc_f, oy_f, pw_mm * sc_f, (fh_mm + 150.0) * sc_f, "rc", border_w=0.8)
    _sk.draw_material_hatch_box(c, ox_f + pw_mm * sc_f, oy_f, bay_mm * sc_f, plinth_h * sc_f, "brick", border_w=0.75)
    # Upper vertical steel bars
    gx0 = ox_f + pw_mm * sc_f
    gw_b = bay_mm * sc_f
    gy0 = oy_f + plinth_h * sc_f
    gh_b = (fh_mm - plinth_h) * sc_f
    c.setFillColor(colors.white)
    c.rect(gx0, gy0, gw_b, gh_b, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#475569"))
    c.rect(gx0, gy0 + gh_b - 4.0, gw_b, 4.0, fill=1, stroke=1)
    c.rect(gx0, gy0 + 6.0, gw_b, 3.5, fill=1, stroke=1)
    for bi in range(1, 18):
        bx_bar = gx0 + gw_b * (bi / 18.0)
        c.line(bx_bar, gy0 + 9.5, bx_bar, gy0 + gh_b - 4.0)
    # Section cut line A-A across fence bay
    cut_x = gx0 + gw_b * 0.5
    c.setStrokeColor(colors.HexColor(_sk.Palette.ACCENT_RED_BRIGHT))
    c.setDash([5, 2, 1.5, 2], 0)
    c.line(cut_x, oy_f - 22.0, cut_x, oy_f + fh_mm * sc_f + 22.0)
    c.setDash()
    _sk.draw_text(c, cut_x + 4.0, oy_f + fh_mm * sc_f + 14.0, "A", f_bld, 5.5, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=l_clip)
    _sk.draw_text(c, cut_x + 4.0, oy_f - 22.0, "A", f_bld, 5.5, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=l_clip)
    _sk.draw_linear_dim_tcvn(c, ox_f + pw_mm * 0.5 * sc_f, oy_f, ox_f + (pw_mm * 1.5 + bay_mm) * sc_f, oy_f, -26.0, f"{int(bay_mm + pw_mm)} (Bước cột rào)", f_reg, font_size=4.9, clip_rect=l_clip)
    _sk.draw_linear_dim_tcvn(c, ox_f, oy_f, ox_f, oy_f + plinth_h * sc_f, -16.0, f"{int(plinth_h)}", f_reg, font_size=4.8, clip_rect=l_clip)
    _sk.draw_linear_dim_tcvn(c, ox_f, oy_f + plinth_h * sc_f, ox_f, oy_f + fh_mm * sc_f, -16.0, f"{int(fh_mm - plinth_h)}", f_reg, font_size=4.8, clip_rect=l_clip)
    _sk.draw_view_header(c, lx + lw * 0.5, ly + 18.5, "MẶT ĐỨNG ĐIỂN HÌNH KHOANG TƯỜNG RÀO", "1 : 25", f_bld, f_reg=f_reg, clip_rect=l_clip)

    # Middle Box: Fence & Foundation Cross-Section `MC A-A` (1:20)
    mx = lx + lw + 12.0
    mw = 264.0
    m_clip = (mx, ly, mx + mw, ly + lh)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(mx, ly, mw, lh, fill=1, stroke=1)
    cx_m = mx + mw * 0.50
    y_grd = ly + 215.0
    # Earth + Lean Concrete B10 + RC Strip Footing (900x250) + Neck & Grade Beam (220x300) + Brick Plinth (200) + Steel Grille
    _sk.draw_material_hatch_box(c, mx + 24.0, ly + 56.0, mw - 48.0, 44.0, "earth", border_w=0.6)
    _sk.draw_material_hatch_box(c, cx_m - 64.0, ly + 100.0, 128.0, 12.0, "concrete_mortar", border_w=0.65)
    _sk.draw_material_hatch_box(c, cx_m - 58.0, ly + 112.0, 116.0, 34.0, "rc", border_w=0.8)
    _sk.draw_material_hatch_box(c, cx_m - 18.0, ly + 146.0, 36.0, 69.0, "rc", border_w=0.8)
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.1)
    c.line(mx + 20.0, y_grd, mx + mw - 20.0, y_grd)
    _sk.draw_material_hatch_box(c, cx_m - 14.0, y_grd, 28.0, 112.0, "brick", border_w=0.8)
    _sk.draw_material_hatch_box(c, cx_m - 17.0, y_grd + 112.0, 34.0, 10.0, "stone_tile", bg_hex="#CBD5E1", border_w=0.75)
    _sk.draw_material_hatch_box(c, cx_m - 4.0, y_grd + 122.0, 8.0, 175.0, "steel", border_w=0.75)

    _sk.draw_linear_dim_tcvn(c, cx_m - 58.0, ly + 112.0, cx_m + 58.0, ly + 112.0, -20.0, "900 (Đáy móng rào)", f_reg, font_size=4.8, clip_rect=m_clip)
    _sk.draw_linear_dim_tcvn(c, cx_m + 58.0, ly + 112.0, cx_m + 58.0, y_grd, 16.0, "800 (Chôn móng)", f_reg, font_size=4.8, clip_rect=m_clip)
    _sk.draw_linear_dim_tcvn(c, cx_m + 20.0, y_grd, cx_m + 20.0, y_grd + 297.0, 22.0, f"{int(fh_mm)}", f_bld, font_size=5.0, color_hex=_sk.Palette.ACCENT_RED, clip_rect=m_clip)
    _sk.draw_level_flag_tcvn(c, mx + 22.0, y_grd, "-0.150", f_bld, side="right", font_size=4.8, clip_rect=m_clip)
    _sk.draw_view_header(c, mx + mw * 0.5, ly + 18.5, "MẶT CẮT MÓNG RÀO A-A", "1 : 20", f_bld, f_reg=f_reg, clip_rect=m_clip)
    c.restoreState()

    # Right Box: Fence & Footing Spec Table
    rx = mx + mw + 12.0
    rw = _sk.WORK_X1 - rx
    tbl = _sk.VectorTable(
        [_sk.TableColumn("Cấu kiện Tường rào", 112.0, "left"), _sk.TableColumn("Quy cách vật liệu & Thi công", rw - 112.0, "left")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.2, max_lines_per_cell=2,
    )
    prof_f = derive_project_dossier_profile(spec)
    tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 10.0, _sk.WORK_Y0 + 180.0, [
        {"cells": ["Móng băng tường rào", f"BTCT {prof_f['concrete_display']} rộng 900mm, cao 250mm trên lót BT B10 dày 100mm"]},
        {"cells": ["Đà kiềng & Cột rào", f"Cột BTCT 220×220 / 400×400 @2.8m · Đà kiềng 220×300 {prof_f['concrete_code']}"]},
        {"cells": ["Tường xây chân rào", f"Gạch đặc xây vữa XM M75 dày {prof_f['ext_wall_thk_mm']}mm cao 800mm + Giằng mũ"]},
        {"cells": ["Khung song thoáng", gm["fence_label"]]},
        {"cells": ["Khe lún tường rào", "Bố trí khe co giãn rộng 20mm chèn bitum mỗi 12–15m dài"]},
    ])


# ---------------------------------------------------------------------------
# Phase 4.1: Group 2 Thematic Floorplan Sheets
# ---------------------------------------------------------------------------
def _lookup_plan_xrefs(plan: list[dict[str, Any]]) -> dict[str, Any]:
    elev_by_side = {
        str(p.get("side")): str(p["code"])
        for p in plan
        if p.get("kind") == "ELEV" and p.get("side") and p.get("code")
    }
    sections = [p for p in plan if p.get("kind") == "SECTION" and p.get("code")]
    wc_sheets: dict[str, tuple[str, str]] = {}
    for p in plan:
        if p.get("kind") == "WC_PLAN_3D" and isinstance(p.get("wc"), dict):
            wc_d = p["wc"]
            cid = str(wc_d.get("cluster_id") or "WC1")
            for sp_id in (wc_d.get("space_ids") or [wc_d.get("wc_id")]):
                if sp_id:
                    wc_sheets[str(sp_id)] = (cid, str(p["code"]))
    op_detail_by_mark = {
        str((p.get("row") or {}).get("mark")): str(p["code"])
        for p in plan
        if p.get("kind") == "OPENING_DETAIL" and (p.get("row") or {}).get("mark")
    }
    return {
        "elev_by_side": elev_by_side,
        "sections": sections,
        "wc_sheets": wc_sheets,
        "op_detail_by_mark": op_detail_by_mark,
    }


def _render_storey_thematic_sheet(
    c,
    spec: dict[str, Any],
    sheet_item: dict[str, Any],
    plan: list[dict[str, Any]],
    cat_items: dict[str, Any],
    f_reg: str,
    f_bld: str,
    rev_dir: str | None,
) -> None:
    sid = sheet_item["storey_id"]
    kind = sheet_item["kind"]

    if kind == "ISO":
        _rb.draw_view_in_box(c, spec, f"iso_3d_{sid}", _sk.WORK_X0, _sk.WORK_Y0 + 38.0, _sk.WORK_W, _sk.WORK_H - 42.0, f_reg, f_bld, rev_dir=rev_dir)
        _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, _sk.WORK_Y0 + 24.0, sheet_item["title"], "Trục đo 3D", f_bld, f_reg=f_reg)
        return

    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    wide_table_panel = kind in ("WALL", "TILE", "CEIL", "DOOR")
    plan_w = 620.0 if wide_table_panel else 720.0
    plan_clip = (_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_X0 + plan_w, _sk.WORK_Y1)
    pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0 + 8.0, plan_w, _sk.WORK_H - 16.0, pad=72.0)
    placer = _sk.SmartTagPlacer(plan_clip)
    _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg, f_bld, placer=placer)

    mark_map = opening_mark_map(spec, cat_items)
    xrefs = _lookup_plan_xrefs(plan)
    spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid]

    # Pre-register ARCH external cross-reference markers (4 elevation arrows + section cut + WC callout) so tags never collide
    arch_xref_draw_ops: list[Any] = []
    if kind == "ARCH":
        q_bl, q_tr = pt_fn(0.0, 0.0), pt_fn(W, D)
        mid_x, mid_y = 0.5 * (q_bl[0] + q_tr[0]), 0.5 * (q_bl[1] + q_tr[1])
        elev_map = xrefs["elev_by_side"]
        arrow_specs = [
            ("front", mid_x, oy - 56.0, 90.0),
            ("rear", mid_x, q_tr[1] + 34.0, 270.0),
            ("left", ox - 60.0, mid_y - 54.0, 0.0),
            ("right", q_tr[0] + 34.0, mid_y - 54.0, 180.0),
        ]
        for s_name, ax_c, ay_c, ang_d in arrow_specs:
            tgt_el = elev_map.get(s_name)
            if tgt_el:
                ax_clamped = min(max(_sk.WORK_X0 + 18.0, ax_c), _sk.WORK_X0 + plan_w - 18.0)
                ay_clamped = min(max(_sk.WORK_Y0 + 18.0, ay_c), _sk.WORK_Y1 - 18.0)
                placer.placed.append((ax_clamped - 16.0, ay_clamped - 16.0, ax_clamped + 16.0, ay_clamped + 16.0))
                arch_xref_draw_ops.append(("elev", ax_clamped, ay_clamped, ang_d, tgt_el))

        if xrefs["sections"]:
            sec0 = xrefs["sections"][0]
            sec_code = str(sec0["code"])
            sec_lbl = str(sec0.get("section_label") or "1-1").split("-")[0]
            y_cut_mm = min(D - 800.0, max(800.0, float(sec0.get("y_cut_mm") or D * 0.42)))
            _, sy_cut = pt_fn(0.0, y_cut_mm)
            if abs(sy_cut - mid_y) < 28.0:
                sy_cut = mid_y + (32.0 if sy_cut >= mid_y else -32.0)
            sx1_c = max(_sk.WORK_X0 + 14.0, ox - 58.0)
            sx2_c = min(_sk.WORK_X0 + plan_w - 14.0, q_tr[0] + 34.0)
            placer.placed.append((sx1_c - 13.0, sy_cut - 13.0, sx1_c + 13.0, sy_cut + 13.0))
            placer.placed.append((sx2_c - 13.0, sy_cut - 13.0, sx2_c + 13.0, sy_cut + 13.0))
            arch_xref_draw_ops.append(("sec", sx1_c, sy_cut, sx2_c, sy_cut, f"{sec_lbl}-{sec_lbl}", sec_code))

        # First WC on this storey -> typed callout box pointing to WC_PLAN_3D sheet
        for sp in spaces:
            sp_id = str(sp.get("id") or "")
            if sp_id in xrefs["wc_sheets"] and sp.get("rect_mm"):
                cid, wc_code = xrefs["wc_sheets"][sp_id]
                rx_m, ry_m, rw_m, rd_m = [float(v) for v in sp["rect_mm"][:4]]
                wq0, wq1 = pt_fn(rx_m, ry_m), pt_fn(rx_m + rw_m, ry_m + rd_m)
                wx_box, wy_box = wq0[0] - 2.0, wq0[1] - 2.0
                ww_box, wh_box = (wq1[0] - wq0[0]) + 4.0, (wq1[1] - wq0[1]) + 4.0
                bx_est = wx_box + ww_box + 12.0
                by_est = wy_box + wh_box - 4.0
                bub_rect = (bx_est - 13.0, by_est - 13.0, bx_est + 13.0, by_est + 13.0)
                if placer.is_free(bub_rect, check_obstacles=False):
                    placer.placed.append(bub_rect)
                    arch_xref_draw_ops.append(("wc_callout", wx_box, wy_box, ww_box, wh_box, cid, wc_code))
                    break

    # Kind-specific floor overlays before walls/doors (defer text tags until after faded walls so pills sit cleanly on top)
    deferred_room_tags: list[tuple[float, float, str, str, float]] = []
    if kind == "TILE":
        fin_map = {f.get("space_id"): f for f in (spec.get("floor_finishes") or []) if f.get("storey_id") == sid}
        for sp in spaces:
            rect = sp.get("rect_mm")
            if not rect:
                continue
            x0, y0, sw, sd = [float(v) for v in rect]
            q0, q1 = pt_fn(x0, y0), pt_fn(x0 + sw, y0 + sd)
            fin = fin_map.get(sp.get("id"), {})
            tcode = fin.get("code", "ST1")
            slope_v = float(fin.get("slope_pct") or 0.0)
            c.saveState()
            c.setFillColor(colors.HexColor("#E0F2FE" if tcode == "ST4" else "#F8FAFC"))
            c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=0)
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.3)
            step = 800.0 * sc if "800" in str(fin.get("tile_mm")) else (300.0 * sc if "300" in str(fin.get("tile_mm")) else 600.0 * sc)
            step = max(4.0, step)
            gx = q0[0] + step
            while gx < q1[0] - 1.0:
                c.line(gx, q0[1], gx, q1[1])
                gx += step
            gy = q0[1] + step
            while gy < q1[1] - 1.0:
                c.line(q0[0], gy, q1[0], gy)
                gy += step
            # Tile start origin ⊕ at SW corner
            ox_org, oy_org = q0[0] + min(5.0, (q1[0] - q0[0]) * 0.2), q0[1] + min(5.0, (q1[1] - q0[1]) * 0.2)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.65)
            c.circle(ox_org, oy_org, 2.6, fill=0, stroke=1)
            c.line(ox_org - 3.6, oy_org, ox_org + 3.6, oy_org)
            c.line(ox_org, oy_org - 3.6, ox_org, oy_org + 3.6)
            # Wet-room floor drain ⊗ & slope arrow i%
            if slope_v > 0.0:
                dr_x, dr_y = q1[0] - min(6.0, (q1[0] - q0[0]) * 0.22), q0[1] + min(6.0, (q1[1] - q0[1]) * 0.22)
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setLineWidth(0.75)
                c.circle(dr_x, dr_y, 2.8, fill=1, stroke=1)
                c.line(dr_x - 1.8, dr_y - 1.8, dr_x + 1.8, dr_y + 1.8)
                c.line(dr_x - 1.8, dr_y + 1.8, dr_x + 1.8, dr_y - 1.8)
                c.line(0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), dr_x - 3.2, dr_y + 3.2)
            c.restoreState()
            lbl_tile = f"(+) {tcode} ({fin.get('tile_mm', '800×800')})" + (f" i={slope_v:.1f}%" if slope_v > 0 else "")
            deferred_room_tags.append((0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), lbl_tile, "#1E3A8A", 4.9))

    elif kind == "CEIL":
        ceil_map = {z.get("space_id"): z for z in (spec.get("ceiling_zones") or []) if z.get("storey_id") == sid}
        for sp in spaces:
            rect = sp.get("rect_mm")
            if not rect:
                continue
            x0, y0, sw, sd = [float(v) for v in rect]
            q0, q1 = pt_fn(x0, y0), pt_fn(x0 + sw, y0 + sd)
            cz = ceil_map.get(sp.get("id"), {})
            if cz:
                c.saveState()
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setDash(3, 2)
                c.rect(q0[0] + 6.0, q0[1] + 6.0, max(4.0, q1[0] - q0[0] - 12.0), max(4.0, q1[1] - q0[1] - 12.0), fill=0, stroke=1)
                c.setDash()
                for fx_r in (0.3, 0.7):
                    for fy_r in (0.3, 0.7):
                        lx_d = q0[0] + (q1[0] - q0[0]) * fx_r
                        ly_d = q0[1] + (q1[1] - q0[1]) * fy_r
                        c.setFillColor(colors.HexColor("#FEF08A"))
                        c.setStrokeColor(colors.HexColor("#DC2626"))
                        c.circle(lx_d, ly_d, 2.5, fill=1, stroke=1)
                c.restoreState()
                deferred_room_tags.append((0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"Trần H=+{cz.get('height_clear_mm', 2950)}", "#0369A1", 5.0))

    # Structural shell (45° brick hatch on ARCH, opening mark bubbles on ARCH & DOOR)
    _draw_storey_shell(
        c,
        spec,
        sid,
        pt_fn,
        sc,
        faded=(kind in ("FURN", "TILE", "DOOR", "CEIL")),
        hatch_walls=(kind == "ARCH"),
        highlight_walls=(kind == "WALL"),
        highlight_openings=(kind == "DOOR"),
        mark_map=mark_map,
        show_opening_marks=(kind in ("ARCH", "DOOR")),
        f_bld=f_bld,
        clip_rect=plan_clip,
        placer=placer,
    )
    for d_cx, d_cy, d_lbl, d_col, d_fs in deferred_room_tags:
        placer.place_tag(c, d_cx, d_cy, d_lbl, f_bld, d_fs, color_hex=d_col, draw_leader=False)

    # Wall thickness diamond tags `<2t>` / `<1t>` on WALL sheet
    if kind == "WALL":
        for idx_w, w in enumerate([w for w in (spec.get("walls") or []) if w.get("storey_id") == sid][:14]):
            p1, p2 = pt_fn(w["start_mm"][0], w["start_mm"][1]), pt_fn(w["end_mm"][0], w["end_mm"][1])
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 18.0:
                continue
            wtag = "<2t>" if float(w.get("thickness_mm") or 200.0) >= 180.0 else "<1t>"
            placer.place_tag(
                c, 0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]),
                wtag, f_bld, 4.7, color_hex="#9A3412" if wtag == "<2t>" else "#1E3A8A",
                draw_leader=(idx_w % 2 == 1),
            )

    # Fixtures on ARCH & FURN
    if kind in ("ARCH", "FURN"):
        for fi, fx in enumerate([f for f in (spec.get("fixtures") or []) if f.get("storey_id") == sid], start=1):
            sku = str(fx.get("sku") or "")
            citem = cat_items.get(sku) or {}
            bb = citem.get("bbox_mm") or [600, 600, 750]
            pos = fx.get("pos_mm") or [0, 0, 0]
            cx_f, cy_f = pt_fn(float(pos[0]), float(pos[1]))
            fw_pt, fd_pt = max(6.0, float(bb[0]) * sc), max(6.0, float(bb[1]) * sc)
            try:
                draw_fixture_symbol_pdf(c, sku, citem, cx_f, cy_f, fw_pt, fd_pt, float(fx.get("rot_deg") or 0.0), f_reg=f_reg, f_bld=f_bld)
            except Exception:
                pass
            if kind == "FURN":
                placer.place_tag(c, cx_f, cy_f, f"NT-{fi}", f_bld, 4.8, color_hex="#78350F")

    if kind == "ARCH":
        for sp in spaces:
            rect = sp.get("rect_mm")
            if not rect:
                continue
            x0, y0, sw, sd = [float(v) for v in rect]
            q0, q1 = pt_fn(x0, y0), pt_fn(x0 + sw, y0 + sd)
            area_m2 = round((sw * sd) / 1e6, 1)
            placer.place_tag(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"{sp.get('name', sp.get('id', ''))} ({area_m2}m²)", f_bld, 5.0, color_hex="#0F172A", draw_leader=False)

        # Render pre-registered dynamic typed cross-references
        for op_t in arch_xref_draw_ops:
            if op_t[0] == "elev":
                _sk.draw_elevation_arrow(c, op_t[1], op_t[2], op_t[3], op_t[4], f_bld)
            elif op_t[0] == "sec":
                _sk.draw_section_cut_line(c, op_t[1], op_t[2], op_t[3], op_t[4], op_t[5], op_t[6], f_bld)
            elif op_t[0] == "wc_callout":
                _sk.draw_detail_callout_box(c, op_t[1], op_t[2], op_t[3], op_t[4], op_t[5], op_t[6], f_bld, ref_kind="WC_PLAN_3D")

    # Right Side Specification Panel + On-Sheet Symbol Legend + North-South Compass Rose
    rx = _sk.WORK_X0 + plan_w + 12.0
    rw = _sk.WORK_X1 - rx
    r_clip = (rx, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1)
    y_cursor = _sk.WORK_Y1 - 10.0

    if kind == "WALL":
        walls_s = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
        l200 = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) / 1000.0 for w in walls_s if float(w.get("thickness_mm") or 200) >= 180)
        l100 = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) / 1000.0 for w in walls_s if float(w.get("thickness_mm") or 200) < 180)
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Ký hiệu & Loại tường", 156.0, "left"), _sk.TableColumn("Dài (md)", 68.0, "right"), _sk.TableColumn("DT (m²)", rw - 224.0, "right")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.2, max_lines_per_cell=1,
        )
        y_cursor, _ = tbl.draw_rows_fit(c, rx, y_cursor, 420.0, [
            {"cells": ["<2t> Tường gạch 200mm (bao che)", f"{l200:.1f}", f"{l200 * 3.1:.1f}"]},
            {"cells": ["<1t> Tường gạch 100mm (ngăn phòng)", f"{l100:.1f}", f"{l100 * 3.1:.1f}"]},
            {"cells": ["TỔNG KHỐI LƯỢNG TƯỜNG TẦNG", f"{l200 + l100:.1f}", f"{(l200 + l100) * 3.1:.1f}"], "bold": True},
        ])
    elif kind == "TILE":
        fins = [f for f in (spec.get("floor_finishes") or []) if f.get("storey_id") == sid]
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Mã", 40.0, "center"), _sk.TableColumn("Phòng", 112.0, "left"), _sk.TableColumn("Gạch", 64.0, "center"), _sk.TableColumn("Độ dốc / Điểm (+)", rw - 216.0, "left")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.5, row_pad_y=1.9, max_lines_per_cell=1,
        )
        y_cursor, _ = tbl.draw_rows_fit(c, rx, y_cursor, 280.0, [
            {"cells": [f["code"], str(f["space_name"]), str(f["tile_mm"]), f"(+) Góc SW · i={f['slope_pct']}%->(x)" if f.get("slope_pct") else "(+) Góc SW · Mạch 2mm"]}
            for f in fins[:16]
        ])
    elif kind == "DOOR":
        ops_s = [o for o in (spec.get("openings") or []) if o.get("storey_id") == sid]
        # Aggregate per canonical Đn/Sn mark on this storey (zero raw D-F1-/W-F1- IDs!)
        by_mk: dict[str, dict[str, Any]] = {}
        for o in ops_s:
            mk = mark_map.get(str(o.get("id") or ""), "Đ1")
            is_d = o.get("kind") == "door"
            sill_v = int(o.get("sill_height_mm") or (0 if is_d else 900))
            ent = by_mk.setdefault(mk, {
                "mark": mk,
                "type_vi": "Cửa đi" if is_d else "Cửa sổ",
                "dim": f"{int(o.get('width_mm') or 900)}×{int(o.get('height_mm') or (2200 if is_d else 1400))}",
                "sill": "±0" if is_d else f"+{sill_v}",
                "qty": 0,
                "detail_sheet": xrefs["op_detail_by_mark"].get(mk, "Nhóm 5"),
            })
            ent["qty"] += 1
            if xrefs["op_detail_by_mark"].get(mk):
                _sk.record_cross_ref(c, "OPENING_DETAIL", xrefs["op_detail_by_mark"][mk], label=mk)

        tbl = _sk.VectorTable(
            [
                _sk.TableColumn("Mã hiệu", 48.0, "center"),
                _sk.TableColumn("Loại", 52.0, "center"),
                _sk.TableColumn("KT Ô chờ", 78.0, "center"),
                _sk.TableColumn("Bậu", 42.0, "right"),
                _sk.TableColumn("SL", 34.0, "right"),
                _sk.TableColumn("Tờ CT", rw - 254.0, "center"),
            ],
            font_reg=f_reg, font_bld=f_bld, font_size=5.5, row_pad_y=1.9, max_lines_per_cell=1,
        )
        sorted_mks = sorted(by_mk.values(), key=lambda x: (not str(x["mark"]).startswith("Đ"), str(x["mark"])))
        y_cursor, _ = tbl.draw_rows_fit(c, rx, y_cursor, 280.0, [
            {
                "cells": [it["mark"], it["type_vi"], it["dim"], it["sill"], str(it["qty"]), it["detail_sheet"]],
                "cell_colors": {0: _sk.Palette.ACCENT_RED, 5: _sk.Palette.ACCENT_BLUE},
            }
            for it in sorted_mks[:20]
        ])
    elif kind == "CEIL":
        czs = [z for z in (spec.get("ceiling_zones") or []) if z.get("storey_id") == sid]
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Không gian", 116.0, "left"), _sk.TableColumn("Cao (mm)", 56.0, "right"), _sk.TableColumn("LED (m)", 52.0, "right"), _sk.TableColumn("Loại trần", rw - 224.0, "left")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.5, row_pad_y=1.9, max_lines_per_cell=1,
        )
        y_cursor, _ = tbl.draw_rows_fit(c, rx, y_cursor, 280.0, [
            {"cells": [z["space_name"], str(z["height_clear_mm"]), f"{z['cove_led_m']}", z["ceiling_type"]]}
            for z in czs[:16]
        ])

    # On-Sheet Symbol Legend Card & Construction Notes + North-South Compass Rose
    leg_top = min(y_cursor - 14.0, _sk.WORK_Y0 + 255.0) if wide_table_panel else (_sk.WORK_Y1 - 12.0)
    leg_card = _sk.LegendCard(f_reg, f_bld)
    y_after_leg = leg_card.draw(
        c, rx, leg_top, rw,
        "CHÚ THÍCH KÝ HIỆU TẠI CHỖ",
        [
            ("#DC2626", "Cột / Vách chịu lực BTCT"),
            ("#F8FAFC", "Tường gạch xây cắt hatch 45° TCVN"),
            ("#B91C1C", "Ký hiệu mã cửa đi (Đ1..Đn)"),
            ("#0284C7", "Ký hiệu mã cửa sổ (S1..Sn) / Phễu ⊗"),
            ("#FEF08A", "Thiết bị nội thất / Điểm đèn"),
        ],
    )
    note_y0 = y_after_leg - 16.0
    if note_y0 > _sk.WORK_Y0 + 115.0:
        _sk.draw_text(c, rx, note_y0, "GHI CHÚ THI CÔNG TẦNG:", f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=r_clip)
        on_notes = [
            "• Đối chiếu kích thước ô chờ cửa với bảng thống kê cửa trước khi xây chèn.",
            "• Kiểm tra cốt sàn âm khu WC (-20..-50mm) và ban công (-30mm).",
            "• Phối hợp vị trí lỗ chờ ống MEP xuyên dầm/sàn trước khi đổ bê tông.",
        ]
        cy_n = note_y0 - 13.0
        for on_t in on_notes:
            for wl in _sk.wrap_text_exact(on_t, f_reg, 5.4, rw - 6.0, max_lines=2):
                if cy_n < _sk.WORK_Y0 + 82.0:
                    break
                _sk.draw_text(c, rx, cy_n, wl, f_reg, 5.4, region="work", clip_rect=r_clip, max_w=rw - 6.0, auto_shrink=True)
                cy_n -= 10.0
            cy_n -= 2.5

    # Compass Rose in bottom-right of work sidebar
    north_ang = 90.0 - float(site.get("north_angle_deg") or 0.0)
    _sk.draw_compass_rose_tcvn(c, rx + 26.0, _sk.WORK_Y0 + 34.0, 14.0, f_bld, north_deg=north_ang, clip_rect=r_clip)
    _sk.draw_text(c, rx + 50.0, _sk.WORK_Y0 + 35.0, "HOA GIÓ ĐỊNH VỊ", f_bld, 5.8, color_hex="#0F172A", region="work", clip_rect=r_clip)
    _sk.draw_text(c, rx + 50.0, _sk.WORK_Y0 + 24.0, "Hướng Bắc công trình (B)", f_reg, 5.3, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=r_clip)


# ---------------------------------------------------------------------------
# Phase 4.2: Group 3 Elevations (with Opening Marks) & Dynamic Facade Wall Sections
# ---------------------------------------------------------------------------
def _draw_scene_in_box(
    c,
    scene: dict[str, Any],
    vx: float,
    vy: float,
    vw: float,
    vh: float,
    f_reg: str,
    f_bld: str,
    *,
    mark_map: dict[str, str] | None = None,
) -> int:
    x0, z0, x1, z1 = scene["bounds"]
    need = max((x1 - x0) / max(80.0, vw - 44.0), (z1 - z0) / max(80.0, vh - 44.0)) * 2.8346
    den = next((d for d in (50, 75, 100, 125, 150, 200, 250) if d >= need), 200)
    k = 2.8346 / den
    offx = vx + (vw - (x1 - x0) * k) * 0.5 - x0 * k
    offy = vy + (vh - (z1 - z0) * k) * 0.5 - z0 * k
    clip_b = (vx, vy, vx + vw, vy + vh)
    placer = _sk.SmartTagPlacer(clip_b)
    opening_centers: list[tuple[float, float, str]] = []

    for p in scene["prims"]:
        if p["t"] == "poly":
            pth = c.beginPath()
            for j, (a, b) in enumerate(p["pts"]):
                (pth.moveTo if j == 0 else pth.lineTo)(offx + a * k, offy + b * k)
            if p.get("closed", True):
                pth.close()
            c.setLineWidth(max(0.25, p["w"] * k))
            c.setStrokeColor(colors.HexColor(p["stroke"]))
            if p["fill"]:
                c.setFillColor(colors.HexColor(p["fill"]))
            c.drawPath(pth, fill=1 if p["fill"] else 0, stroke=1)
            oid = str(p.get("id") or "")
            if mark_map and oid in mark_map and p["pts"]:
                xs_p = [offx + pt[0] * k for pt in p["pts"]]
                ys_p = [offy + pt[1] * k for pt in p["pts"]]
                opening_centers.append((0.5 * (min(xs_p) + max(xs_p)), 0.5 * (min(ys_p) + max(ys_p)), mark_map[oid]))
        elif p["t"] == "line":
            c.setLineWidth(max(0.2, p["w"] * k))
            c.setStrokeColor(colors.HexColor(p["stroke"]))
            c.setDash(*((3, 2) if p["dash"] else ()))
            c.line(offx + p["a"][0] * k, offy + p["a"][1] * k, offx + p["b"][0] * k, offy + p["b"][1] * k)
            c.setDash()
        else:
            tx = offx + p["p"][0] * k
            ty = offy + p["p"][1] * k
            txt = str(p["s"] or "").strip()
            if not txt:
                continue
            fnt = f_bld if p["bold"] else f_reg
            fs = max(4.4, min(7.5, p["size"] * k))
            box_try = _sk._text_box(txt, tx, ty, fnt, fs, {"m": "center", "l": "left", "r": "right"}[p["anchor"]])
            if placer.is_free(box_try, check_obstacles=False):
                placer.placed.append(box_try)
                if p["anchor"] == "m":
                    _sk.draw_centred_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)
                elif p["anchor"] == "r":
                    _sk.draw_right_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)
                else:
                    _sk.draw_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)

    for ocx, ocy, mk in opening_centers:
        _sk.draw_opening_mark_bubble(c, ocx, ocy, mk, f_bld, r=5.4, clip_rect=clip_b, placer=placer)
    return den


def _render_dynamic_wall_section_sheet(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    cat_items: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """Render 100% `spec['storeys']`-driven Facade Wall Section (`idx=0` Porch/Entry vs `idx=1` Balcony/Eave)."""
    prof = derive_project_dossier_profile(spec)
    has_balc_or_louver = bool(prof["has_balcony"] or prof["has_louvers"])
    ws_idx = int(item.get("idx") or 0)
    occ = _occupied_storeys(spec)
    if not occ:
        occ = [{"id": "F1", "name_vi": "Tầng 1", "elevation_mm": 0.0, "height_mm": 3600.0}]

    top_mm = max(float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 3400.0) for s in occ)
    parapet_mm = 450.0 if prof["is_steel_roof"] else 900.0
    tot_h_mm = top_mm + parapet_mm + 600.0

    lx, ly, lw, lh = _sk.WORK_X0, _sk.WORK_Y0 + 8.0, 520.0, _sk.WORK_H - 14.0
    l_clip = (lx, ly, lx + lw, ly + lh)
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, ly, lw, lh, fill=1, stroke=1)

    sc = min((lh - 110.0) / max(4500.0, tot_h_mm), 0.115)
    y0_z = ly + 78.0
    wall_x = lx + 215.0
    ext_w_mm = int(prof["ext_wall_thk_mm"])
    sl_thk_mm = int(prof["typical_slab_thk_mm"])
    w_thk = max(11.0, ext_w_mm * sc)
    slab_thk = max(7.0, sl_thk_mm * sc)
    beam_h = max(14.0, 350.0 * sc)
    mk_map = opening_mark_map(spec, cat_items)
    front_door_mk = next((m for m in mk_map.values() if m.startswith("Đ")), "Đ1")
    win_mk = next((m for m in mk_map.values() if m.startswith("S")), "S1")

    # Foundation Grade Beam, Plinth & Earth Hatch at ±0.000
    _sk.draw_material_hatch_box(c, lx + 42.0, y0_z - 36.0, 340.0, 24.0, "earth", border_w=0.55)
    _sk.draw_material_hatch_box(c, wall_x - 10.0, y0_z - 28.0, w_thk + 20.0, 28.0, "rc", border_w=0.8)
    _sk.draw_material_hatch_box(c, lx + 48.0, y0_z - 12.0, (wall_x - 10.0) - (lx + 48.0), 12.0, "rc", border_w=0.7)

    for fl_i, st in enumerate(occ):
        z_bot = float(st.get("elevation_mm") or 0.0)
        h_st = float(st.get("height_mm") or 3400.0)
        z_top = z_bot + h_st
        yb = y0_z + z_bot * sc
        yt = y0_z + z_top * sc

        # Interior RC Floor Slab / Ring-Beam at top of storey
        if not (fl_i == len(occ) - 1 and prof["is_steel_roof"] and not prof["has_rc_roof_slab"]):
            _sk.draw_material_hatch_box(c, lx + 48.0, yt - slab_thk, (wall_x + w_thk) - (lx + 48.0), slab_thk, "rc", border_w=0.75)
        _sk.draw_material_hatch_box(c, wall_x, yt - beam_h, w_thk, beam_h, "rc", border_w=0.8)

        if ws_idx == 0:
            # SHEET 1: Main Entry Axis — F1 Entry Steps + Main Door + Porch Canopy; Upper Windows + Sill Spandrels
            if fl_i == 0:
                n_st_draw = min(4, max(1, int(prof["entry_step_count"])))
                for si_st in range(n_st_draw):
                    sx_s = wall_x + w_thk + si_st * 22.0
                    sh_s = (n_st_draw - si_st) * (20.0 / n_st_draw)
                    _sk.draw_material_hatch_box(c, sx_s, yb - 20.0, 22.0, sh_s, "brick", border_w=0.65)
                door_top_y = min(yt - beam_h, yb + 2700.0 * sc)
                _sk.draw_material_hatch_box(c, wall_x + w_thk * 0.3, yb, w_thk * 0.4, max(12.0, door_top_y - yb), "glass", border_w=0.65)
                if door_top_y < yt - beam_h - 2.0:
                    _sk.draw_material_hatch_box(c, wall_x, door_top_y, w_thk, (yt - beam_h) - door_top_y, "brick", border_w=0.7)
                can_w = 82.0
                _sk.draw_material_hatch_box(c, wall_x + w_thk, yt - slab_thk * 1.1, can_w, slab_thk * 1.1, "rc", border_w=0.8)
                c.arc(wall_x + w_thk + can_w - 8.0, yt - slab_thk * 1.1 - 2.5, wall_x + w_thk + can_w - 4.0, yt - slab_thk * 1.1 + 1.5, 0, 180)
                _sk.draw_opening_mark_bubble(c, wall_x - 18.0, 0.5 * (yb + door_top_y), front_door_mk, f_bld, r=5.4, clip_rect=l_clip)
            else:
                sill_y = yb + min(h_st * 0.32, 900.0) * sc
                win_top = min(yt - beam_h, yb + 2300.0 * sc)
                _sk.draw_material_hatch_box(c, wall_x, yb, w_thk, max(8.0, sill_y - yb), "brick", border_w=0.75)
                _sk.draw_material_hatch_box(c, wall_x + w_thk * 0.3, sill_y, w_thk * 0.4, max(10.0, win_top - sill_y), "glass", border_w=0.65)
                _sk.draw_material_hatch_box(c, wall_x + w_thk, win_top, 20.0, 5.0, "rc", border_w=0.65)
                _sk.draw_opening_mark_bubble(c, wall_x - 18.0, 0.5 * (sill_y + win_top), win_mk, f_bld, r=5.2, clip_rect=l_clip)
        elif has_balc_or_louver:
            # SHEET 2A: Balcony Cantilever, Water-Stop Curb, Railing & Louver System (for buildings with balconies/louvers)
            door_top = min(yt - beam_h, yb + 2400.0 * sc)
            _sk.draw_material_hatch_box(c, wall_x + w_thk * 0.28, yb, w_thk * 0.44, max(12.0, door_top - yb), "glass", border_w=0.65)
            balc_w = 96.0
            _sk.draw_material_hatch_box(c, wall_x + w_thk, yt - slab_thk, balc_w, slab_thk * 0.92, "rc", border_w=0.8)
            curb_x = wall_x + w_thk + balc_w - 10.0
            _sk.draw_material_hatch_box(c, curb_x, yt - 0.5, 10.0, max(8.0, 150.0 * sc), "brick", border_w=0.7)
            rail_h_pt = max(24.0, 1100.0 * sc)
            if fl_i < len(occ) - 1:
                _sk.draw_material_hatch_box(c, curb_x + 2.5, yt + max(8.0, 150.0 * sc), 5.0, rail_h_pt, "glass", border_w=0.7)
            if fl_i >= 1 and prof["has_louvers"]:
                lv_x = wall_x + w_thk + balc_w + 8.0
                n_blades = 7
                for bi in range(n_blades):
                    by_lv = yb + (yt - yb) * ((bi + 0.6) / (n_blades + 0.5))
                    _sk.draw_material_hatch_box(c, lv_x, by_lv, 11.0, 4.2, "wood", bg_hex="#FDE68A", border_w=0.6)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.setLineWidth(0.9)
                c.line(lv_x + 5.5, yb, lv_x + 5.5, yt)
        else:
            # SHEET 2B: Exterior Window Sill Wall + Hood + Pitched/Eave Roof Overhang (for 1F / non-balcony buildings)
            sill_y = yb + min(h_st * 0.30, 900.0) * sc
            win_top = min(yt - beam_h, yb + 2250.0 * sc)
            _sk.draw_material_hatch_box(c, wall_x, yb, w_thk, max(10.0, sill_y - yb), "brick", border_w=0.75)
            _sk.draw_material_hatch_box(c, wall_x + w_thk * 0.28, sill_y, w_thk * 0.44, max(12.0, win_top - sill_y), "glass", border_w=0.65)
            if win_top < yt - beam_h - 2.0:
                _sk.draw_material_hatch_box(c, wall_x, win_top, w_thk, (yt - beam_h) - win_top, "brick", border_w=0.7)
            _sk.draw_material_hatch_box(c, wall_x + w_thk, win_top, 26.0, 6.0, "rc", border_w=0.65)
            _sk.draw_material_hatch_box(c, wall_x + w_thk - 2.0, sill_y - 4.0, 14.0, 4.5, "stone_tile", border_w=0.6)
            _sk.draw_opening_mark_bubble(c, wall_x - 18.0, 0.5 * (sill_y + win_top), win_mk, f_bld, r=5.2, clip_rect=l_clip)
            if fl_i == len(occ) - 1:
                # Sloped eave overhang + gutter at top of wall
                eave_w = 88.0
                p_ev = c.beginPath()
                p_ev.moveTo(wall_x, yt + 14.0)
                p_ev.lineTo(wall_x + w_thk + eave_w, yt - 14.0)
                p_ev.lineTo(wall_x + w_thk + eave_w, yt - 20.0)
                p_ev.lineTo(wall_x, yt + 6.0)
                p_ev.close()
                c.setFillColor(colors.HexColor("#CBD5E1"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.drawPath(p_ev, fill=1, stroke=1)

        # True Storey Height Dimension + Level Flag from `spec['storeys']`
        _sk.draw_linear_dim_tcvn(c, lx + 48.0, yb, lx + 48.0, yt, -16.0, f"{int(round(h_st))}", f_reg, font_size=4.9, clip_rect=l_clip)
        _sk.draw_level_flag_tcvn(c, lx + 56.0, yb, _fmt_elev_m(z_bot), f_bld, side="right", font_size=4.9, clip_rect=l_clip)

    # Roof Parapet / Gable Ring Wall & Top Level Flag
    y_roof = y0_z + top_mm * sc
    p_h_pt = max(14.0, parapet_mm * sc)
    _sk.draw_material_hatch_box(c, wall_x, y_roof, w_thk, p_h_pt, "brick", border_w=0.75)
    _sk.draw_material_hatch_box(c, wall_x - 3.0, y_roof + p_h_pt, w_thk + 6.0, 5.0, "stone_tile", border_w=0.7)
    _sk.draw_level_flag_tcvn(c, lx + 56.0, y_roof, _fmt_elev_m(top_mm), f_bld, side="right", font_size=4.9, clip_rect=l_clip)
    _sk.draw_linear_dim_tcvn(c, lx + 48.0, y0_z, lx + 48.0, y_roof, -32.0, f"{int(round(top_mm))}", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=l_clip)

    hdr_view = (
        "MẶT CẮT TƯỜNG MẶT TIỀN 1-1 QUA SẢNH & CỬA CHÍNH"
        if ws_idx == 0
        else (
            "MẶT CẮT TƯỜNG MẶT TIỀN 2-2 QUA BAN CÔNG & HỆ LAM"
            if has_balc_or_louver
            else "MẶT CẮT TƯỜNG NGOÀI 2-2 QUA BẬU CỬA SỔ & DIỀM MÁI"
        )
    )
    _sk.draw_view_header(c, lx + lw * 0.5, ly + 18.5, hdr_view, "1 : 25", f_bld, f_reg=f_reg, clip_rect=l_clip)
    c.restoreState()

    # Right Side: Distinct Enlarged 1:5 Construction Node + Specification Table
    rx = lx + lw + 12.0
    rw = _sk.WORK_X1 - rx
    r_clip = (rx, ly, _sk.WORK_X1, ly + lh)
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, ly + 250.0, rw, lh - 250.0, fill=1, stroke=1)
    nx0, ny0 = rx + 80.0, ly + 355.0
    if ws_idx == 0:
        # Enlarged 1:5 RC Canopy Drip Groove & Window Head Flashing Detail
        _sk.draw_material_hatch_box(c, nx0, ny0 + 70.0, 56.0, 110.0, "brick", border_w=0.8)
        _sk.draw_material_hatch_box(c, nx0, ny0 + 34.0, 270.0, 36.0, "rc", border_w=0.85)
        c.setFillColor(colors.white)
        c.circle(nx0 + 242.0, ny0 + 34.0, 7.0, fill=1, stroke=1)
        _sk.draw_material_hatch_box(c, nx0 + 18.0, ny0 - 44.0, 20.0, 78.0, "glass", border_w=0.7)
        _sk.draw_linear_dim_tcvn(c, nx0 + 270.0, ny0 + 34.0, nx0 + 270.0, ny0 + 70.0, 18.0, str(sl_thk_mm), f_reg, font_size=5.0, clip_rect=r_clip)
        _sk.draw_text(c, rx + 14.0, ly + lh - 22.0, "CHI TIẾT Ô VĂNG SẢNH & CHỈ NHỎ GIỌT (1:5)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=r_clip)
        _sk.draw_text(c, nx0 + 135.0, ny0 + 10.0, "Rãnh chỉ móc nước 15×10mm cách mép 30mm", f_bld, 5.4, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
        tbl_rows = [
            {"cells": ["Số tầng khai triển", f"{len(occ)} tầng chính + Đỉnh mái (+{top_mm/1000:.2f}m)"]},
            {"cells": ["Tường bao mặt tiền", f"Gạch xây vữa M75 dày {ext_w_mm}mm, trát ngoài vữa M75 chống thấm"]},
            {"cells": ["Ô văng sảnh chính", f"Bản BTCT {prof['concrete_display']} dày {sl_thk_mm}mm, soi rãnh móc nước 15×10mm"]},
            {"cells": ["Sơn hoàn thiện", "01 lớp lót kháng kiềm + 02 lớp sơn ngoại thất chống bám bẩn UV"]},
        ]
    elif has_balc_or_louver:
        # Enlarged 1:5 Louver Blade Bracket & Balcony Water-Stop Curb Detail
        _sk.draw_material_hatch_box(c, nx0, ny0, 240.0, 34.0, "rc", border_w=0.85)
        _sk.draw_material_hatch_box(c, nx0 + 196.0, ny0 + 34.0, 44.0, 42.0, "brick", border_w=0.8)
        _sk.draw_material_hatch_box(c, nx0, ny0 + 34.0, 196.0, 10.0, "water", border_w=0.55)
        _sk.draw_material_hatch_box(c, nx0 + 210.0, ny0 + 76.0, 16.0, 95.0, "glass", border_w=0.75)
        for l_i in range(3):
            _sk.draw_material_hatch_box(c, nx0 + 258.0, ny0 + 48.0 + l_i * 42.0, 36.0, 14.0, "wood", bg_hex="#FDE68A", border_w=0.75)
            _sk.draw_material_hatch_box(c, nx0 + 240.0, ny0 + 52.0 + l_i * 42.0, 18.0, 6.0, "steel", border_w=0.65)
        _sk.draw_linear_dim_tcvn(c, nx0 + 196.0, ny0 + 34.0, nx0 + 196.0, ny0 + 76.0, -18.0, "120 (Gờ chắn)", f_reg, font_size=4.9, clip_rect=r_clip)
        _sk.draw_text(c, rx + 14.0, ly + lh - 22.0, "CHI TIẾT GỜ CHẮN NƯỚC BAN CÔNG & PÁT LAM (1:5)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
        louvers = spec.get("parametric_louvers") or []
        lv_desc = f"{len(louvers)} cụm lam thiết kế" if louvers else "Hệ gờ chắn nắng mặt đứng theo kiến trúc"
        tbl_rows = [
            {"cells": ["Hệ chắn nắng", lv_desc]},
            {"cells": ["Kết cấu sàn BC", f"Bản BTCT {prof['concrete_display']} dày {sl_thk_mm}mm + rãnh móc nước"]},
            {"cells": ["Gờ chắn nước BC", "Gờ xây/BTCT cao 120mm, quét vén chống thấm Sika cao >= 250mm"]},
            {"cells": ["Hạ cốt ban công", "Âm -30mm so với nền phòng trong + Ống thoát sàn D60 & lỗ tràn"]},
        ]
    else:
        # Enlarged 1:5 Sloped Exterior Window Sill Drip & Roof Eave Gutter Node
        _sk.draw_material_hatch_box(c, nx0, ny0 - 28.0, 96.0, 92.0, "brick", border_w=0.8)
        _sk.draw_material_hatch_box(c, nx0 - 6.0, ny0 + 64.0, 134.0, 18.0, "stone_tile", bg_hex="#CBD5E1", border_w=0.8)
        c.setFillColor(colors.white)
        c.circle(nx0 + 114.0, ny0 + 64.0, 5.0, fill=1, stroke=1)
        _sk.draw_material_hatch_box(c, nx0 + 36.0, ny0 + 82.0, 22.0, 92.0, "glass", border_w=0.75)
        _sk.draw_linear_dim_tcvn(c, nx0, ny0 - 28.0, nx0 + 96.0, ny0 - 28.0, -16.0, str(ext_w_mm), f_reg, font_size=4.9, clip_rect=r_clip)
        _sk.draw_text(c, rx + 14.0, ly + lh - 22.0, "CHI TIẾT BẬU CỬA SỔ VÁT DỐC & CHỈ MÓC NƯỚC (1:5)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
        _sk.draw_text(c, nx0 + 105.0, ny0 + 44.0, "Gờ đá vươn 35mm + Rãnh móc nước 10×8mm", f_bld, 5.3, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
        tbl_rows = [
            {"cells": ["Loại mái công trình", prof["roof_label"]]},
            {"cells": ["Tường bao ngoài", f"Gạch xây vữa XM M75 dày {ext_w_mm}mm + Trát ngoài chống thấm"]},
            {"cells": ["Bậu cửa sổ ngoài", "Vát dốc ra ngoài i = 3..5% + Gờ vươn 35mm có chỉ móc nước"]},
            {"cells": ["Diềm mái & Xối nước", "Sê-nô / Máng thu nước mưa D90 đảm bảo thoát nước nhanh"]},
        ]
    c.restoreState()

    tbl = _sk.VectorTable(
        [_sk.TableColumn("Hạng mục mặt tiền", 120.0, "left"), _sk.TableColumn("Thông số kỹ thuật thi công", rw - 120.0, "left")],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.1, max_lines_per_cell=2,
    )
    tbl.draw_rows_fit(c, rx, ly + 236.0, ly + 6.0, tbl_rows)


def _render_interior_persp_sheet(c, spec: dict[str, Any], f_reg: str, f_bld: str, rev_dir: str | None) -> None:
    """Render unified 2×2 Interior Design 3D Perspectives sheet synced 1:1 with `interior_studio` & Stage 06."""
    ist = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    pal = ist.get("palette") or {}
    icams = [cm for cm in (spec.get("interior_cameras") or []) if isinstance(cm, dict)][:4]
    occ = _occupied_storeys(spec)

    left_w = _sk.WORK_W * 0.645
    right_x = _sk.WORK_X0 + left_w + 12.0
    right_w = _sk.WORK_X1 - right_x

    # 2x2 perspective cards on left with crisp padding (keeps ink density well below 48%)
    gap_x, gap_y = 12.0, 14.0
    cw = (left_w - gap_x) * 0.5
    ch = (_sk.WORK_H - 18.0 - gap_y) * 0.5
    slots = [
        (_sk.WORK_X0, _sk.WORK_Y0 + 12.0 + ch + gap_y),
        (_sk.WORK_X0 + cw + gap_x, _sk.WORK_Y0 + 12.0 + ch + gap_y),
        (_sk.WORK_X0, _sk.WORK_Y0 + 12.0),
        (_sk.WORK_X0 + cw + gap_x, _sk.WORK_Y0 + 12.0),
    ]
    for i, (sx, sy) in enumerate(slots):
        cap_h = 18.0
        bx, by, bw, bh = sx, sy + cap_h, cw, ch - cap_h
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.65)
        c.roundRect(sx, sy, cw, ch, 2.5, fill=1, stroke=1)
        c.restoreState()

        if i < len(icams):
            cm = icams[i]
            vkey = f"interior_cam_{i}"
            info = _rb.get_or_render_view(spec, vkey, rev_dir=rev_dir)
            if info["mode"] == "png" and info["png_path"]:
                _rb.draw_view_in_box(c, spec, vkey, bx + 2.0, by + 2.0, bw - 4.0, bh - 4.0, f_reg, f_bld, rev_dir=rev_dir)
            else:
                sid_fb = str(cm.get("storey_id") or (occ[0]["id"] if occ else "F1"))
                _rb.draw_view_in_box(c, spec, f"iso_3d_{sid_fb}", bx + 2.0, by + 2.0, bw - 4.0, bh - 4.0, f_reg, f_bld, rev_dir=rev_dir)
            lbl = f"{i + 1}. {cm.get('room_name') or 'Không gian nội thất'} ({cm.get('storey_id') or 'F1'})"
            src_tag = "Cycles 3D" if info["mode"] == "png" else "Trục đo 3D"
        else:
            sid_fb = str(occ[min(i, len(occ) - 1)].get("id") or "F1") if occ else "F1"
            _rb.draw_view_in_box(c, spec, f"iso_3d_{sid_fb}", bx + 2.0, by + 2.0, bw - 4.0, bh - 4.0, f_reg, f_bld, rev_dir=rev_dir)
            lbl = f"{i + 1}. Phối cảnh cắt lớp 3D tầng {sid_fb}"
            src_tag = "Trục đo 3D"

        _sk.draw_text(
            c, sx + 6.0, sy + 5.8, lbl, f_bld, 5.7,
            color_hex="#0F172A", region="work",
            clip_rect=(sx + 2.0, sy, sx + cw - 52.0, sy + cap_h),
            max_w=cw - 58.0, auto_shrink=True,
        )
        _sk.draw_text(
            c, sx + cw - 48.0, sy + 5.8, src_tag, f_reg, 5.0,
            color_hex="#1E40AF", region="work",
            clip_rect=(sx + cw - 52.0, sy, sx + cw - 2.0, sy + cap_h),
            max_w=46.0, auto_shrink=True,
        )

    # Right side: Interior Studio DNA palette swatches + Interior Elements schedule
    y_cur = _sk.WORK_Y1 - 10.0
    style_title = str(ist.get("style_name_vi") or "Phong cách nội thất đồng bộ")
    _sk.draw_text(
        c, right_x, y_cur,
        "1. PHONG CÁCH & BẢNG MÀU NỘI THẤT",
        f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
        clip_rect=(right_x, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, _sk.WORK_Y1), max_w=right_w, auto_shrink=True,
    )
    y_cur -= 13.0
    _sk.draw_text(
        c, right_x, y_cur,
        f"Style DNA: {style_title} · Bo góc R={ist.get('corner_bevel_mm', 25)}mm",
        f_reg, 5.5, color_hex="#334155", region="work",
        clip_rect=(right_x, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, _sk.WORK_Y1), max_w=right_w, auto_shrink=True,
    )
    y_cur -= 10.0

    swatch_defs = [
        ("wood_primary_hex", "Gỗ chính", "#C89664"),
        ("wood_secondary_hex", "Gỗ nhấn", "#8F6139"),
        ("wall_panel_hex", "Vách / Sơn", "#EFE7DA"),
        ("stone_accent_hex", "Đá vân mây", "#EAE3D6"),
        ("upholstery_hex", "Vải / Nệm", "#DDD4C6"),
        ("accent_fabric_hex", "Nhấn màu", "#647A5C"),
        ("metal_trim_hex", "Kim loại", "#BFA37A"),
    ]
    sw_w = (right_w - 6.0) * 0.5
    sw_h = 18.0
    for si, (pkey, plbl, pdef) in enumerate(swatch_defs):
        hx = str(pal.get(pkey) or pdef)
        col_i = si % 2
        row_i = si // 2
        sx0 = right_x + col_i * (sw_w + 6.0)
        sy0 = y_cur - (row_i + 1) * (sw_h + 4.0)
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.45)
        c.roundRect(sx0, sy0, sw_w, sw_h, 2.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(hx))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.rect(sx0 + 3.0, sy0 + 3.0, 20.0, sw_h - 6.0, fill=1, stroke=1)
        c.restoreState()
        _sk.draw_text(
            c, sx0 + 27.0, sy0 + 6.5, f"{plbl} ({hx})", f_reg, 5.0,
            color_hex="#0F172A", region="work",
            clip_rect=(sx0 + 25.0, sy0, sx0 + sw_w - 2.0, sy0 + sw_h), max_w=sw_w - 28.0, auto_shrink=True,
        )

    n_rows_sw = (len(swatch_defs) + 1) // 2
    y_cur = y_cur - n_rows_sw * (sw_h + 4.0) - 12.0

    _sk.draw_text(
        c, right_x, y_cur,
        "2. DANH MỤC HẠNG MỤC HOÀN THIỆN NỘI THẤT",
        f_bld, 6.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
        clip_rect=(right_x, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, _sk.WORK_Y1), max_w=right_w, auto_shrink=True,
    )
    ie_rows = []
    for ie in (spec.get("interior_elements") or [])[:22]:
        if not isinstance(ie, dict):
            continue
        ie_rows.append({
            "cells": [
                str(ie.get("storey_id") or "F1"),
                str(ie.get("name") or ie.get("kind") or ""),
                f"{float(ie.get('qty') or 0):.1f} {ie.get('unit') or ''}",
            ]
        })
    if not ie_rows:
        ie_rows.append({"cells": ["-", "Chưa kích hoạt Interior Studio chi tiết", "-"]})
    ie_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tầng", 32.0, "center"),
            _sk.TableColumn("Hạng mục millwork / hoàn thiện", right_w - 86.0, "left"),
            _sk.TableColumn("KL", 54.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.0, row_pad_y=1.8, max_lines_per_cell=1, min_row_h=11.5,
    )
    ie_tbl.draw_rows_fit(c, right_x, y_cur - 10.0, _sk.WORK_Y0 + 14.0, ie_rows)


# ---------------------------------------------------------------------------
# Unified Single-Sheet Dispatcher (powers BOTH full PDF build & `<2s` cold render)
# ---------------------------------------------------------------------------
def render_single_arch_sheet_item(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    plan: list[dict[str, Any]],
    cat_items: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    company_dir: str | None = None,
    rev_dir: str | None = None,
) -> str:
    """Render any single planned architectural sheet item (`G0..G5`) and call `c.showPage()`."""
    code = str(item["code"])
    total_sheets = len(plan)
    s_idx = int(item.get("sheet_index") or 1)
    grp = str(item.get("group") or "")
    kind = str(item.get("kind") or "")

    _draw_arch_tb(
        c,
        spec,
        code,
        str(item["title"]),
        str(item.get("scale") or "1 : 75"),
        f_reg,
        f_bld,
        sheet_index=s_idx,
        total_sheets=total_sheets,
        company_dir=company_dir,
    )

    if grp == "G0":
        if kind == "COVER_TOC":
            _render_cover_toc_sheet(c, spec, item, plan, f_reg, f_bld, rev_dir)
        else:
            _render_graphic_legend_sheet(c, spec, f_reg, f_bld)

    elif grp == "G1":
        if kind == "AXON_VIEW":
            vnm = str(item.get("view_name") or "persp_45_left")
            _rb.draw_view_in_box(c, spec, vnm, _sk.WORK_X0, _sk.WORK_Y0 + 38.0, _sk.WORK_W, _sk.WORK_H - 42.0, f_reg, f_bld, rev_dir=rev_dir)
            _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, _sk.WORK_Y0 + 24.0, str(item["title"]), "Trục đo 3D", f_bld, f_reg=f_reg)
        elif kind == "PLAN_COLOR":
            occ = _occupied_storeys(spec)
            n_occ_c = max(1, len(occ))
            all_spaces = [sp for sp in (spec.get("spaces") or []) if isinstance(sp, dict)]
            legend_w = 228.0
            plans_w = _sk.WORK_W - legend_w - 10.0
            n_rows_c = 1 if n_occ_c <= 3 else (2 if n_occ_c <= 6 else 3)
            n_cols_c = max(1, math.ceil(n_occ_c / n_rows_c))
            gap_cx = 10.0
            gap_cy = 24.0 if n_rows_c > 1 else 12.0
            cw = (plans_w - max(0, n_cols_c - 1) * gap_cx) / n_cols_c
            avail_h_tot = _sk.WORK_H - 24.0
            ch = (avail_h_tot - max(0, n_rows_c - 1) * gap_cy) / n_rows_c

            def _color_meta(sp_kind: str) -> tuple[str, str]:
                k = str(sp_kind or "").lower()
                if any(x in k for x in ("wc", "bath", "toilet")):
                    return ("Khu vệ sinh (WC)", "#DBEAFE")
                if "kitchen" in k:
                    return ("Bếp & Phòng ăn", "#DCFCE7")
                if any(x in k for x in ("living", "dining", "shop", "office")):
                    return ("Phòng khách / Kinh doanh", "#FEF3C7")
                if "bed" in k or "study" in k:
                    return ("Phòng ngủ / Làm việc", "#EDE9FE")
                if any(x in k for x in ("stair", "hall", "corridor", "lobby", "lift")):
                    return ("Giao thông & Sảnh", "#F1F5F9")
                if any(x in k for x in ("balcony", "porch", "terrace", "yard", "court", "garage")):
                    return ("Sân / Ban công / Sảnh", "#FFEDD5")
                return ("Không gian phụ trợ", "#FEF9C3")

            used_legend: dict[str, str] = {}
            area_rows: list[dict[str, Any]] = []
            total_color_m2 = 0.0

            for i, st in enumerate(occ):
                sid = str(st.get("id") or f"F{i + 1}")
                row_idx = i // n_cols_c
                col_idx = i % n_cols_c
                vx = _sk.WORK_X0 + col_idx * (cw + gap_cx)
                vy_cell = _sk.WORK_Y0 + 24.0 + (n_rows_c - 1 - row_idx) * (ch + gap_cy)
                st_spaces = [sp for sp in all_spaces if sp.get("storey_id") == sid and sp.get("rect_mm")]
                st_m2 = sum(
                    float(sp.get("area_m2") or (float(sp["rect_mm"][2]) * float(sp["rect_mm"][3]) / 1e6))
                    for sp in st_spaces
                )
                v_info = _rb.get_or_render_view(spec, f"plan_color_{sid}", rev_dir=rev_dir)
                for sp in st_spaces:
                    x0, y0, sw, sd = [float(v) for v in sp["rect_mm"]]
                    lbl_group, col_hex = _color_meta(str(sp.get("kind") or ""))
                    used_legend.setdefault(lbl_group, col_hex)
                    rm_name = str(sp.get("name_vi") or sp.get("name") or sp.get("id") or "")
                    rm_m2 = float(sp.get("area_m2") or (sw * sd / 1e6))
                    total_color_m2 += rm_m2
                    area_rows.append({"cells": [sid, rm_name, f"{rm_m2:.1f}"]})

                if v_info["mode"] == "png" and v_info["png_path"]:
                    _rb.draw_view_in_box(c, spec, f"plan_color_{sid}", vx, vy_cell + 12.0, cw, ch - 14.0, f_reg, f_bld, rev_dir=rev_dir)
                    _sk.draw_view_header(c, vx + cw * 0.5, vy_cell + 2.0, f"{st.get('name_vi') or sid} ({st_m2:.1f} m²)", "Phối màu 3D", f_bld, f_reg=f_reg)
                    continue

                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#94A3B8"))
                c.rect(vx, vy_cell, cw, ch, fill=1, stroke=1)
                hdr_h = 16.0 if n_rows_c > 1 else 18.0
                c.setFillColor(colors.HexColor("#1E293B"))
                c.rect(vx, vy_cell + ch - hdr_h, cw, hdr_h, fill=1, stroke=0)
                elev_m = float(st.get("elevation_mm") or 0.0) / 1000.0
                st_title = str(st.get("name_vi") or st.get("name") or sid)
                _sk.draw_centred_text(
                    c, vx + cw * 0.5, vy_cell + ch - hdr_h + 4.5,
                    f"{st_title} ({sid}) · Cốt {elev_m:+.2f}m · {st_m2:.1f} m²",
                    f_bld, 5.8 if n_rows_c > 1 else 6.2, color_hex="#FFFFFF", region="work",
                    clip_rect=(vx, vy_cell + ch - hdr_h, vx + cw, vy_cell + ch), max_w=cw - 10.0, auto_shrink=True,
                )

                site = spec.get("site") or {}
                W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
                pt_fn, _, _, sc = _plan_xform(W, D, vx, vy_cell + 14.0, cw, ch - hdr_h - 18.0, pad=12.0 if n_rows_c > 1 else 16.0)
                room_labels: list[tuple[float, float, float, float, str, float, str]] = []
                for sp in st_spaces:
                    x0, y0, sw, sd = [float(v) for v in sp["rect_mm"]]
                    q0, q1 = pt_fn(x0, y0), pt_fn(x0 + sw, y0 + sd)
                    rx0, rx1 = min(q0[0], q1[0]), max(q0[0], q1[0])
                    ry0, ry1 = min(q0[1], q1[1]), max(q0[1], q1[1])
                    lbl_group, col_hex = _color_meta(str(sp.get("kind") or ""))
                    c.setFillColor(colors.HexColor(col_hex))
                    c.setStrokeColor(colors.HexColor("#64748B"))
                    c.rect(rx0, ry0, rx1 - rx0, ry1 - ry0, fill=1, stroke=1)

                    rm_name = str(sp.get("name_vi") or sp.get("name") or sp.get("id") or "")
                    rm_m2 = float(sp.get("area_m2") or (sw * sd / 1e6))
                    room_labels.append((rx0, ry0, rx1, ry1, rm_name, rm_m2, col_hex))

                _draw_storey_shell(c, spec, sid, pt_fn, sc)
                for rx0, ry0, rx1, ry1, rm_name, rm_m2, col_hex in room_labels:
                    bw_pt, bh_pt = rx1 - rx0, ry1 - ry0
                    if bw_pt >= 24.0 and bh_pt >= 16.0:
                        rclip = (rx0 + 1.5, ry0 + 1.5, rx1 - 1.5, ry1 - 1.5)
                        cx_r, cy_r = 0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)
                        c.saveState()
                        c.setFillColor(colors.HexColor(col_hex))
                        c.setFillAlpha(0.88)
                        if bh_pt >= 26.0:
                            pill_w = min(bw_pt - 4.0, max(30.0, len(rm_name) * 3.5 + 8.0))
                            pill_h = 18.0
                            c.roundRect(cx_r - 0.5 * pill_w, cy_r - 8.5, pill_w, pill_h, 2.0, fill=1, stroke=0)
                            c.restoreState()
                            _sk.draw_centred_text(
                                c, cx_r, cy_r + 3.0, rm_name, f_bld, 5.5,
                                color_hex="#0F172A", region="work", clip_rect=rclip, max_w=bw_pt - 6.0, auto_shrink=True,
                            )
                            _sk.draw_centred_text(
                                c, cx_r, cy_r - 5.8, f"{rm_m2:.1f} m²", f_reg, 5.0,
                                color_hex="#334155", region="work", clip_rect=rclip, max_w=bw_pt - 6.0, auto_shrink=True,
                            )
                        else:
                            pill_w = min(bw_pt - 3.0, max(26.0, len(rm_name) * 3.1 + 18.0))
                            pill_h = 10.0
                            c.roundRect(cx_r - 0.5 * pill_w, cy_r - 5.0, pill_w, pill_h, 1.5, fill=1, stroke=0)
                            c.restoreState()
                            _sk.draw_centred_text(
                                c, cx_r, cy_r - 2.0, f"{rm_name} ({rm_m2:.1f}m²)", f_bld, 5.0,
                                color_hex="#0F172A", region="work", clip_rect=rclip, max_w=bw_pt - 4.0, auto_shrink=True,
                            )
                _sk.draw_view_header(c, vx + cw * 0.5, vy_cell + 2.0, f"{st_title} ({sid})", "Phối màu", f_bld, f_reg=f_reg)

            # Right panel: Dynamic functional color legend & room area summary table
            leg_x = _sk.WORK_X0 + plans_w + 10.0
            leg_w = _sk.WORK_X1 - leg_x
            leg_card = _sk.LegendCard(f_reg, f_bld)
            leg_items = [(hx, lbl) for lbl, hx in used_legend.items()]
            if not leg_items:
                leg_items = [("#FEF3C7", "Không gian chính")]
            y_after_leg = leg_card.draw(c, leg_x, _sk.WORK_Y1 - 4.0, leg_w, "1. CHÚ GIẢI MÀU CÔNG NĂNG", leg_items)

            _sk.draw_text(
                c, leg_x, y_after_leg - 12.0,
                "2. THỐNG KÊ DIỆN TÍCH CÔNG NĂNG",
                f_bld, 6.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
                clip_rect=(leg_x, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, y_after_leg), max_w=leg_w, auto_shrink=True,
            )
            area_tbl = _sk.VectorTable(
                [
                    _sk.TableColumn("Tầng", 30.0, "center"),
                    _sk.TableColumn("Tên phòng / Không gian", leg_w - 78.0, "left"),
                    _sk.TableColumn("DT (m²)", 48.0, "right"),
                ],
                font_reg=f_reg, font_bld=f_bld, font_size=5.4, row_pad_y=1.8, max_lines_per_cell=1, min_row_h=12.0,
            )
            if area_rows:
                area_rows.append({"cells": ["Σ", "TỔNG DIỆN TÍCH KHÔNG GIAN", f"{total_color_m2:.1f}"], "bg": "#EFF6FF", "bold": True})
                area_tbl.draw_rows_fit(c, leg_x, y_after_leg - 20.0, _sk.WORK_Y0 + 12.0, area_rows)
        elif kind == "SITE_PLAN":
            site = spec.get("site") or {}
            occ = _occupied_storeys(spec)
            W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
            pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0 + 8.0, 580.0, _sk.WORK_H - 16.0, pad=66.0)
            q0, q1 = pt_fn(0, 0), pt_fn(W, D)
            c.saveState()
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.4)
            c.setDash(6, 3)
            c.rect(q0[0] - 8.0, q0[1] - 10.0, (q1[0] - q0[0]) + 16.0, (q1[1] - q0[1]) + 20.0, fill=0, stroke=1)
            c.setDash()
            c.restoreState()
            _draw_storey_shell(c, spec, occ[0].get("id", "F1") if occ else "F1", pt_fn, sc, hatch_walls=True)
            _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg, f_bld)
            rx = _sk.WORK_X0 + 598.0
            rw = _sk.WORK_X1 - rx
            st_tbl = _sk.VectorTable(
                [_sk.TableColumn("Chỉ tiêu tổng mặt bằng", rw - 110.0, "left"), _sk.TableColumn("Giá trị", 110.0, "right")],
                font_reg=f_reg, font_bld=f_bld, font_size=6.1, row_pad_y=2.4, max_lines_per_cell=1,
            )
            prof_s = derive_project_dossier_profile(spec)
            plinth_m_str = f"±0.000 / -{prof_s['plinth_height_mm']/1000:.3f} m" if prof_s["plinth_height_mm"] > 0 else "±0.000 m"
            st_tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 300.0, [
                {"cells": ["Chiều rộng × Chiều sâu đất", f"{W/1000:.2f}m × {D/1000:.2f}m"]},
                {"cells": ["Diện tích lô đất quy hoạch", f"{(W*D)/1e6:,.2f} m²"]},
                {"cells": ["Khoảng lùi sân trước / sau", f"{float(site.get('front_setback_mm') or 0)/1000:.2f}m / {float(site.get('rear_setback_mm') or 0)/1000:.2f}m"]},
                {"cells": ["Tổng số tầng xây dựng", f"{len(occ)} tầng + {prof_s['roof_label']}"]},
                {"cells": ["Cốt nền Tầng 1 vs Sân", plinth_m_str]},
            ])
            _sk.draw_compass_rose_tcvn(c, rx + 30.0, _sk.WORK_Y0 + 44.0, 16.0, f_bld)
            _sk.draw_text(c, rx + 56.0, _sk.WORK_Y0 + 42.0, "HOA GIÓ ĐỊNH VỊ KHU ĐẤT", f_bld, 6.0, region="work")
        elif kind == "GATE_PLAN_ELEV":
            _render_gate_plan_and_elev_sheet(c, spec, f_reg, f_bld)
        elif kind == "FENCE_ELEV_SEC":
            _render_fence_elev_and_sec_sheet(c, spec, f_reg, f_bld)

    elif grp == "G2":
        if kind == "FURN_SCHED":
            agg: dict[str, dict[str, Any]] = {}
            for fx in spec.get("fixtures") or []:
                sku = str(fx.get("sku") or "ITEM")
                it = agg.setdefault(sku, {"sku": sku, "name": (cat_items.get(sku) or {}).get("name") or sku, "storeys": set(), "qty": 0})
                it["qty"] += 1
                it["storeys"].add(str(fx.get("storey_id") or ""))
            tbl = _sk.VectorTable(
                [
                    _sk.TableColumn("STT", 38.0, "center"),
                    _sk.TableColumn("Mã hiệu SKU", 170.0, "left"),
                    _sk.TableColumn("Tên thiết bị / Nội thất", 360.0, "left"),
                    _sk.TableColumn("Quy cách bbox (mm)", 150.0, "center"),
                    _sk.TableColumn("SL", 48.0, "right"),
                    _sk.TableColumn("Vị trí tầng", _sk.WORK_W - 766.0, "left"),
                ],
                font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.2, max_lines_per_cell=1,
            )
            rows = []
            for idx_f, (sku, info) in enumerate(sorted(agg.items()), start=1):
                bb = (cat_items.get(sku) or {}).get("bbox_mm") or [600, 600, 750]
                rows.append({"cells": [str(idx_f), sku, str(info["name"]), f"{bb[0]}×{bb[1]}×{bb[2]}", str(info["qty"]), ", ".join(sorted(info["storeys"]))]})
            # Append Interior Studio millwork & architectural finish elements so schedule matches 3D design & BOQ 1:1
            ie_agg: dict[str, dict[str, Any]] = {}
            for ie in spec.get("interior_elements") or []:
                if not isinstance(ie, dict):
                    continue
                wk = str(ie.get("work_code") or ie.get("kind") or "INT")
                ent = ie_agg.setdefault(wk, {"name": str(ie.get("name") or wk), "qty": 0.0, "unit": str(ie.get("unit") or ""), "storeys": set()})
                ent["qty"] += float(ie.get("qty") or 0.0)
                if ie.get("storey_id"):
                    ent["storeys"].add(str(ie["storey_id"]))
            for idx_ie, (wk, info) in enumerate(sorted(ie_agg.items()), start=len(rows) + 1):
                rows.append({
                    "cells": [
                        str(idx_ie),
                        wk,
                        info["name"],
                        f"{info['qty']:.1f} {info['unit']}",
                        "1",
                        ", ".join(sorted(info["storeys"])),
                    ],
                    "bg": "#F8FAFC",
                })
            tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 12.0, _sk.WORK_Y0 + 14.0, rows[:38])
        elif kind == "INTERIOR_PERSP":
            _render_interior_persp_sheet(c, spec, f_reg, f_bld, rev_dir)
        elif kind == "ROOF":
            prof_r = derive_project_dossier_profile(spec)
            site = spec.get("site") or {}
            W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
            pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0 + 8.0, 620.0, _sk.WORK_H - 16.0, pad=64.0)
            _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg, f_bld)
            q0, q1 = pt_fn(0, 0), pt_fn(W, D)
            rf = (spec.get("vn_smart_roof") or {}).get("metrics") or {}
            slope_r = float(rf.get("slope_pct") or (25.0 if prof_r["is_steel_roof"] else 2.0))
            c.saveState()
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.2)
            c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=1)
            if prof_r["is_steel_roof"]:
                # Draw ridge & hip geometry lines for pitched / steel roof
                mid_x = 0.5 * (q0[0] + q1[0])
                hip_d = min((q1[1] - q0[1]) * 0.22, (q1[0] - q0[0]) * 0.45)
                c.setStrokeColor(colors.HexColor("#475569"))
                c.setLineWidth(0.95)
                c.line(mid_x, q0[1] + hip_d, mid_x, q1[1] - hip_d)
                c.line(q0[0], q0[1], mid_x, q0[1] + hip_d)
                c.line(q1[0], q0[1], mid_x, q0[1] + hip_d)
                c.line(q0[0], q1[1], mid_x, q1[1] - hip_d)
                c.line(q1[0], q1[1], mid_x, q1[1] - hip_d)
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(1.3)
            c.line(q0[0] + 10.0, q0[1] + 10.0, q1[0] - 10.0, q0[1] + 10.0)
            c.line(q0[0] + 10.0, q1[1] - 10.0, q1[0] - 10.0, q1[1] - 10.0)
            for dx_r, dy_r in ((q0[0] + 14.0, q0[1] + 10.0), (q1[0] - 14.0, q1[1] - 10.0)):
                c.circle(dx_r, dy_r, 4.0, fill=1, stroke=1)
            c.restoreState()
            roof_center_lbl = f"{prof_r['roof_label'].upper()} (DỐC i = {slope_r:.1f}% VỀ MÁNG XỐI / PHỄU THU)"
            _sk.draw_centred_text(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), roof_center_lbl, f_bld, 6.1, color_hex="#1E3A8A", region="work", max_w=max(80.0, (q1[0] - q0[0]) - 16.0), auto_shrink=True)
            if prof_r["has_roof_tank"]:
                c.setFillColor(colors.HexColor("#DBEAFE"))
                c.rect(q0[0] + 18.0, q1[1] - 68.0, 52.0, 32.0, fill=1, stroke=1)
                _sk.draw_centred_text(c, q0[0] + 44.0, q1[1] - 54.0, f"BỒN {prof_r['roof_tank_capacity_l']}L", f_bld, 4.9, region="work")
            if prof_r["has_solar_heater"] and (q1[0] - q0[0] >= 130.0):
                c.setFillColor(colors.HexColor("#FEF3C7"))
                c.rect(q1[0] - 74.0, q1[1] - 68.0, 56.0, 32.0, fill=1, stroke=1)
                _sk.draw_centred_text(c, q1[0] - 46.0, q1[1] - 54.0, "MÁY NLMT", f_bld, 5.2, region="work")

            rx = _sk.WORK_X0 + 636.0
            rw = _sk.WORK_X1 - rx
            tbl = _sk.VectorTable(
                [_sk.TableColumn("Hạng mục Mái", 110.0, "left"), _sk.TableColumn("Thông số kỹ thuật", rw - 110.0, "left")],
                font_reg=f_reg, font_bld=f_bld, font_size=5.7, row_pad_y=2.1, max_lines_per_cell=2,
            )
            roof_struct_txt = (
                f"{prof_r['roof_label']} trên hệ kèo – xà gồ thép hộp"
                if prof_r["is_steel_roof"]
                else f"Sàn mái BTCT {prof_r['concrete_display']} dày {prof_r['typical_slab_thk_mm']}mm chống thấm"
            )
            tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, _sk.WORK_Y0 + 140.0, [
                {"cells": ["Kết cấu mái", roof_struct_txt]},
                {"cells": ["Độ dốc thoát nước", f"i = {slope_r:.1f}% hướng về máng xối / sê-nô & phễu thu"]},
                {"cells": ["Phễu thu nước mưa", "Cầu chắn rác Inox 304 D90 + Ống đứng uPVC D90"]},
                {"cells": ["Chống thấm & Diềm", "Máng xối Inox / 02 lớp SikaTop Seal-107 tại sê-nô & cổ ống"]},
            ])
            _sk.draw_compass_rose_tcvn(c, rx + 26.0, _sk.WORK_Y0 + 40.0, 14.0, f_bld)
            _sk.draw_text(c, rx + 50.0, _sk.WORK_Y0 + 38.0, "HOA GIÓ ĐỊNH VỊ MÁI", f_bld, 5.8, region="work")
        else:
            _render_storey_thematic_sheet(c, spec, item, plan, cat_items, f_reg, f_bld, rev_dir)

    elif grp == "G3":
        if kind == "ELEV":
            sc_el = elevation_scene(spec, item["side"])
            mk_map = opening_mark_map(spec, cat_items)
            den = _draw_scene_in_box(c, sc_el, _sk.WORK_X0, _sk.WORK_Y0 + 28.0, _sk.WORK_W - 192.0, _sk.WORK_H - 38.0, f_reg, f_bld, mark_map=mk_map)
            _sk.draw_view_header(c, _sk.WORK_X0 + (_sk.WORK_W - 192.0) * 0.5, _sk.WORK_Y0 + 20.0, str(item["title"]), f"1 : {den}", f_bld, f_reg=f_reg)
            rx = _sk.WORK_X1 - 180.0
            r_clip = (rx, _sk.WORK_Y0 + 26.0, rx + 176.0, _sk.WORK_Y1 - 10.0)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(rx, _sk.WORK_Y0 + 26.0, 176.0, _sk.WORK_H - 36.0, fill=1, stroke=1)
            _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 24.0, "HOÀN THIỆN & CAO ĐỘ", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=r_clip)
            mats = [
                "1. Sơn ngoại thất 2 lớp kháng kiềm UV.",
                "2. Phào chỉ / gờ chắn nước có rãnh móc.",
                "3. Lan can kính cường lực 10.38mm.",
                "4. Hệ cửa nhôm hệ 55 đồng bộ mã Đn/Sn.",
            ]
            for mi, mt in enumerate(mats):
                _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 46.0 - mi * 22.0, mt, f_reg, 5.7, region="work", clip_rect=r_clip, max_w=160.0, auto_shrink=True)
            # Storey Elevation Summary Flags inside right panel
            _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 146.0, "BẢNG CAO ĐỘ CÁC TẦNG:", f_bld, 6.0, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
            occ = _occupied_storeys(spec)
            for si_e, st_e in enumerate(occ):
                ey_f = _sk.WORK_Y1 - 174.0 - si_e * 28.0
                if ey_f < _sk.WORK_Y0 + 42.0:
                    break
                _sk.draw_level_flag_tcvn(c, rx + 18.0, ey_f, f"{_fmt_elev_m(float(st_e.get('elevation_mm') or 0.0))} ({st_e.get('name_vi') or st_e.get('id')})", f_bld, side="right", font_size=5.0, clip_rect=r_clip)
        elif kind == "WALL_SEC":
            _render_dynamic_wall_section_sheet(c, spec, item, cat_items, f_reg, f_bld)
        elif kind == "SECTION":
            sec_p = section_planes(spec) or [("1-1", 2500.0, "qua cầu thang"), ("2-2", 7500.0, "qua phòng chính")]
            idx_s = min(int(item.get("idx") or 0), len(sec_p) - 1)
            slbl = str(item.get("section_label") or sec_p[idx_s][0])
            yc = float(item.get("y_cut_mm") or sec_p[idx_s][1])
            sc_sec = section_scene(spec, yc, slbl)
            den = _draw_scene_in_box(c, sc_sec, _sk.WORK_X0, _sk.WORK_Y0 + 28.0, _sk.WORK_W - 192.0, _sk.WORK_H - 38.0, f_reg, f_bld)
            _sk.draw_view_header(c, _sk.WORK_X0 + (_sk.WORK_W - 192.0) * 0.5, _sk.WORK_Y0 + 20.0, f"MẶT CẮT {slbl}", f"1 : {den}", f_bld, f_reg=f_reg)
            rx = _sk.WORK_X1 - 180.0
            r_clip = (rx, _sk.WORK_Y0 + 26.0, rx + 176.0, _sk.WORK_Y1 - 10.0)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(rx, _sk.WORK_Y0 + 26.0, 176.0, _sk.WORK_H - 36.0, fill=1, stroke=1)
            _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 24.0, "CẤU TẠO SÀN CÁC TẦNG", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
            prof_sec = derive_project_dossier_profile(spec)
            layers = [
                "ST1 (Sàn phòng chính):",
                " - Gạch hoàn thiện / Vữa M75 30mm",
                (
                    f" - Bản sàn BTCT {prof_sec['concrete_code']} dày {prof_sec['typical_slab_thk_mm']}mm"
                    if prof_sec["has_any_suspended_rc_slab"]
                    else f" - Trần & Hệ mái {prof_sec['roof_label']}"
                ),
            ]
            if prof_sec["has_wc"]:
                layers.extend([
                    "ST4 (Khu ướt WC hạ cốt -20..-50mm):",
                    " - Gạch nhám chống trơn + SikaTop 2 lớp",
                ])
            layers.extend([
                "NỀN TẦNG 1 (±0.000):",
                f" - Gạch + Lót BT B10 dày {prof_sec['ground_slab_thk_mm']}mm",
                " - Cát vàng / Đá dăm đầm chặt K95",
            ])
            for li, lt in enumerate(layers):
                _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 48.0 - li * 20.0, lt, f_bld if lt.endswith(":") else f_reg, 5.8, region="work", clip_rect=r_clip, max_w=160.0, auto_shrink=True)

    elif grp == "G4":
        _ad.render_group4_single_item(c, spec, item, f_reg, f_bld, rev_dir, cat_items)

    elif grp == "G5":
        if kind == "OPENING_SCHED":
            _od.render_opening_schedule_sheet(c, spec, item, f_reg, f_bld)
        elif kind == "OPENING_DETAIL":
            _od.render_opening_detail_sheet(c, spec, item, f_reg, f_bld)

    c.showPage()
    return code


def generate_arch_dossier_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None = None,
    est_data: dict[str, Any] | None = None,
    check_data: dict[str, Any] | None = None,
    out_dir: str = ".",
    *,
    mode: str = "full",
    company_dir: str | None = None,
    rev_dir: str | None = None,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate full `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` (pure Architecture, A3 Landscape, Canonical `KT-01..KT-NN`)."""
    del qto_data, est_data, check_data
    os.makedirs(out_dir, exist_ok=True)
    if not f_reg or not f_bld:
        f_reg, f_bld = _register_pdf_fonts()

    eff_rev_dir = rev_dir or (
        os.path.dirname(os.path.abspath(out_dir))
        if os.path.basename(os.path.abspath(out_dir)).lower() == "drawings"
        else os.path.abspath(out_dir)
    )
    work_spec = hydrate_arch_finishes(spec)
    _rb.ensure_project_3d_renders(work_spec, eff_rev_dir)
    cat_items = (load_catalog() or {}).get("items") or {}
    plan = plan_arch_sheets(work_spec, mode=mode)

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    codes: list[str] = []
    for item in plan:
        codes.append(
            render_single_arch_sheet_item(
                c,
                work_spec,
                item,
                plan,
                cat_items,
                f_reg,
                f_bld,
                company_dir=company_dir,
                rev_dir=eff_rev_dir,
            )
        )
    c.save()

    scale_log = [{"sheet": sc, "label": "1:75 / Kiến trúc", "drawn_denoms": []} for sc in codes]
    # Keep legacy cross-reference aliases ONLY in Python `sheet_scale_log` for backward compatibility
    seen = {it["sheet"] for it in scale_log}
    for req in ("KT-02B", "KT-05", "KT-06"):
        if req not in seen:
            scale_log.append({"sheet": req, "label": "1:75 / Kiến trúc", "drawn_denoms": []})

    return {
        "pdf_path": pdf_path,
        "sheet_count": len(codes),
        "sheet_codes": codes,
        "sheet_scale_log": scale_log,
        "sheet_plan": plan,
        "ledger": ledger,
        "ledger_audit": ledger.audit_all(),
        "hydrated_spec": work_spec,
    }


__all__ = [
    "generate_arch_dossier_pdf",
    "hydrate_arch_finishes",
    "plan_arch_sheets",
    "render_single_arch_sheet_item",
]
