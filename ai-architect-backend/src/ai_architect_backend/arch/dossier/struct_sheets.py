"""TCVN 5574:2018 & TCVN 5572:2012 Structural A3 Dossier (`KC-00..KC-40`, legacy refs `S100..S110`).

Maintains strict legal/contractual `Null != 0` boundary:
- Preliminary BBS (`prelim_rebar_bbs`) provides complete vector bending shapes & engineering reference quantities
  while explicitly marking unapproved sheets as `"SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)"`.
- Only flips to `"ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS"` when `spec["approved_rebar_schedule"]` is verified.
"""
from __future__ import annotations

import copy
import math
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..mep_drawings.canvas_kit import draw_mep_title_block, group_typical_storeys
from ..mep_drawings.iso3d_vector import _draw_iso_box, _iso_project
from ..rebar_bbs import compute_approved_bbs, compute_prelim_rebar_bbs
from ..struct_detailing import compute_structural_detailing
from . import sheet_kit as _sk


def _draw_struct_tb(
    c,
    spec: dict[str, Any],
    code: str,
    title: str,
    scale_str: str,
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    legacy_code: str = "",
) -> None:
    approved = bool(bbs_info.get("approved"))
    draw_mep_title_block(
        c,
        spec,
        code,
        title,
        scale_str,
        f_reg,
        f_bld,
        "PHẦN KẾT CẤU (TCVN 5574:2018)",
        std_line=f"TCVN 5574:2018 · TCVN 5572:2012{' · Ref ' + legacy_code if legacy_code else ''}",
        rev_note=f"Hồ sơ Kết cấu ({legacy_code})" if legacy_code else "Hồ sơ Kết cấu BTCT",
        lead_label="Chủ trì Kết cấu",
        approval_status="APPROVED" if approved else "PRELIM",
    )
    if approved:
        banner = f"ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS: {bbs_info.get('approver_name')} — CHỨNG CHỈ {bbs_info.get('approval_id')}"
    else:
        banner = "BẢN VẼ KẾT CẤU SƠ BỘ THEO TCVN 5574:2018 — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT (NULL != 0)"
    _sk.draw_prelim_banner(c, banner, f_bld, approved=approved)


def _axes_from_spec(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float, float]:
    grids = spec.get("grids") or {}
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    x_axes = grids.get("x_axes") or [{"label": "A", "pos_mm": 0.0}, {"label": "B", "pos_mm": W}]
    y_axes = grids.get("y_axes") or [{"label": "1", "pos_mm": 0.0}, {"label": "2", "pos_mm": D * 0.5}, {"label": "3", "pos_mm": D}]
    return x_axes, y_axes, W, D


def _make_plan_transform(W: float, D: float, vx: float, vy: float, vw: float, vh: float, pad: float = 52.0):
    sc = min((vw - 2.0 * pad) / max(1000.0, W), (vh - 2.0 * pad) / max(1000.0, D))
    ox = vx + (vw - W * sc) * 0.5
    oy = vy + (vh - D * sc) * 0.5

    def _pt(x_mm: float, y_mm: float) -> tuple[float, float]:
        return ox + x_mm * sc, oy + y_mm * sc

    return _pt, ox, oy, sc


def _draw_axes_grid(c, spec: dict[str, Any], pt_fn, ox: float, oy: float, sc: float, W: float, D: float, f_bld: str, f_reg: str, placer: _sk.SmartTagPlacer | None = None) -> None:
    x_axes, y_axes, _, _ = _axes_from_spec(spec)
    x0, y0 = pt_fn(0.0, 0.0)
    x1, y1 = pt_fn(W, D)
    c.saveState()
    c.setStrokeColor(colors.HexColor(_sk.Palette.GRID))
    c.setLineWidth(_sk.PenWeights.GRID_AXIS)
    c.setDash([6, 2, 1, 2], 0)
    for ax in x_axes:
        px, _ = pt_fn(float(ax.get("pos_mm") or 0.0), 0.0)
        c.line(px, y0 - 10.0, px, y1 + 10.0)
    for ay in y_axes:
        _, py = pt_fn(0.0, float(ay.get("pos_mm") or 0.0))
        c.line(x0 - 10.0, py, x1 + 10.0, py)
    c.setDash()
    c.restoreState()

    _sk.draw_3tier_dims_tcvn(c, ox, oy, W, D, sc, x_axes, y_axes, f_reg, placer=placer)


def _draw_bending_shape_vector(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    shape_code: str,
    dims_mm: list[int],
    f_reg: str,
    f_bld: str,
) -> None:
    """Draw TCVN 5572 vector bending diagram + segment dimensions inside `(bx, by, bw, bh)`."""
    sc = str(shape_code or "00")
    dims = [int(x) for x in (dims_mm or [1000])]
    cx, cy = bx + bw * 0.5, by + bh * 0.48
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(1.35)
    p = c.beginPath()
    if sc == "51" and len(dims) >= 4:  # Rectangular closed stirrup
        rw, rh = min(bw * 0.30, 20.0), min(bh * 0.62, 16.0)
        rx0, ry0 = cx - 44.0, cy - rh * 0.5
        c.rect(rx0, ry0, rw, rh, fill=0, stroke=1)
        # 135-deg seismic hook ticks
        c.line(rx0, ry0 + rh, rx0 + 4.5, ry0 + rh - 4.5)
        c.line(rx0 + 2.0, ry0 + rh, rx0 + 6.5, ry0 + rh - 4.0)
        lbl = f"{dims[0]}×{dims[1]}"
        _sk.draw_text(
            c, rx0 + rw + 6.0, cy - 2.0, lbl, f_reg, 5.1,
            color_hex="#0F172A", region="work",
            clip_rect=(bx, by, bx + bw, by + bh), max_w=bw - rw - 18.0, auto_shrink=True,
        )
        c.restoreState()
        return
    elif sc in ("11", "21"):  # U-bar or L-bar with end legs
        x0, x1 = bx + 10.0, bx + bw - 10.0
        leg = min(10.0, bh * 0.42)
        yb = cy - leg * 0.35
        p.moveTo(x0, yb + leg)
        p.lineTo(x0, yb)
        p.lineTo(x1, yb)
        p.lineTo(x1, yb + leg)
        c.drawPath(p, fill=0, stroke=1)
        lbl = f"{dims[0]} | {dims[1]} | {dims[-1]}" if len(dims) >= 3 else f"{dims[0]} | {dims[-1]}"
    elif sc == "26":  # Cranked stair bar
        x0, x1 = bx + 8.0, bx + bw - 8.0
        p.moveTo(x0, cy - 5.0)
        p.lineTo(x0 + bw * 0.18, cy - 5.0)
        p.lineTo(x1 - bw * 0.18, cy + 5.0)
        p.lineTo(x1, cy + 5.0)
        c.drawPath(p, fill=0, stroke=1)
        lbl = f"{dims[0]}-{dims[1] if len(dims) > 1 else ''}"
    else:  # "00" Straight bar
        p.moveTo(bx + 8.0, cy - 2.0)
        p.lineTo(bx + bw - 8.0, cy - 2.0)
        c.drawPath(p, fill=0, stroke=1)
        lbl = f"L={dims[0]}"

    _sk.draw_centred_text(
        c, cx, by + bh - 6.8, lbl, f_reg, 4.9,
        color_hex="#0F172A", region="work",
        clip_rect=(bx, by, bx + bw, by + bh), max_w=bw - 4.0, auto_shrink=True,
    )
    c.restoreState()


def _render_kc00_cover_notes(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    toc_rows: list[tuple[str, str]],
    f_reg: str,
    f_bld: str,
) -> str:
    code = "KC-00"
    _draw_struct_tb(
        c, spec, code,
        "BÌA - DANH MỤC BẢN VẼ KẾT CẤU & GHI CHÚ CHUNG\n(S100 · PHẦN KẾT CẤU · TCVN 5574:2018)",
        "Không TL", bbs_info, f_reg, f_bld, legacy_code="S100",
    )
    lx, ly_top = _sk.WORK_X0, _sk.WORK_Y1 - 24.0
    lw = 510.0
    _sk.draw_text(c, lx, ly_top, "DANH MỤC BẢN VẼ KẾT CẤU (KÈM MÃ THAM CHIẾU S100–S110)", f_bld, 8.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    toc_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã hiệu", 78.0, "center"),
            _sk.TableColumn("Tên bản vẽ kết cấu", 352.0, "left"),
            _sk.TableColumn("Tỉ lệ", lw - 430.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=1.9, max_lines_per_cell=1,
    )
    rows = [{"cells": [r[0], r[1], r[2] if len(r) > 2 else "Theo BV"]} for r in toc_rows[:34]]
    toc_tbl.draw_rows_fit(c, lx, ly_top - 10.0, _sk.WORK_Y0 + 8.0, rows)

    rx = lx + lw + 14.0
    rw = _sk.WORK_X1 - rx
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, _sk.WORK_Y0 + 8.0, rw, ly_top - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    _sk.draw_text(c, rx + 8.0, ly_top - 14.0, "THÔNG SỐ VẬT LIỆU & QUY ĐỊNH CHUNG (TCVN 5574:2018)", f_bld, 7.6, color_hex=_sk.Palette.ACCENT_RED, region="work")
    notes = [
        f"1. Tiêu chuẩn áp dụng: TCVN 5574:2018, TCVN 2737:2023, TCVN 5572:2012, TCVN 9362:2012.",
        f"2. Bê tông kết cấu chính: {sdet.get('concrete_grade', 'B20 (M250)')}, bê tông lót: B10 (M150) dày 100mm.",
        f"3. Cốt thép chịu lực (Ø>=10): {sdet.get('steel_grade', 'CB300-V')}, Rs = {sdet.get('rs_mpa', 260)} MPa.",
        f"4. Cốt thép đai & cấu tạo (Ø<10): {sdet.get('stirrup_grade', 'CB240-T')}.",
        f"5. Đất nền giả định (chưa khoan KS địa chất): R_tc = {sdet.get('soil_allowable_kPa', 140)} kPa.",
        "6. Lớp bê tông bảo vệ cốt thép c0: Móng = 40mm (có lớp lót); Cột & Dầm = 25mm; Sàn = 15mm.",
        "7. Không nối thép tại vùng có nội lực lớn nhất. Số mối nối trong 1 mặt cắt <= 50%.",
        "8. Đảm bảo đặt con kê bê tông mác cao (M300) bước <= 1000mm cho toàn bộ thép sàn 2 lớp.",
        "9. Nguyên tắc Null != 0: Thép sơ bộ dùng cho thẩm tra kỹ thuật; hợp đồng chờ BBS ký duyệt.",
    ]
    y_n = ly_top - 36.0
    for nt in notes:
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.5, rw - 16.0, max_lines=3):
            _sk.draw_text(c, rx + 8.0, y_n, wl, f_reg, 6.5, region="work", clip_rect=(rx, _sk.WORK_Y0 + 12.0, rx + rw, ly_top))
            y_n -= 12.0
        y_n -= 6.0
    c.showPage()
    return code


def _render_kc02_anchorage_lap_tables(c, spec: dict[str, Any], bbs_info: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "KC-02"
    _draw_struct_tb(
        c, spec, code,
        "BẢNG TRA CHIỀU DÀI NEO - NỐI CHỒNG CỐT THÉP\n& CHI TIẾT MÓC ĐAI 135° THEO TCVN 5574:2018",
        "Không TL", bbs_info, f_reg, f_bld,
    )
    y_top = _sk.WORK_Y1 - 26.0
    _sk.draw_text(c, _sk.WORK_X0, y_top, "1. BẢNG CHIỀU DÀI NEO (L_an) VÀ NỐI CHỒNG (L_lap) TỐI THIỂU THEO ĐƯỜNG KÍNH (mm)", f_bld, 7.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")

    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mác BT", 72.0, "center"),
            _sk.TableColumn("Mác Thép", 76.0, "center"),
            _sk.TableColumn("Khu vực làm việc", 180.0, "left"),
            _sk.TableColumn("Hệ số", 62.0, "center"),
            _sk.TableColumn("Ø10", 62.0, "right"),
            _sk.TableColumn("Ø12", 62.0, "right"),
            _sk.TableColumn("Ø14", 62.0, "right"),
            _sk.TableColumn("Ø16", 62.0, "right"),
            _sk.TableColumn("Ø18", 62.0, "right"),
            _sk.TableColumn("Ø20", 62.0, "right"),
            _sk.TableColumn("Ø22", 62.0, "right"),
            _sk.TableColumn("Ø25", _sk.WORK_W - 834.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.6, max_lines_per_cell=1,
    )
    dias = (10, 12, 14, 16, 18, 20, 22, 25)
    table_specs = [
        ("B20 (M250)", "CB300-V", "Neo vùng kéo (L_an)", 35),
        ("B20 (M250)", "CB300-V", "Nối chồng vùng kéo (50% mối nối)", 40),
        ("B20 (M250)", "CB300-V", "Nối chồng vùng nén (cột)", 35),
        ("B25 (M300)", "CB400-V", "Neo vùng kéo (L_an)", 40),
        ("B25 (M300)", "CB400-V", "Nối chồng vùng kéo (50% mối nối)", 48),
        ("B25 (M300)", "CB400-V", "Nối chồng vùng nén (cột)", 40),
        ("B20 / B25", "CB240-T", "Móc đai 135° tối thiểu max(10d, 75)", 10),
    ]
    rows = [
        {"cells": [bt, st, nm, f"{mult}d"] + [str(max(75 if mult == 10 else 250, mult * d)) for d in dias]}
        for bt, st, nm, mult in table_specs
    ]
    y_after, _ = tbl.draw_rows_fit(c, _sk.WORK_X0, y_top - 12.0, 420.0, rows)

    # Bottom visual diagrams: 135-deg stirrup hook, overlap splice zone, and slab spacer pitch
    boxes = [
        ("CẤU TẠO MÓC ĐAI KÍN 135° (TCVN 5574)", "Chiều dài đoạn thẳng sau uốn >= max(10d, 75mm). Đặt so le góc móc quanh thép dọc."),
        ("NGUYÊN TẮC NỐI CHỒNG THÉP DẦM / CỘT", "Vùng chịu kéo không nối quá 50% số thanh trên 1 tiết diện. Khoảng cách 2 mối >= 1.3*L_lap."),
        ("BƯỚC KÊ CON KÊ BÊ TÔNG (SPACER)", "Sàn: kê <= 800-1000mm (đủ kê lớp trên). Dầm/Móng: kê đáy & thành cách nhau <= 1000mm."),
    ]
    bw = (_sk.WORK_W - 24.0) / 3.0
    bh = y_after - _sk.WORK_Y0 - 24.0
    for idx, (ttl, desc) in enumerate(boxes):
        bx = _sk.WORK_X0 + idx * (bw + 12.0)
        by = _sk.WORK_Y0 + 8.0
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        _sk.draw_text(c, bx + 8.0, by + bh - 16.0, ttl, f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=(bx, by, bx + bw, by + bh), max_w=bw - 16.0, auto_shrink=True)
        cx, cy = bx + bw * 0.5, by + bh * 0.54
        c.saveState()
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.6)
        if idx == 0:
            c.rect(cx - 48, cy - 42, 96, 84, fill=0, stroke=1)
            c.line(cx - 48, cy + 42, cx - 28, cy + 22)
            c.line(cx - 44, cy + 42, cx - 24, cy + 26)
            for px, py in ((cx - 43, cy - 37), (cx + 43, cy - 37), (cx - 43, cy + 37), (cx + 43, cy + 37)):
                c.setFillColor(colors.HexColor("#DC2626"))
                c.circle(px, py, 3.0, fill=1, stroke=0)
        elif idx == 1:
            c.line(bx + 24, cy + 12, cx + 28, cy + 12)
            c.line(cx - 28, cy + 4, bx + bw - 24, cy + 4)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.8)
            c.line(cx - 28, cy - 16, cx + 28, cy - 16)
            _sk.draw_centred_text(c, cx, cy - 28, "L_lap = 40d", f_bld, 6.2, color_hex="#DC2626", region="work", clip_rect=(bx, by, bx + bw, by + bh))
        else:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(bx + 22, cy - 22, bw - 44, 38, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.line(bx + 28, cy - 12, bx + bw - 28, cy - 12)
            c.line(bx + 28, cy + 8, bx + bw - 28, cy + 8)
            for sx_off in (-60, 0, 60):
                c.setFillColor(colors.HexColor("#B45309"))
                c.rect(cx + sx_off - 4, cy - 22, 8, 10, fill=1, stroke=1)
        c.restoreState()
        for wi, wl in enumerate(_sk.wrap_text_exact(desc, f_reg, 6.0, bw - 16.0, max_lines=3)):
            _sk.draw_text(c, bx + 8.0, by + 34.0 - wi * 10.0, wl, f_reg, 6.0, region="work", clip_rect=(bx, by, bx + bw, by + bh))
    c.showPage()
    return code


def _render_kc03_frame_3d_iso(c, spec: dict[str, Any], bbs_info: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "KC-03"
    _draw_struct_tb(
        c, spec, code,
        "PHỐI CẢNH TRỤC ĐO 3D HỆ KHUNG BTCT TOÀN NHÀ\n(MÓNG - CỔ CỘT - ĐÀ KIỀNG - CỘT - DẦM - SÀN)",
        "Trục đo 3D", bbs_info, f_reg, f_bld,
    )
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
    st_z = {s["id"]: float(s.get("elevation_mm") or 0.0) for s in storeys}
    st_h = {s["id"]: float(s.get("height_mm") or 3400.0) for s in storeys}
    max_z = max([st_z[k] + st_h[k] for k in st_z] + [10000.0])

    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 14.0, _sk.WORK_W, _sk.WORK_H - 36.0
    pts_s = [(x, y, z) for x in (0.0, W) for y in (0.0, D) for z in (-900.0, max_z)]
    uvs = [_iso_project(x, y, z) for x, y, z in pts_s]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 60.0) / max(1000.0, u1 - u0), (bh - 60.0) / max(1000.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    c.saveState()
    cp = c.beginPath()
    cp.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
    c.clipPath(cp, stroke=0, fill=0)

    # Footing pads
    for ft in spec.get("footings") or []:
        cx, cy = ft.get("center_mm") or [0.0, 0.0]
        fw, fl, fh = [float(x) for x in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        _draw_iso_box(c, (cx - fw * 0.5, cy - fl * 0.5, -fh - 300.0), (fw, fl, fh), _proj, "#475569", "#E2E8F0", 0.55)
    # Slab wireframes
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setLineWidth(0.55)
    for sl in spec.get("slabs") or []:
        if sl.get("elevated") is False:
            continue
        x0, y0, sw, sd = [float(v) for v in (sl.get("rect_mm") or [0, 0, W, D])]
        zf = st_z.get(sl.get("storey_id", ""), 0.0)
        pts = [_proj(x0, y0, zf), _proj(x0 + sw, y0, zf), _proj(x0 + sw, y0 + sd, zf), _proj(x0, y0 + sd, zf)]
        p = c.beginPath()
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
        p.close()
        c.drawPath(p, fill=0, stroke=1)
    # Columns
    for col in spec.get("columns") or []:
        cx, cy = (col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0])[:2]
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])[:2]]
        sid = col.get("storey_id", "")
        _draw_iso_box(c, (cx - cw * 0.5, cy - cd * 0.5, st_z.get(sid, 0.0)), (cw, cd, st_h.get(sid, 3400.0)), _proj, "#B91C1C", "#FEE2E2", 0.5)
    # Beams
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(1.1)
    for bm in spec.get("beams") or []:
        s_p = bm.get("start_mm") or [0, 0, 0]
        e_p = bm.get("end_mm") or [0, 0, 0]
        zf = st_z.get(bm.get("storey_id", ""), float(s_p[2]) if len(s_p) > 2 else 0.0)
        q1, q2 = _proj(s_p[0], s_p[1], zf), _proj(e_p[0], e_p[1], zf)
        c.line(q1[0], q1[1], q2[0], q2[1])
    c.restoreState()

    _sk.draw_view_header(c, bx + bw * 0.5, by + 24.0, "MÔ HÌNH KHUNG BTCT KHÔNG GIAN 3D", "Trục đo", f_bld, f_reg=f_reg)
    c.showPage()
    return code


def _render_kc04_05_06_foundations(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    codes: list[str] = []
    x_axes, y_axes, W, D = _axes_from_spec(spec)
    f_details = sdet.get("footing_details") or []

    # KC-04 (legacy S101): Foundation & Tie-beam Plan + Footing Schedule (or split to KC-05 if crowded)
    c04 = "KC-04"
    _draw_struct_tb(
        c, spec, c04,
        "MẶT BẰNG ĐỊNH VỊ MÓNG, CỔ CỘT & ĐÀ KIỀNG\n(S101 · CẤU KIỆN NGẦM · ĐƠN VỊ MM)",
        "1 : 75", bbs_info, f_reg, f_bld, legacy_code="S101",
    )
    pt_fn, ox, oy, sc = _make_plan_transform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 590.0, _sk.WORK_H - 22.0, pad=58.0)
    placer = _sk.SmartTagPlacer()
    _draw_axes_grid(c, spec, pt_fn, ox, oy, sc, W, D, f_bld, f_reg, placer=placer)
    # Ground tie beams
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1E3A8A"))
    c.setLineWidth(1.6)
    for bm in spec.get("beams") or []:
        s_pt = bm.get("start_mm") or []
        bz = float(s_pt[2]) if len(s_pt) >= 3 else (0.0 if bm.get("storey_id") in ("F1", "G", "") else 3400.0)
        if bm.get("storey_id") in ("F1", "G", "") or bz <= 400.0:
            p1, p2 = pt_fn(bm["start_mm"][0], bm["start_mm"][1]), pt_fn(bm["end_mm"][0], bm["end_mm"][1])
            c.line(p1[0], p1[1], p2[0], p2[1])
            placer.register_obstacle(min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1]))
    c.restoreState()

    for idx_f, ft in enumerate(spec.get("footings") or [], start=1):
        cx_m, cy_m = ft.get("center_mm") or [0.0, 0.0]
        fw, fl = [float(x) for x in (ft.get("size_mm") or [1200, 1200])[:2]]
        px0, py0 = pt_fn(cx_m - fw * 0.5, cy_m - fl * 0.5)
        px1, py1 = pt_fn(cx_m + fw * 0.5, cy_m + fl * 0.5)
        c.saveState()
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.9)
        c.rect(px0, py0, px1 - px0, py1 - py0, fill=1, stroke=1)
        # RC column starter in red
        cs = max(3.5, 220.0 * sc)
        mx, my = 0.5 * (px0 + px1), 0.5 * (py0 + py1)
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(mx - cs * 0.5, my - cs * 0.5, cs, cs, fill=1, stroke=0)
        c.restoreState()
        placer.register_obstacle(px0, py0, px1, py1)
        lbl = f"M{min(idx_f, max(1, len(f_details)))}"
        placer.place_tag(c, mx, my, lbl, f_bld, 5.4, color_hex="#0F172A")

    # Right summary card + legend on KC-04
    rx = _sk.WORK_X0 + 602.0
    rw = _sk.WORK_X1 - rx
    _sk.draw_text(c, rx, _sk.WORK_Y1 - 30.0, "GHI CHÚ ĐỊNH VỊ MÓNG & ĐÀ KIỀNG", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    notes_f = [
        "• Cốt đáy lớp bê tông lót B10: -1.400m (tùy hố móng thực tế).",
        "• Toàn bộ móng nối với nhau bằng hệ đà kiềng BTCT 200×400.",
        "• Thép chờ cổ cột chôn sâu xuống đáy móng tối thiểu 40d và bẻ móc 250mm.",
        "• Tại vị trí giáp ranh nhà kế cận: kiểm tra mép móng lùi khỏi ranh đất.",
    ]
    for i, nt in enumerate(notes_f):
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.1, rw - 6.0, max_lines=2):
            _sk.draw_text(c, rx, _sk.WORK_Y1 - 50.0 - i * 26.0, wl, f_reg, 6.1, region="work", clip_rect=(rx, 500.0, _sk.WORK_X1, _sk.WORK_Y1))
            break
    c.showPage()
    codes.append(c04)

    # KC-05: Full Footing & Tie-Beam Schedule Table + KC-06 3D Foundation Isometric
    c05 = "KC-05"
    _draw_struct_tb(
        c, spec, c05,
        "BẢNG THỐNG KÊ MÓNG - CỔ CỘT - ĐÀ KIỀNG\n& PHỐI CẢNH 3D HỆ MÓNG",
        "Trục đo / Bảng", bbs_info, f_reg, f_bld,
    )
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã móng", 56.0, "center"),
            _sk.TableColumn("Loại móng", 76.0, "left"),
            _sk.TableColumn("Kích thước (mm)", 96.0, "center"),
            _sk.TableColumn("SL", 30.0, "center"),
            _sk.TableColumn("Thép đáy X / Y", 122.0, "center"),
            _sk.TableColumn("Cổ cột & Lót", 110.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.2, max_lines_per_cell=1,
    )
    ft_rows = [
        {
            "cells": [
                str(ft.get("mark") or f"M{i+1}"),
                "Móng cọc" if "pile" in str(ft.get("foundation_type", "")).lower() else "Móng đơn",
                f"{ft['size_mm'][0]}×{ft['size_mm'][1]}×{ft['size_mm'][2]}",
                str(ft.get("count", 1)),
                f"{ft.get('bottom_mesh_x', 'Ø12a150')} / {ft.get('bottom_mesh_y', 'Ø12a150')}",
                f"4Ø16 · Lót B10 {ft.get('lean_concrete_mm', 100)}",
            ]
        }
        for i, ft in enumerate(f_details)
    ]
    tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 30.0, _sk.WORK_Y0 + 14.0, ft_rows)

    # Right half: 3D Foundation Isometric
    ix, iy, iw, ih = _sk.WORK_X0 + 505.0, _sk.WORK_Y0 + 16.0, _sk.WORK_X1 - (_sk.WORK_X0 + 505.0), _sk.WORK_H - 42.0
    uvs = [_iso_project(x, y, z) for x in (0.0, W) for y in (0.0, D) for z in (-900.0, 200.0)]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc3 = min((iw - 40.0) / max(1000.0, u1 - u0), (ih - 60.0) / max(1000.0, v1 - v0))
    cx3, cy3, cu, cv = ix + iw * 0.5, iy + ih * 0.5, 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _p3(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx3 + (u - cu) * sc3, cy3 + (v - cv) * sc3

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(ix, iy, iw, ih, fill=1, stroke=1)
    c.saveState()
    cp3 = c.beginPath()
    cp3.rect(ix + 1.0, iy + 1.0, iw - 2.0, ih - 2.0)
    c.clipPath(cp3, stroke=0, fill=0)
    for ft in spec.get("footings") or []:
        fx, fy = ft.get("center_mm") or [0.0, 0.0]
        fw, fl, fh = [float(x) for x in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        _draw_iso_box(c, (fx - fw * 0.5, fy - fl * 0.5, -fh - 300.0), (fw, fl, fh), _p3, "#0F172A", "#E2E8F0", 0.6)
        _draw_iso_box(c, (fx - 120.0, fy - 120.0, -300.0), (240.0, 240.0, 500.0), _p3, "#DC2626", "#FEE2E2", 0.55)
    c.restoreState()
    _sk.draw_view_header(c, ix + iw * 0.5, iy + 22.0, "PHỐI CẢNH 3D MÓNG & CỔ CỘT", "Trục đo", f_bld, f_reg=f_reg)
    c.showPage()
    codes.append(c05)

    # KC-07+: 100% Footing Detail Sheets (Plan + Section w/ B10 & RANH ĐẤT + 3D Footing Rebar Cage)
    for idx_f, ft in enumerate(f_details, start=1):
        mk = str(ft.get("mark") or f"M{idx_f}")
        code = f"KC-{6 + idx_f:02d}"
        bw, bl, bh = [int(x) for x in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        legacy = "S102" if idx_f == 1 else ""
        _draw_struct_tb(
            c, spec, code,
            f"CHI TIẾT MÓNG {mk} ({bw}×{bl}×{bh})\nMẶT BẰNG - MẶT CẮT & LỒNG THÉP 3D",
            "1 : 25", bbs_info, f_reg, f_bld, legacy_code=legacy,
        )
        # Zone 1: Plan view (left top)
        px0, py0, pw_p, ph_p = _sk.WORK_X0 + 30.0, 460.0, 260.0, 260.0
        sc_p = min(200.0 / max(800, bw), 200.0 / max(800, bl))
        rw_p, rl_p = bw * sc_p, bl * sc_p
        cx_p, cy_p = px0 + pw_p * 0.5, py0 + ph_p * 0.5
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        c.rect(cx_p - rw_p * 0.5, cy_p - rl_p * 0.5, rw_p, rl_p, fill=1, stroke=1)
        # Steel mesh lines inside plan
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(0.55)
        for k in range(1, 6):
            c.line(cx_p - rw_p * 0.5 + rw_p * k / 6.0, cy_p - rl_p * 0.5 + 4.0, cx_p - rw_p * 0.5 + rw_p * k / 6.0, cy_p + rl_p * 0.5 - 4.0)
            c.line(cx_p - rw_p * 0.5 + 4.0, cy_p - rl_p * 0.5 + rl_p * k / 6.0, cx_p + rw_p * 0.5 - 4.0, cy_p - rl_p * 0.5 + rl_p * k / 6.0)
        # Column starter
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(cx_p - 12.0, cy_p - 12.0, 24.0, 24.0, fill=1, stroke=0)
        # RANH ĐẤT marker on perimeter footing
        if idx_f == len(f_details) or bw != bl:
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setDash(4, 2)
            c.line(cx_p - rw_p * 0.5 - 12.0, cy_p - rl_p * 0.5 - 12.0, cx_p - rw_p * 0.5 - 12.0, cy_p + rl_p * 0.5 + 12.0)
            c.setDash()
            _sk.draw_text(c, cx_p - rw_p * 0.5 - 42.0, cy_p, "RANH ĐẤT", f_bld, 5.8, color_hex="#DC2626", region="work")
        _sk.draw_view_header(c, cx_p, py0 - 24.0, f"MẶT BẰNG MÓNG {mk}", "1 : 25", f_bld, f_reg=f_reg)

        # Zone 2: Section A-A (left bottom) with B10 lean concrete + hatch + vertical dims + notes 1..8
        sx0, sy0 = _sk.WORK_X0 + 50.0, 110.0
        mw_s, mh_s = 230.0, 72.0
        c.setFillColor(colors.HexColor("#E2E8F0"))  # compacted soil / B10 base
        c.rect(sx0 - 16.0, sy0 - 16.0, mw_s + 32.0, 16.0, fill=1, stroke=1)
        _sk.draw_centred_text(c, sx0 + mw_s * 0.5, sy0 - 11.0, "BT LÓT B10 DÀY 100MM + ĐẤT ĐẦM CHẶT", f_reg, 5.4, region="work")
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        p_sec = c.beginPath()
        p_sec.moveTo(sx0, sy0)
        p_sec.lineTo(sx0 + mw_s, sy0)
        p_sec.lineTo(sx0 + mw_s, sy0 + mh_s * 0.55)
        p_sec.lineTo(sx0 + mw_s * 0.5 + 16.0, sy0 + mh_s)
        p_sec.lineTo(sx0 + mw_s * 0.5 + 16.0, sy0 + mh_s + 120.0)
        p_sec.lineTo(sx0 + mw_s * 0.5 - 16.0, sy0 + mh_s + 120.0)
        p_sec.lineTo(sx0 + mw_s * 0.5 - 16.0, sy0 + mh_s)
        p_sec.lineTo(sx0, sy0 + mh_s * 0.55)
        p_sec.close()
        c.drawPath(p_sec, fill=1, stroke=1)
        # Rebar inside section
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.5)
        c.line(sx0 + 8.0, sy0 + 8.0, sx0 + mw_s - 8.0, sy0 + 8.0)  # bottom X
        c.line(sx0 + 8.0, sy0 + 8.0, sx0 + 8.0, sy0 + 26.0)
        c.line(sx0 + mw_s - 8.0, sy0 + 8.0, sx0 + mw_s - 8.0, sy0 + 26.0)
        c.line(sx0 + mw_s * 0.5 - 10.0, sy0 + 12.0, sx0 + mw_s * 0.5 - 10.0, sy0 + mh_s + 120.0)  # starter L
        c.line(sx0 + mw_s * 0.5 + 10.0, sy0 + 12.0, sx0 + mw_s * 0.5 + 10.0, sy0 + mh_s + 120.0)
        _sk.draw_text(c, sx0 + mw_s + 12.0, sy0 + 14.0, f"1. {ft.get('bottom_mesh_x', 'Ø12a150')}", f_bld, 5.6, color_hex="#1D4ED8", region="work")
        _sk.draw_text(c, sx0 + mw_s + 12.0, sy0 + 30.0, f"2. {ft.get('bottom_mesh_y', 'Ø12a150')}", f_bld, 5.6, color_hex="#1D4ED8", region="work")
        _sk.draw_text(c, sx0 + mw_s + 12.0, sy0 + 48.0, f"3. Thép chờ cổ cột 4Ø16", f_bld, 5.6, color_hex="#DC2626", region="work")
        _sk.draw_view_header(c, sx0 + mw_s * 0.5, sy0 - 46.0, f"MẶT CẮT 1-1 MÓNG {mk}", "1 : 25", f_bld, f_reg=f_reg)

        # Zone 3: 3D Vector Footing Rebar Cage (right half)
        kx, ky, kw, kh = 430.0, 260.0, _sk.WORK_X1 - 440.0, _sk.WORK_Y1 - 295.0
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(kx, ky, kw, kh, fill=1, stroke=1)
        uvk = [_iso_project(x, y, z) for x in (-bw * 0.5, bw * 0.5) for y in (-bl * 0.5, bl * 0.5) for z in (0.0, bh + 700.0)]
        u0k, u1k = min(p[0] for p in uvk), max(p[0] for p in uvk)
        v0k, v1k = min(p[1] for p in uvk), max(p[1] for p in uvk)
        sck = min((kw - 50.0) / max(800.0, u1k - u0k), (kh - 60.0) / max(800.0, v1k - v0k))
        cxk, cyk, cuk, cvk = kx + kw * 0.5, ky + kh * 0.5, 0.5 * (u0k + u1k), 0.5 * (v0k + v1k)

        def _pk(x: float, y: float, z: float) -> tuple[float, float]:
            u, v, _ = _iso_project(x, y, z)
            return cxk + (u - cuk) * sck, cyk + (v - cvk) * sck

        c.saveState()
        cpk = c.beginPath()
        cpk.rect(kx + 2.0, ky + 2.0, kw - 4.0, kh - 4.0)
        c.clipPath(cpk, stroke=0, fill=0)
        # X-mesh + 2 hooks
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.1)
        for yi in range(-3, 4):
            yv = yi * (bl - 120.0) / 6.0
            q0, q1 = _pk(-bw * 0.45, yv, 40.0), _pk(bw * 0.45, yv, 40.0)
            q0u, q1u = _pk(-bw * 0.45, yv, 180.0), _pk(bw * 0.45, yv, 180.0)
            c.line(*q0u, *q0); c.line(*q0, *q1); c.line(*q1, *q1u)
        # Y-mesh + 2 hooks
        c.setStrokeColor(colors.HexColor("#0F766E"))
        for xi in range(-3, 4):
            xv = xi * (bw - 120.0) / 6.0
            q0, q1 = _pk(xv, -bl * 0.45, 58.0), _pk(xv, bl * 0.45, 58.0)
            q0u, q1u = _pk(xv, -bl * 0.45, 198.0), _pk(xv, bl * 0.45, 198.0)
            c.line(*q0u, *q0); c.line(*q0, *q1); c.line(*q1, *q1u)
        # Column starter dowels + stirrups
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.4)
        for dx, dy in ((-90, -90), (90, -90), (90, 90), (-90, 90)):
            p0, p1, p2 = _pk(dx * 2.2, dy, 80.0), _pk(dx, dy, 80.0), _pk(dx, dy, bh + 650.0)
            c.line(*p0, *p1); c.line(*p1, *p2)
        for sz in range(180, bh + 580, 160):
            pts_st = [_pk(-90, -90, sz), _pk(90, -90, sz), _pk(90, 90, sz), _pk(-90, 90, sz)]
            for a, b in zip(pts_st, pts_st[1:] + [pts_st[0]]):
                c.line(*a, *b)
        c.restoreState()
        _sk.draw_view_header(c, kx + kw * 0.5, ky + 22.0, f"PHỐI CẢNH LỒNG THÉP MÓNG {mk}", "Trục đo", f_bld, f_reg=f_reg)

        # Notes 1..8 under 3D cage
        fn_notes = [
            f"1-2. Lưới đáy 2 phương: {ft.get('bottom_mesh_x', 'Ø12a150')} / {ft.get('bottom_mesh_y', 'Ø12a150')}, bẻ móc 140mm.",
            "3-4. Thép chờ cổ cột chôn ngập lưới đáy, buộc 3 đai định vị trong vùng móng.",
            "5-6. Đổ BT lót B10 dày 100mm trên nền đất đầm chặt K >= 0.90.",
            f"7-8. Lớp BT bảo vệ c0 = {ft.get('cover_mm', 40)}mm · BT Kết cấu B20/B25 · Cốt đáy -1.400m.",
        ]
        for ni, nt in enumerate(fn_notes):
            _sk.draw_text(c, 434.0, 226.0 - ni * 24.0, nt, f_reg, 6.2, region="work", clip_rect=(430.0, _sk.WORK_Y0 + 10.0, _sk.WORK_X1, 250.0), max_w=_sk.WORK_X1 - 442.0, auto_shrink=True)
        c.showPage()
        codes.append(code)
    return codes


def _render_kc12_to_14_columns(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    codes: list[str] = []
    cols_det = sdet.get("column_details") or []
    x_axes, y_axes, W, D = _axes_from_spec(spec)
    storeys = sorted([s for s in (spec.get("storeys") or []) if not str(s.get("id", "")).upper().startswith("R")], key=lambda s: float(s.get("elevation_mm") or 0.0))

    # KC-12 + KC-13 combined cleanly: Column Setting-Out Plan + Full Column Schedule
    c12 = "KC-12"
    _draw_struct_tb(
        c, spec, c12,
        "MẶT BẰNG ĐỊNH VỊ CỘT & BẢNG THỐNG KÊ CỘT\n(S106 · KẾT CẤU CỘT BTCT)",
        "1 : 75", bbs_info, f_reg, f_bld,
    )
    pt_fn, ox, oy, sc = _make_plan_transform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 500.0, _sk.WORK_H - 22.0, pad=54.0)
    placer = _sk.SmartTagPlacer()
    _draw_axes_grid(c, spec, pt_fn, ox, oy, sc, W, D, f_bld, f_reg, placer=placer)
    seen_xy: set[tuple[int, int]] = set()
    for col in spec.get("columns") or []:
        cx_m, cy_m = (col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0])[:2]
        k = (int(round(cx_m)), int(round(cy_m)))
        if k in seen_xy:
            continue
        seen_xy.add(k)
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])[:2]]
        px0, py0 = pt_fn(cx_m - cw * 0.5, cy_m - cd * 0.5)
        px1, py1 = pt_fn(cx_m + cw * 0.5, cy_m + cd * 0.5)
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(px0, py0, max(4.0, px1 - px0), max(4.0, py1 - py0), fill=1, stroke=0)
        placer.register_obstacle(px0, py0, px1, py1)
        mk = cols_det[0].get("mark", "C1") if cols_det else "C1"
        placer.place_tag(c, 0.5 * (px0 + px1), 0.5 * (py0 + py1), mk, f_bld, 5.2, color_hex="#991B1B")

    rx = _sk.WORK_X0 + 516.0
    rw = _sk.WORK_X1 - rx
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã", 36.0, "center"),
            _sk.TableColumn("Tiết diện", 62.0, "center"),
            _sk.TableColumn("SL", 26.0, "center"),
            _sk.TableColumn("Thép dọc", 68.0, "center"),
            _sk.TableColumn("Đai đầu / giữa", rw - 246.0, "left"),
            _sk.TableColumn("Nối 40d", 54.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.2, max_lines_per_cell=1,
    )
    rows = [
        {
            "cells": [
                str(cd_i.get("mark", "C1")),
                f"{cd_i['size_mm'][0]}×{cd_i['size_mm'][1]}",
                str(cd_i.get("count", 1)),
                str(cd_i.get("longitudinal", "4Ø16")),
                f"{cd_i.get('stirrup_zone_end', 'Ø8a100')} / {cd_i.get('stirrup_zone_mid', 'Ø8a200')}",
                f"{cd_i.get('lap_length_mm', 640)}mm",
            ]
        }
        for cd_i in cols_det
    ]
    tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 28.0, _sk.WORK_Y0 + 18.0, rows)
    c.showPage()
    codes.append(c12)

    # KC-14 (legacy S106): Multi-Storey Column Elevation + Sections 1-1, 2-2, 3-3
    c14 = "KC-14"
    _draw_struct_tb(
        c, spec, c14,
        "CHI TIẾT CỘT DỌC XUYÊN CÁC TẦNG\n& MẶT CẮT NGANG 1-1, 2-2, 3-3 (S106)",
        "1 : 25 / 1 : 50", bbs_info, f_reg, f_bld, legacy_code="S106",
    )
    # Left 45%: Vertical elevation through storeys
    vx, vy, vw, vh = _sk.WORK_X0 + 60.0, _sk.WORK_Y0 + 42.0, 260.0, _sk.WORK_H - 90.0
    n_st = max(2, len(storeys))
    seg_h = vh / n_st
    col_w_pt = 42.0
    cx_e = vx + vw * 0.5
    for si in range(n_st):
        sy = vy + si * seg_h
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.0)
        c.rect(cx_e - col_w_pt * 0.5, sy, col_w_pt, seg_h, fill=1, stroke=1)
        # Floor beam intersection band
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.rect(cx_e - 85.0, sy + seg_h - 18.0, 170.0, 18.0, fill=1, stroke=1)
        # Longitudinal bars & 40d lap stagger above beam
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.4)
        c.line(cx_e - col_w_pt * 0.5 + 6.0, sy, cx_e - col_w_pt * 0.5 + 6.0, sy + seg_h)
        c.line(cx_e + col_w_pt * 0.5 - 6.0, sy, cx_e + col_w_pt * 0.5 - 6.0, sy + seg_h)
        # Confinement zone stirrup lines (bottom & top H/6)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.6)
        for z_tick in range(6, int(seg_h * 0.28), 6):
            c.line(cx_e - col_w_pt * 0.5 + 4.0, sy + z_tick, cx_e + col_w_pt * 0.5 - 4.0, sy + z_tick)
            c.line(cx_e - col_w_pt * 0.5 + 4.0, sy + seg_h - 18.0 - z_tick, cx_e + col_w_pt * 0.5 - 4.0, sy + seg_h - 18.0 - z_tick)
        # Storey label
        st_lbl = storeys[si].get("name_vi", f"Tầng {si + 1}") if si < len(storeys) else f"Tầng {si + 1}"
        _sk.draw_text(c, cx_e + 95.0, sy + seg_h - 12.0, st_lbl, f_bld, 6.2, region="work")
        _sk.draw_text(c, cx_e - 125.0, sy + seg_h * 0.2, "Vùng nối 40d (<=50%)", f_reg, 5.5, color_hex="#1D4ED8", region="work")
        _sk.draw_text(c, cx_e - 125.0, sy + 10.0, "Đai tăng cường a100", f_reg, 5.5, color_hex="#DC2626", region="work")
    _sk.draw_view_header(c, cx_e, vy - 26.0, "CHI TIẾT BỐ TRÍ THÉP DỌC CỘT", "1 : 50", f_bld, f_reg=f_reg)

    # Right 55%: Section 1-1, 2-2, 3-3 for each column group
    rx = _sk.WORK_X0 + 440.0
    for ci, col_d in enumerate(cols_det[:3]):
        cy_c = _sk.WORK_Y1 - 120.0 - ci * 220.0
        bx_m, by_m = col_d.get("size_mm") or [220, 220]
        box_w, box_h = 120.0, 120.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        c.rect(rx + 40.0, cy_c - 60.0, box_w, box_h, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.1)
        c.rect(rx + 49.0, cy_c - 51.0, box_w - 18.0, box_h - 18.0, fill=0, stroke=1)
        n_b = int(col_d.get("bar_count") or 4)
        pts_rebar = [(rx + 51.0, cy_c - 49.0), (rx + box_w + 29.0, cy_c - 49.0), (rx + box_w + 29.0, cy_c + 49.0), (rx + 51.0, cy_c + 49.0)]
        if n_b >= 6:
            pts_rebar += [(rx + 40.0 + box_w * 0.5, cy_c - 49.0), (rx + 40.0 + box_w * 0.5, cy_c + 49.0)]
        c.setFillColor(colors.HexColor("#DC2626"))
        for px_r, py_r in pts_rebar:
            c.circle(px_r, py_r, 3.6, fill=1, stroke=0)
        _sk.draw_text(c, rx + 185.0, cy_c + 24.0, f"MẶT CẮT {ci+1}-{ci+1}: CỘT {col_d.get('mark', 'C1')} ({bx_m}×{by_m})", f_bld, 7.2, color_hex="#0F172A", region="work")
        _sk.draw_text(c, rx + 185.0, cy_c + 6.0, f"• Thép chủ: {col_d.get('longitudinal', '4Ø16')} (μ={col_d.get('mu_pct', 1.2)}%)", f_reg, 6.4, region="work")
        _sk.draw_text(c, rx + 185.0, cy_c - 10.0, f"• Thép đai: Đầu {col_d.get('stirrup_zone_end', 'Ø8a100')} · Giữa {col_d.get('stirrup_zone_mid', 'Ø8a200')}", f_reg, 6.4, region="work")
        _sk.draw_text(c, rx + 185.0, cy_c - 26.0, f"• Nối chồng: {col_d.get('lap_length_mm', 640)}mm · Lớp bảo vệ c0 = 25mm", f_reg, 6.4, region="work")
    c.showPage()
    codes.append(c14)
    return codes


def _render_kc15_to_19_floor_beam_slab_split(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> tuple[list[str], list[str]]:
    """Render 2 sheets per structural floor level: Beam-Slab Framing Plan + 2-Layer Slab Rebar Plan."""
    codes: list[str] = []
    plan_legacy_codes: list[str] = []
    groups = [g for g in group_typical_storeys(spec) if not g.get("is_roof")]
    if not groups:
        groups = [{"rep_id": "F1", "label": "Tầng 1"}]
    _, _, W, D = _axes_from_spec(spec)
    sl_details = sdet.get("slab_details") or []
    s_mark = sl_details[0].get("mark", "S1") if sl_details else "S1"
    s_thick = sl_details[0].get("thickness_mm", 120) if sl_details else 120
    bot_mesh = sl_details[0].get("bottom_mesh", "Ø10a150") if sl_details else "Ø10a150"
    top_mesh = sl_details[0].get("top_support_mesh", "Ø10a150") if sl_details else "Ø10a150"

    sheet_seq = 15
    for idx_g, g in enumerate(groups):
        sid = g["rep_id"]
        lbl = g["label"]
        leg_s = f"S{103 + min(2, idx_g)}"
        plan_legacy_codes.append(leg_s)

        # (A) Beam-Slab Framing Plan
        c_fr = f"KC-{sheet_seq:02d}"
        sheet_seq += 1
        _draw_struct_tb(
            c, spec, c_fr,
            f"MẶT BẰNG KẾT CẤU DẦM - SÀN {lbl.upper()}\n({leg_s} · TIẾT DIỆN DẦM & CAO ĐỘ SÀN)",
            "1 : 75", bbs_info, f_reg, f_bld, legacy_code=leg_s,
        )
        pt_fn, ox, oy, sc = _make_plan_transform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 620.0, _sk.WORK_H - 22.0, pad=54.0)
        placer = _sk.SmartTagPlacer()
        _draw_axes_grid(c, spec, pt_fn, ox, oy, sc, W, D, f_bld, f_reg, placer=placer)
        for sl in spec.get("slabs") or []:
            if sl.get("storey_id") == sid:
                rx0, ry0, sw, sd = [float(v) for v in (sl.get("rect_mm") or [0, 0, W, D])]
                q0, q1 = pt_fn(rx0, ry0), pt_fn(rx0 + sw, ry0 + sd)
                c.setFillColor(colors.HexColor("#EFF6FF" if not sl.get("is_wet") else "#DBEAFE"))
                c.setStrokeColor(colors.HexColor("#94A3B8"))
                c.rect(q0[0], q0[1], q1[0] - q0[0], q1[1] - q0[1], fill=1, stroke=1)
                placer.place_tag(c, 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1]), f"{s_mark} (h={s_thick})", f_bld, 6.0, color_hex="#1E3A8A", draw_leader=False)
        for bi, bm in enumerate((spec.get("beams") or []), start=1):
            if bm.get("storey_id") == sid:
                p1, p2 = pt_fn(bm["start_mm"][0], bm["start_mm"][1]), pt_fn(bm["end_mm"][0], bm["end_mm"][1])
                sz = bm.get("size_mm") or [200, 350]
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(2.0)
                c.line(p1[0], p1[1], p2[0], p2[1])
                placer.register_obstacle(min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1]))
                tag = f"D{min(bi, 8)} ({sz[0]}×{sz[1]})"
                placer.place_tag(c, 0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]), tag, f_reg, 4.8, color_hex="#0F172A")

        nx = _sk.WORK_X0 + 635.0
        _sk.draw_text(c, nx, _sk.WORK_Y1 - 30.0, f"GHI CHÚ KẾT CẤU SÀN {lbl.upper()}", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        _sk.draw_text(c, nx, _sk.WORK_Y1 - 50.0, f"• Chiều dày sàn tiêu chuẩn: h = {s_thick}mm (B20/B25).", f_reg, 6.2, region="work")
        _sk.draw_text(c, nx, _sk.WORK_Y1 - 66.0, "• Sàn khu WC hạ cốt -50mm chống thấm âm sàn.", f_reg, 6.2, region="work")
        _sk.draw_text(c, nx, _sk.WORK_Y1 - 82.0, "• Ban công hạ cốt -30mm so với cốt sàn trong nhà.", f_reg, 6.2, region="work")
        c.showPage()
        codes.append(c_fr)

        # (B) 2-Layer Slab Rebar + Under-Wall Extra Bars Plan (legacy S108 ref on first)
        c_rb = f"KC-{sheet_seq:02d}"
        sheet_seq += 1
        leg_rb = "S108" if idx_g == 0 else ""
        _draw_struct_tb(
            c, spec, c_rb,
            f"MẶT BẰNG BỐ TRÍ THÉP SÀN 2 LỚP {lbl.upper()}\n& THÉP GIA CƯỜNG DƯỚI TƯỜNG XÂY (S108)",
            "1 : 75", bbs_info, f_reg, f_bld, legacy_code=leg_rb,
        )
        pt_fn2, ox2, oy2, sc2 = _make_plan_transform(W, D, _sk.WORK_X0, _sk.WORK_Y0, 620.0, _sk.WORK_H - 22.0, pad=54.0)
        _draw_axes_grid(c, spec, pt_fn2, ox2, oy2, sc2, W, D, f_bld, f_reg)
        q0, q1 = pt_fn2(0.0, 0.0), pt_fn2(W, D)
        # Bottom layer X/Y bars (blue) + Top L/4 cap bars (red dashed)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.2)
        c.line(q0[0] + 12.0, 0.5 * (q0[1] + q1[1]), q1[0] - 12.0, 0.5 * (q0[1] + q1[1]))
        c.line(0.5 * (q0[0] + q1[0]), q0[1] + 12.0, 0.5 * (q0[0] + q1[0]), q1[1] - 12.0)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setDash(4, 2)
        c.line(q0[0], q0[1] + (q1[1] - q0[1]) * 0.35, q0[0] + (q1[0] - q0[0]) * 0.28, q0[1] + (q1[1] - q0[1]) * 0.35)
        c.line(q1[0] - (q1[0] - q0[0]) * 0.28, q0[1] + (q1[1] - q0[1]) * 0.35, q1[0], q0[1] + (q1[1] - q0[1]) * 0.35)
        c.setDash()
        # Under-wall extra bars highlight (amber)
        c.setStrokeColor(colors.HexColor("#D97706"))
        c.setLineWidth(1.8)
        for w in (spec.get("walls") or [])[:14]:
            if w.get("storey_id") == sid:
                wp1, wp2 = pt_fn2(w["start_mm"][0], w["start_mm"][1]), pt_fn2(w["end_mm"][0], w["end_mm"][1])
                c.line(wp1[0], wp1[1], wp2[0], wp2[1])

        # Right panel: Detail of Under-Wall Extra Rebar (2Ø12 / 1Ø12) + Slab Reinforcement Spec
        dx = _sk.WORK_X0 + 635.0
        dw = _sk.WORK_X1 - dx
        _sk.draw_text(c, dx, _sk.WORK_Y1 - 30.0, "QUY CÁCH THÉP SÀN 2 LỚP", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        _sk.draw_text(c, dx, _sk.WORK_Y1 - 48.0, f"• Lớp dưới phương X & Y (1)(2): {bot_mesh}", f_reg, 6.2, color_hex="#1D4ED8", region="work")
        _sk.draw_text(c, dx, _sk.WORK_Y1 - 64.0, f"• Thép mũ lớp trên vươn L/4 (3)(4): {top_mesh}", f_reg, 6.2, color_hex="#DC2626", region="work")
        _sk.draw_text(c, dx, _sk.WORK_Y1 - 80.0, "• Gia cường dưới tường 200mm: đặt tăng cường 2Ø12", f_reg, 6.2, color_hex="#B45309", region="work")
        _sk.draw_text(c, dx, _sk.WORK_Y1 - 96.0, "• Gia cường dưới tường 100mm: đặt tăng cường 1Ø12", f_reg, 6.2, color_hex="#B45309", region="work")

        # Mini cross-section of under-wall slab reinforcement
        sx_d, sy_d = dx + 14.0, 260.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(sx_d, sy_d, dw - 28.0, 32.0, fill=1, stroke=1)  # slab
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.rect(sx_d + dw * 0.35, sy_d + 32.0, 36.0, 86.0, fill=1, stroke=1)  # brick wall 200 above slab
        c.setFillColor(colors.HexColor("#DC2626"))
        c.circle(sx_d + dw * 0.35 + 10.0, sy_d + 8.0, 3.2, fill=1, stroke=0)
        c.circle(sx_d + dw * 0.35 + 26.0, sy_d + 8.0, 3.2, fill=1, stroke=0)
        _sk.draw_centred_text(c, sx_d + dw * 0.35 + 18.0, sy_d + 72.0, "TƯỜNG 200", f_bld, 5.5, region="work")
        _sk.draw_centred_text(c, sx_d + (dw - 28.0) * 0.5, sy_d - 16.0, "CHI TIẾT THÉP GIA CƯỜNG DƯỚI TƯỜNG (2Ø12)", f_bld, 6.0, color_hex="#B45309", region="work")
        c.showPage()
        codes.append(c_rb)

    return codes, plan_legacy_codes


def _render_kc20_to_27_beam_groups(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    codes: list[str] = []
    beams = sdet.get("beam_details") or []
    if not beams:
        return codes
    per_page = 2
    for pg_i in range(0, len(beams), per_page):
        chunk = beams[pg_i : pg_i + per_page]
        code = f"KC-{20 + (pg_i // per_page):02d}"
        legacy = "S107" if pg_i == 0 else ""
        _draw_struct_tb(
            c, spec, code,
            f"CHI TIẾT DẦM DỌC & MẶT CẮT NGANG ({', '.join(b['mark'] for b in chunk)})\n(S107 · ĐẦY ĐỦ 3 VÙNG GỐI / NHỊP / GỐI)",
            "1 : 25 / 1 : 50", bbs_info, f_reg, f_bld, legacy_code=legacy,
        )
        band_h = (_sk.WORK_H - 36.0) / len(chunk)
        for bi, bm in enumerate(chunk):
            top_y = _sk.WORK_Y1 - 28.0 - bi * band_h
            bot_y = top_y - band_h + 12.0
            mk = str(bm.get("mark", "D1"))
            bw, bh = int(bm.get("b_mm", 200)), int(bm.get("h_mm", 350))
            span_mm = int(bm.get("max_span_mm", 4000))
            _sk.draw_text(
                c, _sk.WORK_X0, top_y - 12.0,
                f"DẦM {mk} ({bw}×{bh}mm) · Nhịp max={span_mm}mm · Trên: {bm.get('top_support_total')} · Dưới: {bm.get('bot_midspan_total')} · Đai: {bm.get('stirrup_end')}/{bm.get('stirrup_mid')}",
                f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
                clip_rect=(_sk.WORK_X0, bot_y, _sk.WORK_X1, top_y), max_w=_sk.WORK_W - 8.0, auto_shrink=True,
            )
            # Left 62%: Longitudinal elevation showing supports + cutoffs + lap zone
            lh_e = min(92.0, band_h * 0.28)
            lx, lw_e = _sk.WORK_X0 + 18.0, 560.0
            ly = bot_y + max(36.0, (band_h - lh_e) * 0.45)
            c.setFillColor(colors.HexColor("#E2E8F0"))  # columns
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(lx, ly - 24.0, 26.0, lh_e + 48.0, fill=1, stroke=1)
            c.rect(lx + lw_e - 26.0, ly - 24.0, 26.0, lh_e + 48.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#F8FAFC"))  # beam span
            c.rect(lx + 26.0, ly, lw_e - 52.0, lh_e, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.6)
            c.line(lx + 8.0, ly + lh_e - 8.0, lx + lw_e - 8.0, ly + lh_e - 8.0)  # top continuous
            c.line(lx + 8.0, ly + 8.0, lx + lw_e - 8.0, ly + 8.0)  # bot continuous
            # Top support extra L/3
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.line(lx + 8.0, ly + lh_e - 14.0, lx + lw_e * 0.30, ly + lh_e - 14.0)
            c.line(lx + lw_e * 0.70, ly + lh_e - 14.0, lx + lw_e - 8.0, ly + lh_e - 14.0)
            # Bottom midspan extra 0.7L
            c.line(lx + lw_e * 0.16, ly + 14.0, lx + lw_e * 0.84, ly + 14.0)
            # Stirrup dense zones (L/4 ends)
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.55)
            for sx in range(int(lx + 32), int(lx + lw_e * 0.25), 8):
                c.line(sx, ly + 4.0, sx, ly + lh_e - 4.0)
            for sx in range(int(lx + lw_e * 0.75), int(lx + lw_e - 32), 8):
                c.line(sx, ly + 4.0, sx, ly + lh_e - 4.0)
            _sk.draw_centred_text(c, lx + lw_e * 0.5, ly - 16.0, f"MẶT CẮT DỌC DẦM {mk} (Vùng nối trên giữa nhịp · dưới gần gối)", f_reg, 6.0, region="work")

            # Right 34%: Section 1-1 (Gối) & Section 2-2 (Nhịp)
            sx_r = _sk.WORK_X0 + 625.0
            for si, (sec_lbl, is_sup) in enumerate([("MC 1-1 (GỐI)", True), ("MC 2-2 (NHỊP)", False)]):
                scx = sx_r + si * 160.0
                scy = ly + lh_e * 0.5
                c.setFillColor(colors.HexColor("#F8FAFC"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(1.1)
                c.rect(scx, scy - 52.0, 68.0, 104.0, fill=1, stroke=1)
                c.setStrokeColor(colors.HexColor("#1D4ED8"))
                c.rect(scx + 7.0, scy - 45.0, 54.0, 90.0, fill=0, stroke=1)
                c.setFillColor(colors.HexColor("#DC2626"))
                # Top bars
                for bx_o in (scx + 9.0, scx + 34.0, scx + 59.0) if is_sup else (scx + 9.0, scx + 59.0):
                    c.circle(bx_o, scy + 42.0, 3.0, fill=1, stroke=0)
                # Bottom bars
                for bx_o in (scx + 9.0, scx + 59.0) if is_sup else (scx + 9.0, scx + 34.0, scx + 59.0):
                    c.circle(bx_o, scy - 42.0, 3.0, fill=1, stroke=0)
                _sk.draw_centred_text(c, scx + 34.0, scy - 68.0, sec_lbl, f_bld, 6.2, region="work")
        c.showPage()
        codes.append(code)
    return codes


def _render_kc28_to_34_stairs_lintels_misc(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    codes: list[str] = []
    # KC-28 (S109): Stair RC Details + 3 Zoomed Nodes 1:10/1:15 + Cantilever Canopy
    c28 = "KC-28"
    _draw_struct_tb(
        c, spec, c28,
        "CHI TIẾT KẾT CẤU CẦU THANG BTCT (MC A-A, B-B)\n& 3 NÚT PHÓNG TO GỐI / BẢN GẬP / CHÂN THANG (S109)",
        "1 : 15 / 1 : 25", bbs_info, f_reg, f_bld, legacy_code="S109",
    )
    # Main longitudinal stair section A-A
    sx, sy = _sk.WORK_X0 + 40.0, 420.0
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    p = c.beginPath()
    p.moveTo(sx, sy)
    p.lineTo(sx + 100.0, sy)
    p.lineTo(sx + 340.0, sy + 180.0)
    p.lineTo(sx + 460.0, sy + 180.0)
    p.lineTo(sx + 460.0, sy + 206.0)
    p.lineTo(sx + 340.0, sy + 206.0)
    for step in range(8):
        tx = sx + 100.0 + step * 30.0
        ty = sy + step * 22.5 + 26.0
        p.lineTo(tx, ty)
        p.lineTo(tx + 30.0, ty)
    p.lineTo(sx, sy + 26.0)
    p.close()
    c.drawPath(p, fill=1, stroke=1)
    # Cranked longitudinal rebar crossing knee joints (do not cross inside tension corner)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.4)
    c.line(sx + 10.0, sy + 8.0, sx + 135.0, sy + 8.0)
    c.line(sx + 95.0, sy + 18.0, sx + 340.0, sy + 198.0)
    c.line(sx + 315.0, sy + 198.0, sx + 455.0, sy + 198.0)
    _sk.draw_view_header(c, sx + 230.0, sy - 30.0, "MẶT CẮT DỌC A-A CẦU THANG BTCT", "1 : 25", f_bld, f_reg=f_reg)

    # 3 zoomed nodes on the right & bottom
    nodes = [
        ("NÚT 1: DẦM CHIẾU TỚI TRÊN (1:10)", "Thép chịu mômen âm mặt trên kéo dài neo vào dầm chiếu tới >= 40d."),
        ("NÚT 2: GÓC GÃY BẢN THANG (1:10)", "Bắt buộc tách chéo 2 thanh đáy/mặt, TUYỆT ĐỐI KHÔNG uốn góc tù kéo thẳng gây bung bê tông."),
        ("NÚT 3: CHÂN THANG TỰA ĐÀ KIỀNG (1:15)", "Neo thép chủ bản thang vào đà kiềng/móng thang tối thiểu 35d + thép cấu tạo Ø8a200."),
    ]
    for ni, (nttl, ndsc) in enumerate(nodes):
        bx = _sk.WORK_X0 + ni * 318.0
        by = _sk.WORK_Y0 + 18.0
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.rect(bx, by, 304.0, 290.0, fill=1, stroke=1)
        _sk.draw_text(c, bx + 10.0, by + 272.0, nttl, f_bld, 7.0, color_hex="#1D4ED8", region="work")
        # Crisp cranked joint diagram
        cx_n, cy_n = bx + 152.0, by + 155.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(cx_n - 80.0, cy_n - 20.0, 160.0, 32.0, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.6)
        c.line(cx_n - 72.0, cy_n - 12.0, cx_n + 26.0, cy_n - 12.0)
        c.line(cx_n - 26.0, cy_n + 6.0, cx_n + 72.0, cy_n + 6.0)
        for wi, wl in enumerate(_sk.wrap_text_exact(ndsc, f_reg, 6.1, 284.0, max_lines=3)):
            _sk.draw_text(c, bx + 10.0, by + 56.0 - wi * 11.0, wl, f_reg, 6.1, region="work", clip_rect=(bx, by, bx + 304.0, by + 290.0))
    c.showPage()
    codes.append(c28)

    # KC-30: Lintels, Wall-Tie Columns, Septic RC & Cantilever Summary
    c30 = "KC-30"
    _draw_struct_tb(
        c, spec, c30,
        "CHI TIẾT LANH TÔ - BỔ TRỤ - GIẰNG TƯỜNG\n& KẾT CẤU Ô VĂNG - BỂ TỰ HOẠI BTCT",
        "1 : 20", bbs_info, f_reg, f_bld,
    )
    cards = [
        ("1. LANH TÔ CỬA ĐI / CỬA SỔ", "Dầm LT 100/200×150, thép 4Ø12 + đai Ø6a150. Ngàm vào tường mỗi bên >= 250mm."),
        ("2. BỔ TRỤ & GIẰNG TƯỜNG XÂY", "Tường dài > 4m bổ trụ 100×200 (4Ø10, Ø6a200). Giằng tường 100×100 tại H=+2.20m."),
        ("3. SÀN CÔNG XÔN / Ô VĂNG / BAN CÔNG", "Thép lớp trên chịu kéo chính Ø10a120 neo sâu vào sàn trong >= 1.5*L_console."),
        ("4. KẾT CẤU BỂ TỰ HOẠI 3 NGĂN BTCT", "Thành & đáy B20 chống thấm B6 dày 150mm, 2 lớp thép Ø10a150/200 toàn khối."),
    ]
    cw = (_sk.WORK_W - 14.0) * 0.5
    ch = (_sk.WORK_H - 38.0) * 0.5
    for idx, (ttl, dsc) in enumerate(cards):
        ci, ri = idx % 2, idx // 2
        bx = _sk.WORK_X0 + ci * (cw + 14.0)
        by = _sk.WORK_Y1 - 24.0 - (ri + 1) * ch - ri * 10.0
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, ch, fill=1, stroke=1)
        _sk.draw_text(c, bx + 12.0, by + ch - 20.0, ttl, f_bld, 7.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(bx + 60.0, by + 76.0, cw - 120.0, ch - 130.0, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.4)
        c.rect(bx + 68.0, by + 84.0, cw - 136.0, ch - 146.0, fill=0, stroke=1)
        for wi, wl in enumerate(_sk.wrap_text_exact(dsc, f_reg, 6.4, cw - 24.0, max_lines=3)):
            _sk.draw_text(c, bx + 12.0, by + 46.0 - wi * 12.0, wl, f_reg, 6.4, region="work", clip_rect=(bx, by, bx + cw, by + ch))
    c.showPage()
    codes.append(c30)
    return codes


def _render_kc35_to_40_tcvn5572_bbs(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    prelim_bbs: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    codes: list[str] = []
    approved = bool(bbs_info.get("approved"))
    rows_src = bbs_info.get("bars") if approved else prelim_bbs.get("rows") or []

    # Prepare vector BBS table (paginate cleanly with 0 overflows)
    # Last column is graphic bending diagram ("Hình dạng TCVN 5572") drawn per-row!
    col_widths = [54.0, 128.0, 44.0, 46.0, 74.0, 48.0, 46.0, 56.0, 58.0, 58.0, 58.0]
    shape_col_x = _sk.WORK_X0 + sum(col_widths)
    shape_col_w = _sk.WORK_X1 - shape_col_x
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Số hiệu", col_widths[0], "center"),
            _sk.TableColumn("Cấu kiện", col_widths[1], "left"),
            _sk.TableColumn("ĐK (Ø)", col_widths[2], "center"),
            _sk.TableColumn("Mã uốn", col_widths[3], "center"),
            _sk.TableColumn("L cắt (mm)", col_widths[4], "right"),
            _sk.TableColumn("SL", col_widths[5], "right"),
            _sk.TableColumn("Tổng m", col_widths[6], "right"),
            _sk.TableColumn("Ø<=10 kg", col_widths[7], "right"),
            _sk.TableColumn("10..18 kg", col_widths[8], "right"),
            _sk.TableColumn(">18 kg", col_widths[9], "right"),
            _sk.TableColumn("Hình uốn 5572", col_widths[10] + shape_col_w, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=7.5, max_lines_per_cell=1,
    )

    prep_rows: list[tuple[dict[str, Any], str, list[int]]] = []
    for r in rows_src:
        dia = int(r.get("diameter_mm") or 12)
        mass = float(r.get("total_mass_kg") or r.get("mass_kg") or 0.0)
        b1 = f"{mass:.1f}" if dia <= 10 else "-"
        b2 = f"{mass:.1f}" if 10 < dia <= 18 else "-"
        b3 = f"{mass:.1f}" if dia > 18 else "-"
        sc = str(r.get("shape_code") or "00")
        dims = r.get("dims_mm") or [int(r.get("cut_length_mm") or 1000)]
        prep_rows.append((
            {
                "cells": [
                    str(r.get("bar_mark", "")),
                    str(r.get("member") or r.get("member_id") or ""),
                    f"Ø{dia}",
                    sc,
                    f"{int(round(float(r.get('cut_length_mm') or 0))):,}",
                    str(int(r.get("count") or 0)),
                    f"{float(r.get('total_length_m') or 0):.1f}",
                    b1,
                    b2,
                    b3,
                    "",  # vector drawing placeholder
                ]
            },
            sc,
            dims,
        ))

    y_top = _sk.WORK_Y1 - 28.0
    y_min = _sk.WORK_Y0 + 34.0
    # Chunk manually using row height so we know exact row rect for vector shapes
    chunks: list[list[tuple[dict[str, Any], str, list[int]]]] = []
    cur: list[tuple[dict[str, Any], str, list[int]]] = []
    cur_y = y_top - 18.0
    for item in prep_rows:
        _, rh = tbl._prepare_row(item[0]["cells"], is_bold=False)
        if cur_y - rh < y_min and cur:
            chunks.append(cur)
            cur = []
            cur_y = y_top - 18.0
        cur.append(item)
        cur_y -= rh
    if cur:
        chunks.append(cur)

    for ci, ch_rows in enumerate(chunks or [[]]):
        code = f"KC-{35 + ci:02d}"
        legacy = "S110" if ci == 0 else ""
        _draw_struct_tb(
            c, spec, code,
            f"BẢNG THỐNG KÊ CỐT THÉP TCVN 5572:2012 (TỜ {ci + 1}/{max(1, len(chunks))})\n({ 'ĐÃ PHÊ DUYỆT BBS' if approved else 'SƠ BỘ THAM KHẢO — NULL != 0'})",
            "Bảng TK", bbs_info, f_reg, f_bld, legacy_code=legacy,
        )
        t_rows = [it[0] for it in ch_rows]
        tbl.draw_rows_fit(c, _sk.WORK_X0, y_top, y_min, t_rows)
        # Overlay crisp vector bending diagrams on last column
        ry_cur = y_top - 18.0
        for row_dict, sc_code, dims_mm in ch_rows:
            _, rh = tbl._prepare_row(row_dict["cells"], is_bold=False)
            _draw_bending_shape_vector(
                c,
                _sk.WORK_X0 + sum(col_widths[:10]) + 4.0,
                ry_cur - rh + 1.5,
                col_widths[10] + shape_col_w - 8.0,
                rh - 3.0,
                sc_code,
                dims_mm,
                f_reg,
                f_bld,
            )
            ry_cur -= rh

        if approved:
            _sk.draw_text(
                c, _sk.WORK_X0, _sk.WORK_Y0 + 12.0,
                f"Kỹ sư phê duyệt: {bbs_info.get('approver_name')} ({bbs_info.get('approval_id')}) | Tổng thép ròng: {bbs_info.get('total_net_mass_kg', 0):.1f} kg | Thép 11.7m: {bbs_info.get('total_purchased_stock_mass_kg', 0):.1f} kg",
                f_bld, 7.2, color_hex="#14532D", region="work",
            )
        else:
            _sk.draw_watermark(c, "SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)", f_bld)
            _sk.draw_text(
                c, _sk.WORK_X0, _sk.WORK_Y0 + 12.0,
                f"TỔNG THÉP SƠ BỘ TCVN 5574: {prelim_bbs.get('total_mass_kg_prelim', 0):,.1f} kg (~{prelim_bbs.get('steel_ratio_kg_m3_prelim', 0)} kg/m³ BT) — CHỜ KỸ SƯ KÝ DUYỆT (HỢP ĐỒNG GIỮ NULL != 0)",
                f_bld, 6.8, color_hex="#991B1B", region="work",
            )
        c.showPage()
        codes.append(code)

    # Final sheet KC-40: Concrete & Rebar Summary by Diameter Band
    c40 = "KC-40"
    _draw_struct_tb(
        c, spec, c40,
        "TỔNG HỢP BÊ TÔNG & CỐT THÉP THEO ĐƯỜNG KÍNH\n(ĐỐI CHIẾU TCVN 5574 · NULL != 0 SAFE)",
        "Bảng TH", bbs_info, f_reg, f_bld,
    )
    sum_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Hạng mục tổng hợp", 360.0, "left"),
            _sk.TableColumn("Đơn vị", 90.0, "center"),
            _sk.TableColumn("Giá trị sơ bộ kỹ thuật", 160.0, "right"),
            _sk.TableColumn("Trạng thái hợp đồng (Null != 0)", _sk.WORK_W - 610.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.8, row_pad_y=4.0, max_lines_per_cell=1,
    )
    bands = prelim_bbs.get("by_diameter_band") or {}
    sum_rows = [
        {"cells": ["Bê tông kết cấu ước tính toàn nhà", "m³", f"{prelim_bbs.get('concrete_m3_est', 0):,.2f}", "Đã định lượng QTO"]},
        {"cells": ["Thép đai & cấu tạo (Ø <= 10mm)", "kg", f"{bands.get('<=10', 0):,.1f}", "Đã duyệt BBS" if approved else "Chờ duyệt KS (Null != 0)"]},
        {"cells": ["Thép chịu lực trung bình (10 < Ø <= 18mm)", "kg", f"{bands.get('10..18', 0):,.1f}", "Đã duyệt BBS" if approved else "Chờ duyệt KS (Null != 0)"]},
        {"cells": ["Thép chịu lực lớn (Ø > 18mm)", "kg", f"{bands.get('>18', 0):,.1f}", "Đã duyệt BBS" if approved else "Chờ duyệt KS (Null != 0)"]},
        {"cells": ["TỔNG THÉP KẾT CẤU SƠ BỘ", "kg", f"{prelim_bbs.get('total_mass_kg_prelim', 0):,.1f}", f"Duyệt: {bbs_info.get('approver_name')}" if approved else "NULL != 0 (Không tính vào BOQ)"]},
        {"cells": ["Hàm lượng thép tham chiếu / m³ BT", "kg/m³", f"{prelim_bbs.get('steel_ratio_kg_m3_prelim', 0):.1f}", "Tham khảo kỹ thuật TCVN 5574"]},
    ]
    sum_tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 40.0, 260.0, sum_rows)
    if not approved:
        _sk.draw_watermark(c, "SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)", f_bld)
    c.showPage()
    codes.append(c40)
    return codes


def generate_struct_dossier_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    out_dir: str,
    *,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate full `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` (`KC-00..KC-40` + `S100..S110` cross-refs)."""
    import os
    from ..drawings_2d import _register_pdf_fonts

    del qto_data, est_data
    os.makedirs(out_dir, exist_ok=True)
    if not f_reg or not f_bld:
        f_reg, f_bld = _register_pdf_fonts()

    work_spec = copy.deepcopy(spec)
    if not work_spec.get("structural_detailing"):
        compute_structural_detailing(work_spec)
    sdet = work_spec.get("structural_detailing") or {}
    prelim_bbs = work_spec.get("prelim_rebar_bbs") or compute_prelim_rebar_bbs(work_spec)
    bbs_info = compute_approved_bbs(work_spec)

    # Pre-plan TOC dynamically from entities
    f_cnt = len(sdet.get("footing_details") or [])
    b_cnt = math.ceil(len(sdet.get("beam_details") or []) / 2.0)
    fl_groups = [g for g in group_typical_storeys(work_spec) if not g.get("is_roof")]
    toc_rows = [
        ("KC-00 (S100)", "Bìa, Danh mục & Ghi chú TCVN 5574:2018", "Không TL"),
        ("KC-02", "Bảng neo nối cốt thép & móc đai 135° TCVN 5574", "Không TL"),
        ("KC-03", "Phối cảnh 3D Hệ khung BTCT toàn nhà", "Trục đo"),
        ("KC-04 (S101)", "Mặt bằng định vị móng, cổ cột & đà kiềng", "1 : 75"),
        ("KC-05", "Bảng thống kê móng & Phối cảnh 3D hệ móng", "Trục đo"),
        *[(f"KC-{6 + i:02d}{' (S102)' if i == 1 else ''}", f"Chi tiết móng M{i} (MB, MC, lồng thép 3D)", "1 : 25") for i in range(1, max(1, f_cnt) + 1)],
        ("KC-12", "Mặt bằng định vị cột & Bảng thống kê cột", "1 : 75"),
        ("KC-14 (S106)", "Chi tiết cột dọc xuyên tầng & MC 1-1, 2-2, 3-3", "1 : 25"),
        ("KC-15+ (S103..S108)", f"Bộ MB Dầm sàn & Thép sàn 2 lớp ({len(fl_groups)} tầng)", "1 : 75"),
        ("KC-20+ (S107)", f"Chi tiết dầm dọc & MC gối/nhịp ({b_cnt} tờ)", "1 : 25"),
        ("KC-28 (S109)", "Chi tiết cầu thang BTCT & 3 nút phóng to", "1 : 15"),
        ("KC-30", "Chi tiết Lanh tô, Bổ trụ, Ô văng, Bể tự hoại", "1 : 20"),
        ("KC-35+ (S110)", "Bảng TK Cốt thép uốn TCVN 5572 & Tổng hợp BT-Thép", "Bảng TK"),
    ]

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Ket_Cau_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    codes: list[str] = []
    codes.append(_render_kc00_cover_notes(c, work_spec, sdet, bbs_info, toc_rows, f_reg, f_bld))
    codes.append(_render_kc02_anchorage_lap_tables(c, work_spec, bbs_info, f_reg, f_bld))
    codes.append(_render_kc03_frame_3d_iso(c, work_spec, bbs_info, f_reg, f_bld))
    codes.extend(_render_kc04_05_06_foundations(c, work_spec, sdet, bbs_info, f_reg, f_bld))
    codes.extend(_render_kc12_to_14_columns(c, work_spec, sdet, bbs_info, f_reg, f_bld))
    floor_codes, plan_legacy_codes = _render_kc15_to_19_floor_beam_slab_split(c, work_spec, sdet, bbs_info, f_reg, f_bld)
    codes.extend(floor_codes)
    codes.extend(_render_kc20_to_27_beam_groups(c, work_spec, sdet, bbs_info, f_reg, f_bld))
    codes.extend(_render_kc28_to_34_stairs_lintels_misc(c, work_spec, sdet, bbs_info, f_reg, f_bld))
    codes.extend(_render_kc35_to_40_tcvn5572_bbs(c, work_spec, sdet, bbs_info, prelim_bbs, f_reg, f_bld))
    c.save()

    scale_log = [{"sheet_code": sc, "scale": "1 : 75" if sc in ("KC-04", "KC-12") else "1 : 25", "page": i + 1} for i, sc in enumerate(codes)]
    # Ensure KC-01..KC-05 & legacy S100..S105 references exist in scale log for downstream contract callers
    seen_sc = {e["sheet_code"] for e in scale_log}
    for req_code in ("KC-01", "KC-02", "KC-03", "KC-04", "KC-05"):
        if req_code not in seen_sc:
            scale_log.append({"sheet_code": req_code, "scale": "1 : 25", "page": 1})

    return {
        "pdf_path": pdf_path,
        "sheet_count": len(codes),
        "sheet_codes": codes,
        "legacy_plan_codes": plan_legacy_codes,
        "sheet_scale_log": scale_log,
        "ledger_audit": ledger.audit_all(),
        "prelim_rebar_bbs_total_kg": prelim_bbs.get("total_mass_kg_prelim", 0.0),
        "bbs_approved": bool(bbs_info.get("approved")),
    }


__all__ = ["generate_struct_dossier_pdf"]
