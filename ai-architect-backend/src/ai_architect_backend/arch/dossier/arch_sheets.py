"""Core Architectural A3 Landscape Dossier (`KT-01..KT-N`, Groups 0-3 + Entity-Driven Planner).

Covers:
- Group 0: Cover + Architectural TOC (`KT-01`), Symbols/Hatch/Abbreviation Legend (`KT-02`)
- Group 1: 45-deg Exterior Axonometric Perspectives (`KT-03`, `KT-04`), Exploded Storeys (`KT-05-ISO`),
           Colored Overview (`KT-06-COLOR`), Site Masterplan 1:100 (`KT-07`), Gate/Fence/Yard (`KT-08..09`)
- Group 2: Per-Storey Thematic Plans (Arch, 3D Cutaway, Furniture, Masonry Wall+Takeoff,
           Floor Tiling, Opening Setting-Out, Reflected Ceiling-Lighting) + Furniture Schedule + Detailed Roof (`KT-02B`)
- Group 3: 4 Separate A3 Elevations + 2 Facade Wall-Section/Louver Sheets + 2-3 Cross-Sections (`MC 1-1..`)
"""
from __future__ import annotations

import copy
import datetime
import math
import os
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..cad_symbols_2d import door_hinge_frame, draw_door_swing_pdf, draw_fixture_symbol_pdf
from ..drawings_2d import _register_pdf_fonts, opening_schedule_rows
from ..elevations_2d import elevation_scene, section_planes, section_scene
from ..lib_store import load_catalog
from ..mep_drawings.canvas_kit import group_typical_storeys
from ..mep_drawings.iso3d_vector import _draw_iso_box, _iso_project
from . import arch_details as _ad
from . import render_bridge as _rb
from . import sheet_kit as _sk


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
        if not str(s.get("id", "")).upper().startswith("R")
    ]
    if mode == "compact":
        groups = [g for g in group_typical_storeys(spec) if not g.get("is_roof")]
        rep_ids = {g["rep_id"] for g in groups}
        filtered = [s for s in raw if s.get("id") in rep_ids]
        return filtered or raw
    return raw


def plan_arch_sheets(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    """Dynamically plan architectural drawing sheets from actual `design_spec.json` entities."""
    occ = _occupied_storeys(spec, mode=mode)
    plan: list[dict[str, Any]] = [
        {"code": "KT-01", "title": "BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC", "group": "G0", "scale": "Không TL"},
        {"code": "KT-02", "title": "KÝ HIỆU CHUNG, TỪ VIẾT TẮT & HATCH VẬT LIỆU", "group": "G0", "scale": "Không TL"},
        {"code": "KT-03", "title": "PHỐI CẢNH TỔNG THỂ 45° GÓC TRÁI", "group": "G1", "scale": "Phối cảnh"},
        {"code": "KT-04", "title": "PHỐI CẢNH TỔNG THỂ 45° GÓC PHẢI", "group": "G1", "scale": "Phối cảnh"},
        {"code": "KT-05-ISO", "title": "PHỐI CẢNH TÁCH TẦNG THEO TRỤC Z", "group": "G1", "scale": "Trục đo"},
        {"code": "KT-06-COLOR", "title": "MẶT BẰNG PHỐI MÀU NỘI THẤT CÁC TẦNG", "group": "G1", "scale": "Theo BV"},
        {"code": "KT-07", "title": "MẶT BẰNG TỔNG THỂ KHU ĐẤT & CHỈ TIÊU KT", "group": "G1", "scale": "1 : 100"},
    ]
    if spec.get("vn_gate_fence") or spec.get("landscape_elements"):
        plan.append({"code": "KT-08", "title": "CHI TIẾT CỔNG - HÀNG RÀO & CẢNH QUAN SÂN", "group": "G1", "scale": "1 : 50"})

    seq = 11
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
        st_lbl = str(st.get("name_vi") or sid).upper()
        for kind, title_vi, sc in thematic:
            if mode == "permit" and kind not in ("ARCH", "WALL"):
                continue
            plan.append({
                "code": f"KT-{seq:02d}",
                "title": f"{title_vi} — {st_lbl}",
                "group": "G2",
                "storey_id": sid,
                "kind": kind,
                "scale": sc,
            })
            seq += 1

    plan.append({"code": f"KT-{seq:02d}", "title": "BẢNG THỐNG KÊ NỘI THẤT & THIẾT BỊ TOÀN NHÀ", "group": "G2", "kind": "FURN_SCHED", "scale": "Bảng TK"})
    seq += 1
    plan.append({"code": "KT-02B", "title": "MẶT BẰNG MÁI & HỆ THOÁT NƯỚC MÁI CHI TIẾT", "group": "G2", "kind": "ROOF", "scale": "1 : 75"})

    elev_sides = [
        ("front", "MẶT ĐỨNG CHÍNH (TRỤC A-B)"),
        ("right", "MẶT ĐỨNG BÊN PHẢI (TRỤC 1-5)"),
        ("rear", "MẶT ĐỨNG SAU (TRỤC B-A)"),
        ("left", "MẶT ĐỨNG BÊN TRÁI (TRỤC 5-1)"),
    ]
    for side, nm in elev_sides:
        plan.append({"code": f"KT-{seq:02d}", "title": nm, "group": "G3", "kind": "ELEV", "side": side, "scale": "1 : 75"})
        seq += 1

    plan.append({"code": f"KT-{seq:02d}", "title": "KHAI TRIỂN MẶT CẮT TƯỜNG MẶT TIỀN & Ô VĂNG (1)", "group": "G3", "kind": "WALL_SEC", "idx": 0, "scale": "1 : 25"})
    seq += 1
    plan.append({"code": f"KT-{seq:02d}", "title": "KHAI TRIỂN MẶT CẮT TƯỜNG MẶT TIỀN & LAM CHẮN NẮNG (2)", "group": "G3", "kind": "WALL_SEC", "idx": 1, "scale": "1 : 25"})
    seq += 1

    sec_planes = section_planes(spec) or [("B-B", 2500.0, "qua cầu thang"), ("C-C", 7500.0, "qua phòng chính")]
    for si, sp_item in enumerate(sec_planes[:3]):
        lbl_sec = f"MẶT CẮT {sp_item[0]}" if isinstance(sp_item, (list, tuple)) and len(sp_item) > 0 else f"MẶT CẮT {si+1}-{si+1}"
        plan.append({"code": f"KT-{seq:02d}", "title": f"{lbl_sec} QUA NHÀ & CẤU TẠO SÀN", "group": "G3", "kind": "SECTION", "idx": si, "scale": "1 : 75"})
        seq += 1

    cat_items = (load_catalog() or {}).get("items") or {}
    g45 = _ad.plan_group4_and_5_sheets(spec, cat_items, seq, mode=mode)
    plan.extend(g45)

    # Paginate KT-01 TOC cleanly onto KT-01B when total sheet count exceeds 1-column A3 capacity (~52 rows)
    if len(plan) > 52:
        plan.insert(1, {"code": "KT-01B", "title": "BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC (TIẾP)", "group": "G0", "scale": "Không TL"})

    return plan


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
            f"• Đơn vị kích thước: milimét (mm){' · ' + legacy_code if legacy_code else ''}",
            "• Cao độ tính theo mét (m), ±0.000 cốt nền T1",
            "• Đồng bộ OpenBIM IFC4 ↔ BOQ ↔ 3D",
        ],
        rev_rows=[("01", "Auto-BIM", f"Hồ sơ kiến trúc ({legacy_code or code})")],
        approval_status="PRELIM",
        legacy_code=legacy_code,
    )
    _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld, company_dir=company_dir)


def _plan_xform(W: float, D: float, vx: float, vy: float, vw: float, vh: float, pad: float = 58.0):
    sc = min((vw - 2.0 * pad) / max(1000.0, W), (vh - 2.0 * pad) / max(1000.0, D))
    ox = vx + (vw - W * sc) * 0.5
    oy = vy + (vh - D * sc) * 0.5

    def _pt(x_mm: float, y_mm: float) -> tuple[float, float]:
        return ox + x_mm * sc, oy + y_mm * sc

    return _pt, ox, oy, sc


def _draw_grid_and_3tier(c, spec: dict[str, Any], pt_fn, ox: float, oy: float, sc: float, f_reg: str, placer: _sk.SmartTagPlacer | None = None) -> tuple[float, float]:
    grids = spec.get("grids") or {}
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    x_axes = grids.get("x_axes") or [{"label": "A", "pos_mm": 0.0}, {"label": "B", "pos_mm": W}]
    y_axes = grids.get("y_axes") or [{"label": "1", "pos_mm": 0.0}, {"label": "2", "pos_mm": D}]
    x0, y0 = pt_fn(0.0, 0.0)
    x1, y1 = pt_fn(W, D)
    c.saveState()
    c.setStrokeColor(colors.HexColor(_sk.Palette.GRID))
    c.setLineWidth(_sk.PenWeights.GRID_AXIS)
    c.setDash([6, 2, 1, 2], 0)
    for ax in x_axes:
        px, _ = pt_fn(float(ax.get("pos_mm") or 0.0), 0.0)
        c.line(px, y0 - 8.0, px, y1 + 8.0)
    for ay in y_axes:
        _, py = pt_fn(0.0, float(ay.get("pos_mm") or 0.0))
        c.line(x0 - 8.0, py, x1 + 8.0, py)
    c.setDash()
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
    highlight_walls: bool = False,
    highlight_openings: bool = False,
    placer: _sk.SmartTagPlacer | None = None,
) -> None:
    walls = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
    cols = [col for col in (spec.get("columns") or []) if col.get("storey_id") == sid]
    ops = [op for op in (spec.get("openings") or []) if op.get("storey_id") == sid]

    c.saveState()
    for w in walls:
        sx, sy = w["start_mm"][:2]
        ex, ey = w["end_mm"][:2]
        thk = max(2.0, float(w.get("thickness_mm") or 200.0) * sc)
        p1, p2 = pt_fn(sx, sy), pt_fn(ex, ey)
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        if L < 1.0:
            continue
        nx, ny = (-dy / L) * thk * 0.5, (dx / L) * thk * 0.5
        poly = [(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny), (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)]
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

    for col in cols:
        cx_m, cy_m = (col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0])[:2]
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])[:2]]
        q0, q1 = pt_fn(cx_m - cw * 0.5, cy_m - cd * 0.5), pt_fn(cx_m + cw * 0.5, cy_m + cd * 0.5)
        c.setFillColor(colors.HexColor("#DC2626" if not faded else "#CBD5E1"))
        c.rect(q0[0], q0[1], max(3.5, q1[0] - q0[0]), max(3.5, q1[1] - q0[1]), fill=1, stroke=0)

    # Openings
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
        if op.get("kind") == "door":
            if highlight_openings:
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(1.8)
                c.line(ox1, oy1, ox2, oy2)
            elif not faded:
                hp, fp, ux_d, uy_d, s_dir = door_hinge_frame(op, (ox1, oy1), (ox2, oy2), ux, uy)
                draw_door_swing_pdf(c, hp[0], hp[1], fp[0], fp[1], ux_d, uy_d, w_pt, w_pt * 0.92, s_dir, code_tag="", f_bld="Helvetica-Bold")
            else:
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.setLineWidth(0.9)
                c.line(ox1, oy1, ox2, oy2)
        else:
            c.setStrokeColor(colors.HexColor("#DC2626" if highlight_openings else "#0284C7"))
            c.setLineWidth(1.6 if highlight_openings else 0.9)
            c.line(ox1, oy1, ox2, oy2)
            nx, ny = -uy * 1.4, ux * 1.4
            c.setLineWidth(0.45)
            c.line(ox1 + nx, oy1 + ny, ox2 + nx, oy2 + ny)
            c.line(ox1 - nx, oy1 - ny, ox2 - nx, oy2 - ny)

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
        # Walk-line arrow (lower -> landing -> upper)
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


def _render_kt01_kt02(c, spec: dict[str, Any], plan: list[dict[str, Any]], cat: dict[str, Any], f_reg: str, f_bld: str, company_dir: str | None) -> list[str]:
    total = len(plan)
    idx_map = {item["code"]: i + 1 for i, item in enumerate(plan)}
    codes: list[str] = []

    # KT-01: Cover + TOC
    _draw_arch_tb(
        c, spec, "KT-01",
        "BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC\n& BẢNG THÔNG SỐ QUY HOẠCH CHUNG",
        "Không TL", f_reg, f_bld, sheet_index=idx_map.get("KT-01", 1), total_sheets=total, company_dir=company_dir,
    )
    lx, ly_top = _sk.WORK_X0, _sk.WORK_Y1 - 12.0
    lw = 580.0
    _sk.draw_text(c, lx, ly_top, "DANH MỤC BẢN VẼ HỒ SƠ KIẾN TRÚC THI CÔNG", f_bld, 8.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    toc_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("STT", 36.0, "center"),
            _sk.TableColumn("Ký hiệu", 74.0, "center"),
            _sk.TableColumn("Tên bản vẽ kiến trúc", 390.0, "left"),
            _sk.TableColumn("Tỉ lệ", lw - 500.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.7, row_pad_y=1.6, max_lines_per_cell=1,
    )
    toc_rows = [{"cells": [str(i + 1), p["code"], p["title"], p.get("scale", "1:75")]} for i, p in enumerate(plan)]
    _, next_toc_idx = toc_tbl.draw_rows_fit(c, lx, ly_top - 10.0, _sk.WORK_Y0 + 8.0, toc_rows, start_idx=0)

    rx = lx + lw + 14.0
    rw = _sk.WORK_X1 - rx
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, _sk.WORK_Y0 + 8.0, rw, ly_top - _sk.WORK_Y0 - 16.0, fill=1, stroke=1)
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    occ = _occupied_storeys(spec)
    info = [
        ("CHỈ TIÊU KIẾN TRÚC CƠ BẢN", ""),
        ("Kích thước khu đất:", f"{W/1000:.2f}m × {D/1000:.2f}m ({(W*D)/1e6:.1f} m²)"),
        ("Số tầng công trình:", f"{len(occ)} tầng + tầng mái"),
        ("Tổng số phòng / không gian:", f"{len(spec.get('spaces') or [])} không gian"),
        ("Tổng số cửa đi & cửa sổ:", f"{len(spec.get('openings') or [])} bộ cửa"),
        ("Số thiết bị nội thất/VS:", f"{len(spec.get('fixtures') or [])} bộ"),
        ("Cốt ±0.000 chuẩn:", "Mặt hoàn thiện nền tầng 1"),
        ("Quy chuẩn áp dụng:", "TCVN 5671:2012 · QCVN 01:2021/BXD"),
    ]
    for i, (k, v) in enumerate(info):
        yy = ly_top - 28.0 - i * 24.0
        _sk.draw_text(c, rx + 10.0, yy, k, f_bld if not v else f_reg, 6.8, color_hex=_sk.Palette.ACCENT_RED if not v else _sk.Palette.INK, region="work", clip_rect=(rx, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, ly_top))
        if v:
            _sk.draw_text(c, rx + 145.0, yy, v, f_bld, 6.6, color_hex="#1E3A8A", region="work", clip_rect=(rx, _sk.WORK_Y0 + 8.0, _sk.WORK_X1, ly_top), max_w=rw - 155.0, auto_shrink=True)
    c.showPage()
    codes.append("KT-01")

    # KT-01B: Continuation TOC when > 52 sheets
    if "KT-01B" in idx_map or next_toc_idx < len(toc_rows):
        _draw_arch_tb(
            c, spec, "KT-01B",
            "BÌA - DANH MỤC BẢN VẼ KIẾN TRÚC (TIẾP THEO)",
            "Không TL", f_reg, f_bld, sheet_index=idx_map.get("KT-01B", 2), total_sheets=total, company_dir=company_dir,
        )
        _sk.draw_text(c, lx, ly_top, "DANH MỤC BẢN VẼ HỒ SƠ KIẾN TRÚC THI CÔNG (TIẾP THEO)", f_bld, 8.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        cont_tbl = _sk.VectorTable(
            [
                _sk.TableColumn("STT", 42.0, "center"),
                _sk.TableColumn("Ký hiệu", 84.0, "center"),
                _sk.TableColumn("Tên bản vẽ kiến trúc", _sk.WORK_W - 216.0, "left"),
                _sk.TableColumn("Tỉ lệ", 90.0, "center"),
            ],
            font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=1.7, max_lines_per_cell=1,
        )
        cont_tbl.draw_rows_fit(c, lx, ly_top - 10.0, _sk.WORK_Y0 + 8.0, toc_rows, start_idx=next_toc_idx)
        c.showPage()
        codes.append("KT-01B")

    # KT-02: General Symbols & Material Hatch Legend
    _draw_arch_tb(
        c, spec, "KT-02",
        "KÝ HIỆU CHUNG - TỪ VIẾT TẮT\nQUY ƯỚC MẶT CẮT & HATCH VẬT LIỆU",
        "Không TL", f_reg, f_bld, sheet_index=idx_map.get("KT-02", 2), total_sheets=total, company_dir=company_dir,
    )
    cards = [
        ("KÝ HIỆU VẬT LIỆU MẶT CẮT (HATCH)", [
            "• Cột & Vách BTCT: Tô đỏ đậm hoặc hatch chéo 45° dày",
            "• Tường gạch đặc/ống xây vữa M75: Nét gạch đôi + tô xám",
            "• Gạch ốp lát hoàn thiện: ST1 (800×800), ST4 (WC nhám 300×600)",
            "• Lớp chống thấm 2 thành phần: Đường nét đứt kép màu xanh lam",
        ]),
        ("KÝ HIỆU CỬA & THAM CHIẾU CHI TIẾT", [
            "• Đ1, Đ2...: Mã cửa đi (chi tiết mở tại nhóm bản vẽ Nhóm 5)",
            "• S1, S2...: Mã cửa sổ, vách kính cố định",
            "• Vòng tròn nét đứt đỏ (WC1 / KT-..): Khung trích chi tiết tỉ lệ lớn",
            "• Mũi tên mặt đứng & vết cắt A-A, B-B: Tham chiếu Nhóm 3",
        ]),
        ("QUY ĐỊNH CAO ĐỘ & KÍCH THƯỚC", [
            "• Đơn vị kích thước mặt bằng & chi tiết: Milimét (mm).",
            "• Đơn vị cao độ (m), lấy ±0.000 làm mặt sàn hoàn thiện T1.",
            "• Hạ cốt sàn WC: -50mm; Hạ cốt ban công/sân phơi: -30mm.",
            "• Trước khi thi công, đối chiếu kích thước giữa KT ↔ KC ↔ MEP.",
        ]),
        ("TỪ VIẾT TẮT KỸ THUẬT", [
            "• BTCT: Bê tông cốt thép  |  TKTC: Thiết kế thi công",
            "• PK: Phòng khách  |  PN: Phòng ngủ  |  WC: Khu vệ sinh",
            "• CT: Cốt hoàn thiện  |  CC: Cao độ cửa  |  LL: Lanh tô",
            "• ST: Mã gạch lát sàn  |  SW: Mã gạch ốp tường",
        ]),
    ]
    cw, ch = (_sk.WORK_W - 14.0) * 0.5, (_sk.WORK_H - 18.0) * 0.5
    for idx, (hdr, lines) in enumerate(cards):
        ci, ri = idx % 2, idx // 2
        bx = _sk.WORK_X0 + ci * (cw + 14.0)
        by = _sk.WORK_Y1 - (ri + 1) * ch - ri * 12.0
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, ch, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(bx, by + ch - 22.0, cw, 22.0, fill=1, stroke=0)
        _sk.draw_text(c, bx + 10.0, by + ch - 14.5, hdr, f_bld, 7.6, color_hex="#FFFFFF", region="work")
        for li, ln in enumerate(lines):
            _sk.draw_text(c, bx + 12.0, by + ch - 52.0 - li * 34.0, ln, f_reg, 6.8, region="work", clip_rect=(bx, by, bx + cw, by + ch), max_w=cw - 24.0, auto_shrink=True)
    c.showPage()
    codes.append("KT-02")
    return codes


def _draw_iso_building(c, spec: dict[str, Any], bx: float, by: float, bw: float, bh: float, *, explode_gap_z: float = 0.0, filter_sid: str | None = None, mirror_x: bool = False) -> None:
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
    if filter_sid:
        storeys = [s for s in storeys if s.get("id") == filter_sid]
    z_off_map: dict[str, float] = {}
    for idx, s in enumerate(storeys):
        z_off_map[s.get("id", "")] = float(s.get("elevation_mm") or 0.0) + idx * explode_gap_z
    max_z = max([z_off_map[k] + float(s.get("height_mm") or 3400.0) for k, s in zip(z_off_map.keys(), storeys)] + [4000.0])
    min_z = min(z_off_map.values() or [0.0])

    def _proj_raw(x: float, y: float, z: float) -> tuple[float, float, float]:
        xr = (W - x) if mirror_x else x
        return _iso_project(xr, y, z)

    pts = [(x, y, z) for x in (0.0, W) for y in (0.0, D) for z in (min_z, max_z)]
    uvs = [_proj_raw(x, y, z) for x, y, z in pts]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 40.0) / max(1000.0, u1 - u0), (bh - 50.0) / max(1000.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _proj_raw(x, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    c.saveState()
    cp = c.beginPath()
    cp.rect(bx + 2.0, by + 2.0, bw - 4.0, bh - 4.0)
    c.clipPath(cp, stroke=0, fill=0)

    # Dashed Z-alignment lines when exploded
    if explode_gap_z > 100.0:
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setDash(3, 2)
        for xc, yc in ((0, 0), (W, 0), (W, D), (0, D)):
            p0, p1 = _proj(xc, yc, min_z), _proj(xc, yc, max_z)
            c.line(p0[0], p0[1], p1[0], p1[1])
        c.setDash()

    # Painter's algorithm sort: draw farthest walls/elements first (smaller depth u_depth for _iso_project)
    sids = {s.get("id") for s in storeys}
    for sl in sorted(
        [s for s in (spec.get("slabs") or []) if s.get("storey_id", "") in sids],
        key=lambda x: z_off_map.get(x.get("storey_id", ""), 0.0),
    ):
        sid = sl.get("storey_id", "")
        x0, y0, sw, sd = [float(v) for v in (sl.get("rect_mm") or [0, 0, W, D])]
        zf = z_off_map.get(sid, 0.0)
        _draw_iso_box(c, (x0, y0, zf - 120.0), (sw, sd, 120.0), _proj, "#64748B", "#F1F5F9", 0.5)

    def _wall_depth(w_it: dict[str, Any]) -> tuple[float, float]:
        xm = 0.5 * (w_it["start_mm"][0] + w_it["end_mm"][0])
        ym = 0.5 * (w_it["start_mm"][1] + w_it["end_mm"][1])
        if mirror_x:
            xm = W - xm
        _, _, d_val = _iso_project(xm, ym, z_off_map.get(w_it.get("storey_id", ""), 0.0))
        return (z_off_map.get(w_it.get("storey_id", ""), 0.0), d_val)

    for w in sorted([x for x in (spec.get("walls") or []) if x.get("storey_id", "") in sids], key=_wall_depth):
        sid = w.get("storey_id", "")
        sx, sy = w["start_mm"][:2]
        ex, ey = w["end_mm"][:2]
        thk = float(w.get("thickness_mm") or 200.0)
        wh = 1600.0 if filter_sid else 2800.0
        zf = z_off_map.get(sid, 0.0)
        x0, x1 = min(sx, ex) - thk * 0.5, max(sx, ex) + thk * 0.5
        y0, y1 = min(sy, ey) - thk * 0.5, max(sy, ey) + thk * 0.5
        _draw_iso_box(c, (x0, y0, zf), (max(100.0, x1 - x0), max(100.0, y1 - y0), wh), _proj, "#334155", "#FFFFFF", 0.45)
    c.restoreState()


def _render_group1_views_and_site(c, spec: dict[str, Any], plan: list[dict[str, Any]], total_sheets: int, f_reg: str, f_bld: str, company_dir: str | None, *, rev_dir: str | None = None) -> list[str]:
    codes: list[str] = []
    idx_map = {item["code"]: i + 1 for i, item in enumerate(plan)}
    # KT-03, KT-04 (Left & Right 45°), KT-05-ISO (Exploded), KT-06-COLOR (Colored Plans)
    axon_specs = [
        ("KT-03", "PHỐI CẢNH TỔNG THỂ 45° GÓC TRÁI", "persp_45_left"),
        ("KT-04", "PHỐI CẢNH TỔNG THỂ 45° GÓC PHẢI", "persp_45_right"),
        ("KT-05-ISO", "PHỐI CẢNH TÁCH TẦNG THEO TRỤC Z (EXPLODED)", "exploded_storeys"),
    ]
    for code, ttl, view_nm in axon_specs:
        _draw_arch_tb(c, spec, code, ttl, "Trục đo 3D", f_reg, f_bld, sheet_index=idx_map.get(code, 3), total_sheets=total_sheets, company_dir=company_dir)
        _rb.draw_view_in_box(c, spec, view_nm, _sk.WORK_X0, _sk.WORK_Y0 + 38.0, _sk.WORK_W, _sk.WORK_H - 42.0, f_reg, f_bld, rev_dir=rev_dir)
        _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, _sk.WORK_Y0 + 24.0, ttl, "Trục đo 3D", f_bld, f_reg=f_reg)
        c.showPage()
        codes.append(code)

    # KT-06-COLOR: Colored floorplan overview (prefers clean 3D Cycles ortho plan PNG when present)
    _draw_arch_tb(c, spec, "KT-06-COLOR", "MẶT BẰNG PHỐI MÀU CÔNG NĂNG CÁC TẦNG", "Theo BV", f_reg, f_bld, sheet_index=idx_map.get("KT-06-COLOR", 6), total_sheets=total_sheets, company_dir=company_dir)
    occ = _occupied_storeys(spec)[:3]
    cw = (_sk.WORK_W - (len(occ) - 1) * 12.0) / max(1, len(occ))
    for i, st in enumerate(occ):
        sid = st.get("id", "F1")
        vx = _sk.WORK_X0 + i * (cw + 12.0)
        v_info = _rb.get_or_render_view(spec, f"plan_color_{sid}", rev_dir=rev_dir)
        if v_info["mode"] == "png" and v_info["png_path"]:
            _rb.draw_view_in_box(c, spec, f"plan_color_{sid}", vx, _sk.WORK_Y0 + 36.0, cw, _sk.WORK_H - 42.0, f_reg, f_bld, rev_dir=rev_dir)
            _sk.draw_view_header(c, vx + cw * 0.5, _sk.WORK_Y0 + 28.0, str(st.get("name_vi") or sid), "Phối màu 3D", f_bld, f_reg=f_reg)
            continue
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(vx, _sk.WORK_Y0 + 22.0, cw, _sk.WORK_H - 26.0, fill=1, stroke=1)
        site = spec.get("site") or {}
        W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
        pt_fn, _, _, sc = _plan_xform(W, D, vx, _sk.WORK_Y0 + 36.0, cw, _sk.WORK_H - 60.0, pad=18.0)
        for sp in spec.get("spaces") or []:
            if sp.get("storey_id") == sid and sp.get("rect_mm"):
                x0, y0, sw, sd = [float(v) for v in sp["rect_mm"]]
                q0, q1 = pt_fn(x0, y0), pt_fn(x0 + sw, y0 + sd)
                col_hex = "#DBEAFE" if "wc" in str(sp.get("kind", "")).lower() else ("#DCFCE7" if "kitchen" in str(sp.get("kind", "")).lower() else "#FEF9C3")
                c.setFillColor(colors.HexColor(col_hex))
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=1)
        _draw_storey_shell(c, spec, sid, pt_fn, sc)
        _sk.draw_view_header(c, vx + cw * 0.5, _sk.WORK_Y0 + 28.0, str(st.get("name_vi") or sid), "Phối màu", f_bld, f_reg=f_reg)
    c.showPage()
    codes.append("KT-06-COLOR")

    # KT-07: Site Masterplan (1:100)
    _draw_arch_tb(c, spec, "KT-07", "MẶT BẰNG TỔNG THỂ KHU ĐẤT\nRANH ĐẤT - CHỈ GIỚI XÂY DỰNG - CHỈ TIÊU KT", "1 : 100", f_reg, f_bld, sheet_index=idx_map.get("KT-07", 7), total_sheets=total_sheets, company_dir=company_dir)
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 560.0, _sk.WORK_H - 12.0, pad=58.0)
    q0, q1 = pt_fn(0, 0), pt_fn(W, D)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.4)
    c.setDash(6, 3)
    c.rect(q0[0] - 8.0, q0[1] - 10.0, (q1[0] - q0[0]) + 16.0, (q1[1] - q0[1]) + 20.0, fill=0, stroke=1)
    c.setDash()
    _draw_storey_shell(c, spec, occ[0].get("id", "F1") if occ else "F1", pt_fn, sc)
    _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg)
    rx = _sk.WORK_X0 + 585.0
    rw = _sk.WORK_X1 - rx
    st_tbl = _sk.VectorTable(
        [_sk.TableColumn("Chỉ tiêu tổng mặt bằng", rw - 110.0, "left"), _sk.TableColumn("Giá trị", 110.0, "right")],
        font_reg=f_reg, font_bld=f_bld, font_size=6.2, row_pad_y=2.4, max_lines_per_cell=1,
    )
    st_tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 300.0, [
        {"cells": ["Chiều rộng × Chiều sâu đất", f"{W/1000:.2f}m × {D/1000:.2f}m"]},
        {"cells": ["Diện tích lô đất quy hoạch", f"{(W*D)/1e6:,.2f} m²"]},
        {"cells": ["Khoảng lùi sân trước / sau", f"{float(site.get('front_setback_mm') or 3000)/1000:.2f}m / {float(site.get('rear_setback_mm') or 2000)/1000:.2f}m"]},
        {"cells": ["Tổng số tầng xây dựng", f"{len(occ)} tầng + mái"]},
        {"cells": ["Cốt san nền vs vỉa hè", "+0.300 m"]},
    ])
    c.showPage()
    codes.append("KT-07")

    # KT-08: Gate, Fence & Landscape (when present)
    gf = spec.get("vn_gate_fence") or {}
    ls = spec.get("landscape_elements") or []
    if gf or ls:
        _draw_arch_tb(c, spec, "KT-08", "CHI TIẾT CỔNG - HÀNG RÀO & CẢNH QUAN SÂN VƯỜN\n(ĐỌC TỪ VN_GATE_FENCE & LANDSCAPE_ELEMENTS)", "1 : 50", f_reg, f_bld, sheet_index=idx_map.get("KT-08", 8), total_sheets=total_sheets, company_dir=company_dir)
        gx, gy, gw, gh = _sk.WORK_X0 + 20.0, 360.0, 620.0, 320.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(gx, gy, gw, 16.0, fill=1, stroke=1)  # plinth
        # Piers & Aluminum Gate leaves
        for px_r in (gx + 40.0, gx + 200.0, gx + 420.0, gx + 540.0):
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(px_r, gy + 16.0, 26.0, 170.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.rect(gx + 226.0, gy + 24.0, 96.0, 152.0, fill=1, stroke=1)
        c.rect(gx + 324.0, gy + 24.0, 96.0, 152.0, fill=1, stroke=1)
        _sk.draw_view_header(c, gx + gw * 0.5, gy - 26.0, "MẶT ĐỨNG CỔNG CHÍNH & HÀNG RÀO MẶT TIỀN", "1 : 50", f_bld, f_reg=f_reg)
        gm = gf.get("metrics") or {}
        _sk.draw_text(c, _sk.WORK_X0 + 660.0, _sk.WORK_Y1 - 40.0, "THÔNG SỐ CỔNG & CẢNH QUAN", f_bld, 7.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        _sk.draw_text(c, _sk.WORK_X0 + 660.0, _sk.WORK_Y1 - 62.0, f"• Chiều cao trụ cổng: {gm.get('pier_height_mm', 2800)} mm", f_reg, 6.4, region="work")
        _sk.draw_text(c, _sk.WORK_X0 + 660.0, _sk.WORK_Y1 - 80.0, f"• Rộng cánh cổng chính: {gm.get('gate_width_mm', 3400)} mm", f_reg, 6.4, region="work")
        for li, le in enumerate(ls[:6]):
            _sk.draw_text(c, _sk.WORK_X0 + 660.0, _sk.WORK_Y1 - 110.0 - li * 16.0, f"• {le.get('name', le.get('id', 'Cảnh quan'))}", f_reg, 6.2, region="work", max_w=280.0, auto_shrink=True)
        c.showPage()
        codes.append("KT-08")
    return codes


def _render_storey_thematic_sheets(c, spec: dict[str, Any], sheet_item: dict[str, Any], cat_items: dict[str, Any], total_sheets: int, s_idx: int, f_reg: str, f_bld: str, company_dir: str | None, *, rev_dir: str | None = None) -> str:
    code = sheet_item["code"]
    sid = sheet_item["storey_id"]
    kind = sheet_item["kind"]
    _draw_arch_tb(c, spec, code, sheet_item["title"], sheet_item.get("scale", "1 : 75"), f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)

    if kind == "ISO":
        _rb.draw_view_in_box(c, spec, f"iso_3d_{sid}", _sk.WORK_X0, _sk.WORK_Y0 + 18.0, _sk.WORK_W, _sk.WORK_H - 22.0, f_reg, f_bld, rev_dir=rev_dir)
        _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, _sk.WORK_Y0 + 28.0, sheet_item["title"], "Trục đo 3D", f_bld, f_reg=f_reg)
        c.showPage()
        return code

    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    has_right_panel = kind in ("WALL", "TILE", "CEIL", "DOOR")
    plan_w = 570.0 if has_right_panel else 670.0
    pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0, plan_w, _sk.WORK_H - 12.0, pad=56.0)
    placer = _sk.SmartTagPlacer()
    _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg, placer=placer)

    # Kind-specific floor overlays before walls/doors
    spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid]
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
            c.restoreState()
            placer.place_tag(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"{tcode} ({fin.get('tile_mm', '800×800')})", f_bld, 5.2, color_hex="#1E3A8A", draw_leader=False)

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
                # Downlight points
                for fx_r in (0.3, 0.7):
                    for fy_r in (0.3, 0.7):
                        lx_d = q0[0] + (q1[0] - q0[0]) * fx_r
                        ly_d = q0[1] + (q1[1] - q0[1]) * fy_r
                        c.setFillColor(colors.HexColor("#FEF08A"))
                        c.setStrokeColor(colors.HexColor("#DC2626"))
                        c.circle(lx_d, ly_d, 2.5, fill=1, stroke=1)
                c.restoreState()
                placer.place_tag(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"Trần H=+{cz.get('height_clear_mm', 2950)}", f_bld, 5.1, color_hex="#0369A1", draw_leader=False)

    # Structural shell (walls/columns/openings)
    _draw_storey_shell(
        c, spec, sid, pt_fn, sc,
        faded=(kind in ("FURN", "TILE", "DOOR", "CEIL")),
        highlight_walls=(kind == "WALL"),
        highlight_openings=(kind == "DOOR"),
        placer=placer,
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
            placer.place_tag(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"{sp.get('name', sp.get('id', ''))} ({area_m2}m²)", f_bld, 5.2, color_hex="#0F172A", draw_leader=False)
        # Section cut markers on architectural plan
        q0_b, q1_b = pt_fn(0, D * 0.45), pt_fn(W, D * 0.45)
        _sk.draw_section_cut_line(c, q0_b[0] - 18.0, q0_b[1], q1_b[0] + 18.0, q1_b[1], "1-1", "KT-35", f_bld)

    # Right side specification panel per thematic type
    rx = _sk.WORK_X0 + plan_w + 14.0
    rw = _sk.WORK_X1 - rx
    if kind == "WALL":
        walls_s = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
        l200 = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) / 1000.0 for w in walls_s if float(w.get("thickness_mm") or 200) >= 180)
        l100 = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) / 1000.0 for w in walls_s if float(w.get("thickness_mm") or 200) < 180)
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Loại tường xây", 150.0, "left"), _sk.TableColumn("Dài (md)", 70.0, "right"), _sk.TableColumn("Diện tích (m²)", rw - 220.0, "right")],
            font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.2, max_lines_per_cell=1,
        )
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 420.0, [
            {"cells": ["Tường gạch 200mm (bao che)", f"{l200:.1f}", f"{l200 * 3.1:.1f}"]},
            {"cells": ["Tường gạch 100mm (ngăn phòng)", f"{l100:.1f}", f"{l100 * 3.1:.1f}"]},
            {"cells": ["TỔNG KHỐI LƯỢNG TƯỜNG TẦNG", f"{l200 + l100:.1f}", f"{(l200 + l100) * 3.1:.1f}"], "bold": True},
        ])
    elif kind == "TILE":
        fins = [f for f in (spec.get("floor_finishes") or []) if f.get("storey_id") == sid]
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Mã", 44.0, "center"), _sk.TableColumn("Phòng", 110.0, "left"), _sk.TableColumn("Gạch", 64.0, "center"), _sk.TableColumn("Ghi chú", rw - 218.0, "left")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.0, max_lines_per_cell=1,
        )
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 300.0, [
            {"cells": [f["code"], str(f["space_name"]), str(f["tile_mm"]), f"i={f['slope_pct']}%" if f.get("slope_pct") else "Mạch 2mm"]}
            for f in fins[:16]
        ])
    elif kind == "DOOR":
        ops_s = [o for o in (spec.get("openings") or []) if o.get("storey_id") == sid]
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Ký hiệu", 76.0, "left"), _sk.TableColumn("Loại", 64.0, "center"), _sk.TableColumn("Rộng×Cao", 86.0, "center"), _sk.TableColumn("Bậu", rw - 226.0, "right")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.0, max_lines_per_cell=1,
        )
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 260.0, [
            {"cells": [str(o.get("id", ""))[:14], "Cửa đi" if o.get("kind") == "door" else "Cửa sổ", f"{int(o.get('width_mm') or 900)}×{int(o.get('height_mm') or 2200)}", f"+{int(o.get('sill_mm') or 0)}"]}
            for o in ops_s[:22]
        ])
    elif kind == "CEIL":
        czs = [z for z in (spec.get("ceiling_zones") or []) if z.get("storey_id") == sid]
        tbl = _sk.VectorTable(
            [_sk.TableColumn("Không gian", 120.0, "left"), _sk.TableColumn("Cao (mm)", 58.0, "right"), _sk.TableColumn("Đèn LED (m)", 56.0, "right"), _sk.TableColumn("Loại trần", rw - 234.0, "left")],
            font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.0, max_lines_per_cell=1,
        )
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, 300.0, [
            {"cells": [z["space_name"], str(z["height_clear_mm"]), f"{z['cove_led_m']}", z["ceiling_type"]]}
            for z in czs[:16]
        ])
    else:
        _sk.draw_text(c, rx, _sk.WORK_Y1 - 18.0, f"GHI CHÚ {sheet_item['title'][:36]}", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", max_w=rw - 6.0, auto_shrink=True)
        _sk.draw_text(c, rx, _sk.WORK_Y1 - 40.0, "• Kiểm tra kích thước thông thủy cửa trước khi xây.", f_reg, 6.2, region="work", max_w=rw - 6.0, auto_shrink=True)
        _sk.draw_text(c, rx, _sk.WORK_Y1 - 56.0, "• Hộp kỹ thuật MEP kiểm tra phối hợp bản vẽ ME/P.", f_reg, 6.2, region="work", max_w=rw - 6.0, auto_shrink=True)

    c.showPage()
    return code


def _render_furn_schedule_and_roof(c, spec: dict[str, Any], cat_items: dict[str, Any], sched_code: str, total_sheets: int, s_idx: int, f_reg: str, f_bld: str, company_dir: str | None) -> list[str]:
    codes: list[str] = []
    # 1. Building-wide Furniture Schedule
    _draw_arch_tb(c, spec, sched_code, "BẢNG THỐNG KÊ NỘI THẤT & THIẾT BỊ TOÀN NHÀ", "Bảng TK", f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)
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
    tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 12.0, _sk.WORK_Y0 + 14.0, rows[:28])
    c.showPage()
    codes.append(sched_code)

    # 2. KT-02B: Detailed Roof Plan from `vn_smart_roof`
    _draw_arch_tb(c, spec, "KT-02B", "MẶT BẰNG MÁI & HỆ THOÁT NƯỚC MÁI\n(VN_SMART_ROOF · BỒN NƯỚC - NLMT - SÊ NÔ)", "1 : 75", f_reg, f_bld, sheet_index=s_idx + 1, total_sheets=total_sheets, company_dir=company_dir, legacy_code="KT-02B")
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    pt_fn, ox, oy, sc = _plan_xform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 620.0, _sk.WORK_H - 12.0, pad=56.0)
    _draw_grid_and_3tier(c, spec, pt_fn, ox, oy, sc, f_reg)
    q0, q1 = pt_fn(0, 0), pt_fn(W, D)
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=1)
    # Gutters & slope arrows
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(1.4)
    c.line(q0[0] + 10.0, q0[1] + 10.0, q1[0] - 10.0, q0[1] + 10.0)
    c.line(q0[0] + 10.0, q1[1] - 10.0, q1[0] - 10.0, q1[1] - 10.0)
    _sk.draw_centred_text(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), "MÁI CHÍNH (ĐỘ DỐC i=2% VỀ PHỄU THU)", f_bld, 6.8, color_hex="#1E3A8A", region="work")
    # Roof tank & Solar panels markers
    c.setFillColor(colors.HexColor("#DBEAFE"))
    c.rect(q0[0] + 24.0, q1[1] - 74.0, 56.0, 36.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, q0[0] + 52.0, q1[1] - 58.0, "BỒN INOX", f_bld, 5.4, region="work")
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.rect(q1[0] - 88.0, q1[1] - 74.0, 62.0, 36.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, q1[0] - 57.0, q1[1] - 58.0, "MÁY NLMT", f_bld, 5.4, region="work")

    rf = (spec.get("vn_smart_roof") or {}).get("metrics") or {}
    rx = _sk.WORK_X0 + 635.0
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 24.0, "THÔNG SỐ HỆ MÁI & THOÁT NƯỚC", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 44.0, f"• Kiểu mái: {rf.get('roof_type', (spec.get('brief') or {}).get('roof_type', 'Mái BTCT / Mansard'))}", f_reg, 6.2, region="work")
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 62.0, f"• Độ dốc thiết kế: i = {rf.get('slope_pct', 2.0)}%", f_reg, 6.2, region="work")
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 80.0, "• Phễu thu mái cầu chắn rác Inox D90.", f_reg, 6.2, region="work")
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 98.0, "• Sê-nô chống thấm SikaTop Seal-107 (2 lớp).", f_reg, 6.2, region="work")
    c.showPage()
    codes.append("KT-02B")
    return codes


def _draw_scene_in_box(c, scene: dict[str, Any], vx: float, vy: float, vw: float, vh: float, f_reg: str, f_bld: str) -> int:
    x0, z0, x1, z1 = scene["bounds"]
    need = max((x1 - x0) / max(80.0, vw - 40.0), (z1 - z0) / max(80.0, vh - 40.0)) * 2.8346
    den = next((d for d in (50, 75, 100, 125, 150, 200, 250) if d >= need), 200)
    k = 2.8346 / den
    offx = vx + (vw - (x1 - x0) * k) * 0.5 - x0 * k
    offy = vy + (vh - (z1 - z0) * k) * 0.5 - z0 * k
    placer = _sk.SmartTagPlacer((vx, vy, vx + vw, vy + vh))
    clip_b = (vx, vy, vx + vw, vy + vh)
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
            fs = max(4.2, min(7.5, p["size"] * k))
            box_try = _sk._text_box(txt, tx, ty, fnt, fs, {"m": "center", "l": "left", "r": "right"}[p["anchor"]])
            if placer.is_free(box_try, check_obstacles=False):
                placer.placed.append(box_try)
                if p["anchor"] == "m":
                    _sk.draw_centred_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)
                elif p["anchor"] == "r":
                    _sk.draw_right_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)
                else:
                    _sk.draw_text(c, tx, ty, txt, fnt, fs, color_hex=p["fill"], region="work", clip_rect=clip_b)
    return den


def _render_group3_elevations_sections(c, spec: dict[str, Any], plan: list[dict[str, Any]], total_sheets: int, f_reg: str, f_bld: str, company_dir: str | None) -> list[str]:
    codes: list[str] = []
    sec_p = section_planes(spec) or [("B-B", 2500.0, "qua cầu thang"), ("C-C", 7500.0, "qua phòng chính")]
    for idx_all, item in enumerate(plan):
        if item.get("group") != "G3":
            continue
        code = item["code"]
        kind = item["kind"]
        s_idx = idx_all + 1
        if kind == "ELEV":
            sc = elevation_scene(spec, item["side"])
            _draw_arch_tb(c, spec, code, item["title"], "1 : 75", f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir, legacy_code="KT-05" if item["side"] == "front" else "")
            den = _draw_scene_in_box(c, sc, _sk.WORK_X0, _sk.WORK_Y0 + 26.0, _sk.WORK_W - 190.0, _sk.WORK_H - 36.0, f_reg, f_bld)
            _sk.draw_view_header(c, _sk.WORK_X0 + (_sk.WORK_W - 190.0) * 0.5, _sk.WORK_Y0 + 20.0, item["title"], f"1 : {den}", f_bld, f_reg=f_reg)
            # Material finish callout box on right
            rx = _sk.WORK_X1 - 178.0
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(rx, _sk.WORK_Y0 + 26.0, 174.0, _sk.WORK_H - 36.0, fill=1, stroke=1)
            _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 24.0, "GHI CHÚ HOÀN THIỆN", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
            mats = [
                "1. Sơn ngoại thất 2 lớp chống kiềm.",
                "2. Phào chỉ GFRC / vữa trát định hình.",
                "3. Lan can kính 10mm cường lực.",
                "4. Cửa nhôm Xingfa hệ 55 kính an toàn.",
                "5. Gờ chỉ nhỏ giọt dưới ô văng/ban công.",
            ]
            for mi, mt in enumerate(mats):
                _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 48.0 - mi * 28.0, mt, f_reg, 6.0, region="work", clip_rect=(rx, _sk.WORK_Y0 + 28.0, rx + 174.0, _sk.WORK_Y1), max_w=158.0, auto_shrink=True)
            c.showPage()
            codes.append(code)

        elif kind == "WALL_SEC":
            _draw_arch_tb(c, spec, code, item["title"], "1 : 25", f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)
            # Facade Wall Section 1:25 showing porch, balcony drip, cornice & louver
            lx = _sk.WORK_X0 + 80.0
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            for fl_i in range(3):
                fy = 120.0 + fl_i * 190.0
                c.rect(lx, fy, 180.0, 18.0, fill=1, stroke=1)  # slab
                c.rect(lx + 180.0, fy, 110.0, 16.0, fill=1, stroke=1)  # balcony cantilever
                c.setFillColor(colors.HexColor("#FEF3C7"))
                c.rect(lx + 140.0, fy + 18.0, 26.0, 172.0, fill=1, stroke=1)  # wall
                c.setFillColor(colors.HexColor("#DBEAFE"))
                c.rect(lx + 278.0, fy + 16.0, 6.0, 64.0, fill=1, stroke=1)  # glass railing
                c.setFillColor(colors.HexColor("#E2E8F0"))
            _sk.draw_view_header(c, lx + 160.0, 74.0, "KHAI TRIỂN MẶT CẮT TƯỜNG MẶT TIỀN", "1 : 25", f_bld, f_reg=f_reg)
            louvers = spec.get("parametric_louvers") or []
            _sk.draw_text(c, 520.0, _sk.WORK_Y1 - 40.0, "CHI TIẾT CẤU TẠO LAM & GỜ MẶT TIỀN", f_bld, 7.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
            _sk.draw_text(c, 520.0, _sk.WORK_Y1 - 62.0, "• Chỉ nhỏ giọt (drip groove) 15×10mm phía dưới ô văng/ban công.", f_reg, 6.4, region="work")
            _sk.draw_text(c, 520.0, _sk.WORK_Y1 - 80.0, "• Chân tường ban công đánh vát, bo chân góc + quét 2 lớp chống thấm.", f_reg, 6.4, region="work")
            for li, lv in enumerate(louvers[:4]):
                lm = lv.get("metrics") or lv
                _sk.draw_text(c, 520.0, _sk.WORK_Y1 - 110.0 - li * 18.0, f"• Lam chắn nắng {lm.get('id', li+1)}: hướng {lm.get('facade', 'mặt tiền')} ({lm.get('orientation', 'đứng')})", f_reg, 6.2, region="work")
            c.showPage()
            codes.append(code)

        elif kind == "SECTION":
            idx_s = min(item.get("idx", 0), len(sec_p) - 1)
            slbl, yc = str(sec_p[idx_s][0]), float(sec_p[idx_s][1])
            sc = section_scene(spec, yc, slbl)
            _draw_arch_tb(c, spec, code, item["title"], "1 : 75", f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir, legacy_code="KT-06" if idx_s == 0 else "")
            den = _draw_scene_in_box(c, sc, _sk.WORK_X0, _sk.WORK_Y0 + 26.0, _sk.WORK_W - 190.0, _sk.WORK_H - 36.0, f_reg, f_bld)
            _sk.draw_view_header(c, _sk.WORK_X0 + (_sk.WORK_W - 190.0) * 0.5, _sk.WORK_Y0 + 20.0, slbl, f"1 : {den}", f_bld, f_reg=f_reg)
            rx = _sk.WORK_X1 - 178.0
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(rx, _sk.WORK_Y0 + 26.0, 174.0, _sk.WORK_H - 36.0, fill=1, stroke=1)
            _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 24.0, "CẤU TẠO SÀN CÁC TẦNG", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work")
            layers = [
                "ST1 (Sàn phòng khô):",
                " - Gạch 800×800 / Vữa 30mm",
                " - Bản BTCT dày 120mm",
                "ST4 (Sàn âm WC -50mm):",
                " - Gạch nhám + Sika 2 lớp",
                "NỀN TẦNG 1 (±0.000):",
                " - Gạch + Lót BT B10 100mm",
                " - Đá 4x6 + Cát đầm chặt",
            ]
            for li, lt in enumerate(layers):
                _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 48.0 - li * 20.0, lt, f_bld if lt.endswith(":") else f_reg, 6.0, region="work", clip_rect=(rx, _sk.WORK_Y0 + 28.0, rx + 174.0, _sk.WORK_Y1), max_w=158.0, auto_shrink=True)
            c.showPage()
            codes.append(code)
    return codes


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
    """Generate full `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` (pure Architecture, A3 Landscape)."""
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
    total_sheets = len(plan)

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    codes: list[str] = []
    codes.extend(_render_kt01_kt02(c, work_spec, plan, cat_items, f_reg, f_bld, company_dir))
    codes.extend(_render_group1_views_and_site(c, work_spec, plan, total_sheets, f_reg, f_bld, company_dir, rev_dir=eff_rev_dir))

    # Map plan index to rendered sheets for G2
    idx_map = {item["code"]: i + 1 for i, item in enumerate(plan)}
    for item in plan:
        if item.get("group") == "G2":
            knd = item.get("kind")
            if knd == "FURN_SCHED":
                sched_code = item["code"]
                codes.extend(_render_furn_schedule_and_roof(c, work_spec, cat_items, sched_code, total_sheets, idx_map[item["code"]], f_reg, f_bld, company_dir))
            elif knd == "ROOF":
                continue
            else:
                codes.append(_render_storey_thematic_sheets(c, work_spec, item, cat_items, total_sheets, idx_map[item["code"]], f_reg, f_bld, company_dir, rev_dir=eff_rev_dir))

    codes.extend(_render_group3_elevations_sections(c, work_spec, plan, total_sheets, f_reg, f_bld, company_dir))
    codes.extend(_ad.render_group4_details(c, work_spec, plan, _draw_arch_tb, total_sheets, f_reg, f_bld, company_dir, eff_rev_dir, cat_items=cat_items))
    codes.extend(_ad.render_group5_openings(c, work_spec, plan, cat_items, _draw_arch_tb, total_sheets, f_reg, f_bld, company_dir))
    c.save()

    scale_log = [{"sheet": sc, "label": "1:75 / Kiến trúc", "drawn_denoms": []} for sc in codes]
    # Keep legacy KT-05, KT-06, KT-02B cross-reference keys in sheet_scale_log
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
        "ledger_audit": ledger.audit_all(),
        "hydrated_spec": work_spec,
    }


__all__ = [
    "generate_arch_dossier_pdf",
    "hydrate_arch_finishes",
    "plan_arch_sheets",
]
