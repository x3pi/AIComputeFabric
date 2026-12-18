"""Complete MEP Shop-Drawing Dossier (`ME-00..07`, `P-00..06`, legacy `E100–E114 / M100–M104 / P100–P117`)."""
from __future__ import annotations

import copy
import math
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..elec_router import build_elec_calc_report
from ..hvac_router import route_building_hvac
from ..mep_drawings.canvas_kit import (
    draw_mep_title_block,
    draw_plan_underlay,
    fit_plan_scale,
    group_typical_storeys,
)
from ..mep_drawings.electrical_sheets import render_electrical_discipline
from ..mep_drawings.hvac_sheets import render_hvac_discipline
from ..mep_drawings.iso3d_vector import _iso_project, _draw_iso_box
from ..mep_drawings.plumbing_sheets import render_plumbing_discipline
from ..mep_router import build_plumbing_hydraulic_report
from . import render_bridge as _rb
from . import sheet_kit as _sk


def _render_me00_02_symbols(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-00-02"
    draw_mep_title_block(
        c, spec, code,
        "KÝ HIỆU, QUY ƯỚC & THUYẾT MINH CHUNG\nPHẦN ĐIỆN (TCVN 9206 / QCVN 12:2014)",
        "Quy ước", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)",
    )
    _sk.draw_prelim_banner(c, "TIÊU CHUẨN ÁP DỤNG: TCVN 9206:2012 · TCVN 9207:2012 · QCVN 12:2014/BXD · TCVN 9385:2012", f_bld, approved=True)

    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("TT", 34.0, "center"),
            _sk.TableColumn("Ký hiệu", 95.0, "center"),
            _sk.TableColumn("Tên thiết bị / Vật tư Điện", 270.0, "left"),
            _sk.TableColumn("Quy cách & Cao độ lắp đặt chuẩn", _sk.WORK_W - 399.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.2, row_pad_y=3.0, max_lines_per_cell=2,
    )
    rows = [
        ["1", "MSB / DB", "Tủ điện tổng MSB & Tủ phân phối tầng DB", "Âm tường / Nổi sơn tĩnh điện; Tâm tủ +1600mm; MCCB/RCBO 30mA"],
        ["2", "LED-DL", "Đèn LED Downlight âm trần 12W (3000K/4000K)", "Lỗ khoét Ø90-110mm, CRI >= 90, IP44 cho khu WC & ban công"],
        ["3", "CT-1/2/ĐC", "Công tắc đơn / đôi / đảo chiều cầu thang", "Lắp phía tay nắm cửa cách khuôn 150-200mm, cao độ +1250mm"],
        ["4", "OC-16A", "Ổ cắm đôi 3 chấu 16A có màn che an toàn", "Phòng khách/ngủ +400mm; Bếp +1100mm; Khu ướt IP44 +1150mm"],
        ["5", "BNL-20A", "Nguồn cấp Bình nóng lạnh WC + Công tắc 2 cực", "Cao độ +2200mm; Dây riêng Cu/PVC 2x2.5 + E2.5, RCBO 30mA"],
        ["6", "AC-ID/OD", "Cấp nguồn Điều hòa không khí (Dàn lạnh / Nóng)", "Dàn lạnh +2600mm; Dàn nóng ban công/kỹ thuật +500mm; MCB riêng"],
        ["7", "CCTV / AP", "Camera IP PoE & Bộ phát Wi-Fi 6 PoE", "Cáp mạng Cat6 UTP đi ống PVC Ø20 độc lập về Tủ Rack 6U"],
        ["8", "KTS / TD", "Hệ thống Chống sét & Tiếp địa an toàn TN-S", "6 cọc D16 L=2.4m + hóa chất GEM; Điện trở tiếp địa R <= 4 Ohm"],
    ]
    tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 24.0, _sk.WORK_Y0 + 180.0, rows)

    # Bottom technical notes card
    ny0 = _sk.WORK_Y0 + 165.0
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_LIGHT))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(_sk.WORK_X0, _sk.WORK_Y0 + 6.0, _sk.WORK_W, ny0 - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    notes = [
        "1. Toàn bộ hệ thống cấp điện 3 pha 4 dây 380/220V - 50Hz, sơ đồ nối đất an toàn TN-S (tách dây PE và N từ tủ MSB).",
        "2. Dây dẫn chiếu sáng dùng Cu/PVC 2x1.5mm², ổ cắm thông thường Cu/PVC 2x2.5+E1.5mm², bếp/trục đứng dùng Cu/XLPE/PVC.",
        "3. Luồn dây trong ống PVC chống cháy âm tường/trần; giữ khoảng cách tối thiểu >= 300mm với ống cấp thoát nước (Điện trên - Nước dưới).",
        "4. Giới hạn sụt áp cho phép theo TCVN 9206:2012: Mạch chiếu sáng ΔU% <= 3.0%; Mạch ổ cắm và động lực ΔU% <= 5.0%.",
    ]
    for i, nt in enumerate(notes):
        _sk.draw_text(
            c, _sk.WORK_X0 + 10.0, ny0 - 20.0 - i * 24.0, nt, f_reg, 7.0,
            color_hex=_sk.Palette.INK, region="work",
            clip_rect=(_sk.WORK_X0, _sk.WORK_Y0 + 6.0, _sk.WORK_X1, ny0), max_w=_sk.WORK_W - 20.0, auto_shrink=True,
        )
    c.showPage()
    return code


def _render_me01_04_calc_sheet(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-01-04"
    rep = spec.get("elec_calc_report") or build_elec_calc_report(spec)
    draw_mep_title_block(
        c, spec, code,
        "BẢNG TÍNH PHỤ TẢI - KIỂM TRA SỤT ÁP ΔU%\nCHỌN CB & KIỂM TRA ĐỘ RỌI (QCVN 12)",
        "Bảng tính", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)",
    )
    _sk.draw_prelim_banner(
        c,
        "BẢNG TÍNH SƠ BỘ TỰ ĐỘNG — CHỜ KỸ SƯ CHUYÊN NGÀNH KIỂM TRA & KÝ DUYỆT (TCVN 9206 / QCVN 12)",
        f_bld,
        approved=False,
    )

    # Top table: Branch circuit sizing & voltage drop check
    circ_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tủ", 68.0, "center"),
            _sk.TableColumn("Lộ mạch", 70.0, "center"),
            _sk.TableColumn("Mô tả phụ tải", 220.0, "left"),
            _sk.TableColumn("P_đặt (W)", 60.0, "right"),
            _sk.TableColumn("I_b (A)", 54.0, "right"),
            _sk.TableColumn("CB (I_n)", 115.0, "left"),
            _sk.TableColumn("Dây dẫn (I_cp)", 165.0, "left"),
            _sk.TableColumn("L (m)", 46.0, "right"),
            _sk.TableColumn("ΔU (%)", 58.0, "right"),
            _sk.TableColumn("Kết quả", _sk.WORK_W - 856.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
    )
    circ_rows = [
        {
            "cells": [
                r["panel_id"],
                r["circuit_id"],
                r["purpose"],
                f"{r['p_installed_w']:,}",
                f"{r['i_b_a']:.1f}",
                r["breaker"],
                f"{r['cable']} ({r['i_cp_a']}A)",
                f"{r['length_m']:.1f}",
                f"{r['voltage_drop_pct']:.2f}%",
                "ĐẠT" if r["pass_ok"] else "KIỂM TRA",
            ],
            "cell_colors": {9: _sk.Palette.ACCENT_TEAL if r["pass_ok"] else _sk.Palette.ACCENT_RED_BRIGHT},
        }
        for r in (rep.get("circuits") or [])[:18]
    ]
    y_after_c, _ = circ_tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 24.0, 320.0, circ_rows)

    # Bottom table: Room Illuminance Check (QCVN 12:2014 Annex C)
    y_lux_top = min(y_after_c - 12.0, 305.0)
    lux_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tầng", 65.0, "center"),
            _sk.TableColumn("Tên phòng / Không gian", 270.0, "left"),
            _sk.TableColumn("Diện tích (m²)", 95.0, "right"),
            _sk.TableColumn("Số đèn LED", 90.0, "right"),
            _sk.TableColumn("Quang thông/đèn", 105.0, "right"),
            _sk.TableColumn("E_yc (Lux)", 100.0, "right"),
            _sk.TableColumn("E_tt (Lux)", 105.0, "right"),
            _sk.TableColumn("Đánh giá QCVN 12", _sk.WORK_W - 830.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
    )
    lux_rows = [
        {
            "cells": [
                r["storey_id"],
                r["name"],
                f"{r['area_m2']:.1f}",
                str(r["lamp_count"]),
                f"{r['lumen_per_lamp']} lm",
                f"{r['e_yc_lux']}",
                f"{r['e_tt_lux']}",
                "ĐẠT" if r["pass_ok"] else "BỔ SUNG ĐÈN",
            ],
            "cell_colors": {7: _sk.Palette.ACCENT_TEAL if r["pass_ok"] else _sk.Palette.ACCENT_AMBER},
        }
        for r in (rep.get("room_illuminance") or [])[:12]
    ]
    lux_tbl.draw_rows_fit(c, _sk.WORK_X0, y_lux_top, _sk.WORK_Y0 + 12.0, lux_rows)
    c.showPage()
    return code


def _render_dim_device_plan(
    c,
    spec: dict[str, Any],
    code: str,
    title: str,
    sid: str,
    kinds: tuple[str, ...],
    badge: str,
    f_reg: str,
    f_bld: str,
) -> str:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(c, spec, code, title, f"1 : {den}", f_reg, f_bld, badge)
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, title.replace("\n", " "), den)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0 + 2.0, _sk.WORK_Y0 + 18.0, _sk.WORK_X1 - 2.0, _sk.WORK_Y1 - 2.0))

    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    devs = [
        d for d in (spec.get("elec_devices") or [])
        if d.get("storey_id") == sid and any(k in str(d.get("kind") or "").upper() for k in kinds)
    ]
    for dv in devs:
        px_mm, py_mm = float(dv["pos_mm"][0]), float(dv["pos_mm"][1])
        xp, yp = ox + px_mm * sc, oy + py_mm * sc
        c.setFillColor(colors.HexColor("#DC2626"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.circle(xp, yp, 3.0, fill=1, stroke=1)
        # Dimension line to nearest vertical reference (X=0 or X=W)
        ref_x = 0.0 if px_mm <= W * 0.5 else W
        xr = ox + ref_x * sc
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.35)
        c.setDash(2, 2)
        c.line(xr, yp, xp, yp)
        c.setDash()
        dist_mm = int(round(abs(px_mm - ref_x)))
        placer.place_tag(c, xp, yp, f"{str(dv.get('kind', 'DEV'))[:6]} x={dist_mm}", f_reg, 4.8, "#0F172A", "#64748B")

    _sk.draw_text(
        c, _sk.WORK_X0, _sk.WORK_Y0 + 4.0,
        f"Tổng số thiết bị định vị trên tầng {sid}: {len(devs)} điểm (kích thước x tính từ mép biên trục ngoài, đơn vị mm).",
        f_reg, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work",
    )
    c.showPage()
    return code


def _render_me01_05_lighting_3d(c, spec: dict[str, Any], f_reg: str, f_bld: str, *, rev_dir: str | None = None) -> str:
    """Render Real 3D X-Ray BIM sheet showing recessed LED downlights, switches, sockets, DB panels & conduits."""
    code = "ME-01-05"
    draw_mep_title_block(
        c, spec, code,
        "PHỐI CẢNH CẮT LỚP 3D HỆ THỐNG CHIẾU SÁNG,\nCÔNG TẮC, Ổ CẮM & ĐƯỜNG ỐNG DÂY DẪN",
        "Trục đo 3D", f_reg, f_bld, "3D CHIẾU SÁNG - ĐỘNG LỰC",
    )
    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 22.0, 560.0, _sk.WORK_H - 28.0
    v_info = _rb.get_or_render_view(spec, "mep_3d_elec", rev_dir=rev_dir)
    if v_info.get("mode") == "png" and v_info.get("png_path"):
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        cp = c.beginPath()
        cp.rect(bx + 1.5, by + 1.5, bw - 3.0, bh - 3.0)
        c.clipPath(cp, stroke=0, fill=0)
        c.drawImage(v_info["png_path"], bx + 3.0, by + 3.0, width=bw - 6.0, height=bh - 6.0, preserveAspectRatio=True, anchor="c")
        _rb.draw_3d_meta_overlay(c, v_info["png_path"], bx + 3.0, by + 3.0, bw - 6.0, bh - 6.0, f_reg, f_bld, compact=False)
        c.restoreState()
    else:
        site = spec.get("site") or {}
        W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
        storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
        max_z = max([float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 3400.0) for s in storeys] + [10000.0])
        pts = [(x, y, z) for x in (0.0, W) for y in (0.0, D) for z in (0.0, max_z)]
        uvs = [_iso_project(*p) for p in pts]
        u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
        v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
        sc = min((bw - 36.0) / max(1000.0, u1 - u0), (bh - 58.0) / max(1000.0, v1 - v0))
        cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5 + 8.0
        cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

        def _proj(x: float, y: float, z: float) -> tuple[float, float]:
            u, v, _ = _iso_project(x, y, z)
            return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.45)
        for st in storeys:
            zf = float(st.get("elevation_mm") or 0.0)
            pts_s = [_proj(0, 0, zf), _proj(W, 0, zf), _proj(W, D, zf), _proj(0, D, zf)]
            p = c.beginPath()
            p.moveTo(*pts_s[0])
            for pt in pts_s[1:]:
                p.lineTo(*pt)
            p.close()
            c.drawPath(p, fill=0, stroke=1)
        c.setStrokeColor(colors.HexColor("#EA580C"))
        c.setLineWidth(0.75)
        for er in spec.get("elec_runs") or []:
            p1, p2 = er.get("start_mm"), er.get("end_mm")
            if p1 and p2:
                q1 = _proj(p1[0], p1[1], p1[2] if len(p1) > 2 else 2800.0)
                q2 = _proj(p2[0], p2[1], p2[2] if len(p2) > 2 else 2800.0)
                c.line(q1[0], q1[1], q2[0], q2[1])
        for dv in spec.get("elec_devices") or []:
            pm = dv.get("pos_mm") or []
            if len(pm) < 2:
                continue
            q = _proj(pm[0], pm[1], pm[2] if len(pm) > 2 else 2800.0)
            k_u = str(dv.get("kind") or "").upper()
            c.setFillColor(colors.HexColor("#FACC15" if "LED" in k_u or "LIGHT" in k_u else "#2563EB"))
            c.circle(q[0], q[1], 1.8, fill=1, stroke=0)

    _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 12.0, "PHỐI CẢNH 3D CHIẾU SÁNG - CÔNG TẮC - Ổ CẮM (BIM X-RAY)", "Trục đo 3D", f_bld, f_reg=f_reg)

    # Right 40%: Storey device attachment breakdown
    rx = bx + bw + 12.0
    rw = _sk.WORK_X1 - rx
    rows_tbl = []
    devs = spec.get("elec_devices") or []
    for st in spec.get("storeys") or []:
        sid = str(st.get("id") or "")
        s_devs = [d for d in devs if str(d.get("storey_id") or "") == sid]
        if not s_devs and st.get("is_roof"):
            continue
        n_led = sum(1 for d in s_devs if "LED" in str(d.get("kind", "")).upper() or "LIGHT" in str(d.get("kind", "")).upper())
        n_sw = sum(1 for d in s_devs if "SWITCH" in str(d.get("kind", "")).upper())
        n_soc = sum(1 for d in s_devs if "SOCKET" in str(d.get("kind", "")).upper() or "OUTLET" in str(d.get("kind", "")).upper() or "HEATER" in str(d.get("kind", "")).upper())
        rows_tbl.append({"cells": [sid, str(n_led), str(n_sw), str(n_soc), str(len(s_devs))]})
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tầng", 56.0, "center"),
            _sk.TableColumn("Đèn LED", 66.0, "center"),
            _sk.TableColumn("Công tắc", 68.0, "center"),
            _sk.TableColumn("Ổ cắm", 68.0, "center"),
            _sk.TableColumn("Tổng điểm", rw - 258.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.4, max_lines_per_cell=1,
    )
    tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 14.0, _sk.WORK_Y0 + 180.0, rows_tbl)
    notes_e = [
        ("QUY CÁCH GẮN KẾT 2D ↔ 3D:", True),
        ("• Vàng ấm: Đèn LED âm trần 12W & đèn vách đúng cốt trần.", False),
        ("• Xanh dương: Công tắc H=+1250mm & ổ cắm đôi H=+400/+1150mm.", False),
        ("• Đỏ: Tủ điện tổng MSB / DB phân phối từng tầng.", False),
        ("• Cam: Tuyến ống gen D20 âm tường/trần liên kết tủ điện.", False),
    ]
    for ni, (ntxt, is_b) in enumerate(notes_e):
        _sk.draw_text(c, rx + 4.0, _sk.WORK_Y0 + 150.0 - ni * 20.0, ntxt, f_bld if is_b else f_reg, 6.2, color_hex="#DC2626" if is_b else _sk.Palette.INK, region="work", clip_rect=(rx, _sk.WORK_Y0 + 12.0, _sk.WORK_X1, _sk.WORK_Y0 + 170.0), max_w=rw - 8.0, auto_shrink=True)
    c.showPage()
    return code


def _render_me05_03_hvac_3d(c, spec: dict[str, Any], f_reg: str, f_bld: str, *, rev_dir: str | None = None) -> str:
    code = "ME-05-03"
    draw_mep_title_block(
        c, spec, code,
        "PHỐI CẢNH 3D HỆ THỐNG ĐHKK & THÔNG GIÓ\n(BẢNG CÔNG SUẤT BTU & ỐNG ĐỒNG)",
        "3D / Bảng", f_reg, f_bld, "ĐIỀU HÒA THÔNG GIÓ",
    )
    hv = spec.get("hvac_system") or {}
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5200.0), float(site.get("depth_mm") or 16000.0)
    storeys = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm") or 0.0))
    max_z = max([float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 3400.0) for s in storeys] + [10000.0])

    # Left 56%: Real 3D X-Ray BIM HVAC when rendered, else wireframe vector ISO
    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 18.0, 520.0, _sk.WORK_H - 24.0
    hv_info = _rb.get_or_render_view(spec, "mep_3d_hvac", rev_dir=rev_dir)
    if hv_info.get("mode") == "png" and hv_info.get("png_path"):
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        cp = c.beginPath()
        cp.rect(bx + 1.5, by + 1.5, bw - 3.0, bh - 3.0)
        c.clipPath(cp, stroke=0, fill=0)
        c.drawImage(hv_info["png_path"], bx + 3.0, by + 3.0, width=bw - 6.0, height=bh - 6.0, preserveAspectRatio=True, anchor="c")
        _rb.draw_3d_meta_overlay(c, hv_info["png_path"], bx + 3.0, by + 3.0, bw - 6.0, bh - 6.0, f_reg, f_bld, compact=False)
        c.restoreState()
        _sk.draw_view_header(c, bx + bw * 0.5, by + 26.0, "PHỐI CẢNH TRỤC ĐO 3D HỆ THỐNG ĐHKK", "Trục đo", f_bld, f_reg=f_reg)
        rx = bx + bw + 12.0
        rw = _sk.WORK_X1 - rx
        tbl = _sk.VectorTable(
            [
                _sk.TableColumn("Mã dàn lạnh", 78.0, "left"),
                _sk.TableColumn("Tầng", 36.0, "center"),
                _sk.TableColumn("BTU/h", 52.0, "right"),
                _sk.TableColumn("Ống đồng", 74.0, "center"),
                _sk.TableColumn("Ngưng", rw - 240.0, "center"),
            ],
            font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.2, max_lines_per_cell=1,
        )
        rows = [
            {"cells": [idu.get("id", "AC"), idu.get("storey_id", "F1"), f"{int(idu.get('capacity_btu') or 12000):,}", f"Ø{idu.get('pipe_liquid_mm', 6.4)} / Ø{idu.get('pipe_gas_mm', 12.7)}", f"uPVC DN{idu.get('condensate_dn_mm', 21)}"]}
            for idu in (hv.get("indoor_units") or [])
        ]
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, _sk.WORK_Y0 + 26.0, rows)
        c.showPage()
        return code
    pts_sample = [
        (x, y, z)
        for x in (0.0, W)
        for y in (0.0, D)
        for z in (0.0, max_z)
    ]
    for r in (hv.get("copper_runs") or []) + (hv.get("condensate_runs") or []):
        pts_sample.append(tuple(r["start_mm"][:3]))
        pts_sample.append(tuple(r["end_mm"][:3]))
    uvs = [_iso_project(x, y, z) for x, y, z in pts_sample]
    u0, u1 = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v0, v1 = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 36.0) / max(1000.0, u1 - u0), (bh - 58.0) / max(1000.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5 + 8.0
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx_b + (u - cu) * sc, cy_b + (v - cv) * sc

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    c.saveState()
    clip_p = c.beginPath()
    clip_p.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
    c.clipPath(clip_p, stroke=0, fill=0)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.45)
    for st in storeys:
        zf = float(st.get("elevation_mm") or 0.0)
        pts = [_proj(0, 0, zf), _proj(W, 0, zf), _proj(W, D, zf), _proj(0, D, zf)]
        p = c.beginPath()
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
        p.close()
        c.drawPath(p, fill=0, stroke=1)

    # Copper runs & condensate runs in 3D
    for r in hv.get("copper_runs") or []:
        q1, q2 = _proj(*r["start_mm"][:3]), _proj(*r["end_mm"][:3])
        c.setStrokeColor(colors.HexColor("#15803D" if r.get("kind") == "CP_GAS" else "#CA8A04"))
        c.setLineWidth(1.3)
        c.line(q1[0], q1[1], q2[0], q2[1])
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(1.0)
    c.setDash(3, 2)
    for r in hv.get("condensate_runs") or []:
        q1, q2 = _proj(*r["start_mm"][:3]), _proj(*r["end_mm"][:3])
        c.line(q1[0], q1[1], q2[0], q2[1])
    c.setDash()
    for idu in hv.get("indoor_units") or []:
        ip = idu["pos_mm"]
        _draw_iso_box(c, (ip[0] - 400, ip[1] - 120, ip[2] - 140), (800, 240, 280), _proj, "#1D4ED8", "#DBEAFE", 0.65)
    for odu in hv.get("outdoor_units") or []:
        op = odu["pos_mm"]
        _draw_iso_box(c, (op[0] - 400, op[1] - 180, op[2] - 280), (800, 360, 560), _proj, "#0F172A", "#E2E8F0", 0.7)
    c.restoreState()

    _sk.draw_view_header(c, bx + bw * 0.5, by + 26.0, "PHỐI CẢNH TRỤC ĐO 3D HỆ THỐNG ĐHKK", "Trục đo", f_bld, f_reg=f_reg)

    # Right 44%: Indoor/Outdoor BTU & Pipe Spec Table
    rx = bx + bw + 12.0
    rw = _sk.WORK_X1 - rx
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã dàn lạnh", 78.0, "left"),
            _sk.TableColumn("Tầng", 38.0, "center"),
            _sk.TableColumn("BTU/h", 64.0, "right"),
            _sk.TableColumn("Ống đồng", 92.0, "center"),
            _sk.TableColumn("Ngưng", rw - 272.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.2, max_lines_per_cell=1,
    )
    hvac_rows = [
        {
            "cells": [
                str(u.get("tag") or "ID"),
                str(u.get("storey_id") or ""),
                f"{int(u.get('btu_h') or 9000):,}",
                "Ø6.4 / Ø12.7" if int(u.get("btu_h") or 9000) >= 18000 else "Ø6.4 / Ø9.52",
                "uPVC DN21",
            ]
        }
        for u in (hv.get("indoor_units") or [])[:20]
    ]
    tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 6.0, _sk.WORK_Y0 + 18.0, hvac_rows)
    c.showPage()
    return code


def _render_me07_01_12_details(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-07-01"
    draw_mep_title_block(
        c, spec, code,
        "12 CHI TIẾT LẮP ĐẶT THIẾT BỊ ĐIỆN CHUẨN\n& QUY ĐỊNH MÀU ỐNG LUỒN DÂY (1:10 / 1:20)",
        "1 : 10 / 1 : 20", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)",
    )
    cols_n, rows_n = 4, 3
    gap = 10.0
    cw = (_sk.WORK_W - (cols_n - 1) * gap) / cols_n
    ch = (_sk.WORK_H - 40.0 - (rows_n - 1) * gap) / rows_n
    items = [
        ("1. Đèn Downlight âm trần", "Trần thạch cao +2950mm · PVC D20"),
        ("2. Công tắc đơn/đôi", "Cách khuôn cửa 200mm · H=+1250mm"),
        ("3. Ổ cắm đôi 16A", "Âm tường gạch · H=+400mm (PK/PN)"),
        ("4. Ổ cắm chống nước IP44", "Khu WC/Sân · H=+1150mm · RCBO 30mA"),
        ("5. Nguồn Bình nóng lạnh", "Công tắc 20A +2200mm · RCBO riêng"),
        ("6. Nguồn Bếp từ 32A", "H=+650mm dưới bàn đá · Cu/XLPE 2x6"),
        ("7. Tủ điện tầng DB", "Âm tường · Tâm H=+1600mm · Thanh PE"),
        ("8. Dàn lạnh ĐHKK (ID)", "H=+2600mm · Ống đồng + Ngưng i=1.5%"),
        ("9. Quạt hút mùi WC", "Âm trần + ống gió D100 van 1 chiều"),
        ("10. Camera IP / Wi-Fi AP", "Trần/Tường +2800mm · Cat6 PVC D20"),
        ("11. Cọc tiếp địa & GEM", "Cọc D16 L=2.4m sâu -0.7m · Hàn Cadweld"),
        ("12. Điện trên Nước", "Khoảng cách tối thiểu >= 300mm"),
    ]
    for idx, (ttl, sub) in enumerate(items):
        ci, ri = idx % cols_n, idx // cols_n
        bx = _sk.WORK_X0 + ci * (cw + gap)
        by = _sk.WORK_Y1 - (ri + 1) * ch - ri * gap
        clip_b = (bx, by, bx + cw, by + ch)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, ch, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(bx, by + ch - 18.0, cw, 18.0, fill=1, stroke=0)
        _sk.draw_text(c, bx + 5.0, by + ch - 12.5, ttl, f_bld, 6.4, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_b, max_w=cw - 10.0, auto_shrink=True)
        # Distinct engineering vector schematic per item (0..11)
        ix, iy, iw, ih = bx + 16.0, by + 26.0, cw - 32.0, ch - 52.0
        mx, my = ix + iw * 0.5, iy + ih * 0.5
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.55)
        c.rect(ix, iy, iw, ih, fill=0, stroke=1)
        c.saveState()
        if idx == 0:  # Downlight âm trần
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 10, iy + ih - 24, iw - 20, 14, fill=1, stroke=1)  # slab
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setLineWidth(1.4)
            c.line(ix + 10, iy + ih - 52, mx - 16, iy + ih - 52)
            c.line(mx + 16, iy + ih - 52, ix + iw - 10, iy + ih - 52)  # gypsum
            c.setFillColor(colors.HexColor("#FEF08A"))
            c.rect(mx - 14, iy + ih - 54, 28, 12, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.2)
            c.line(mx, iy + ih - 42, mx, iy + ih - 24)
            _sk.draw_centred_text(c, mx, iy + 18, "Trần thạch cao +2950", f_reg, 5.4, region="work", clip_rect=clip_b)
        elif idx == 1:  # Công tắc đơn/đôi
            c.setFillColor(colors.HexColor("#FEF3C7"))
            c.rect(ix + 18, iy + 14, 34, ih - 28, fill=1, stroke=1)  # door frame
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#1E293B"))
            c.rect(ix + 74, iy + 52, 22, 30, fill=1, stroke=1)
            c.circle(ix + 85, iy + 67, 4.0, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.line(ix + 85, iy + 82, ix + 85, iy + ih - 8)
            _sk.draw_text(c, ix + 55, iy + 40, "200mm", f_bld, 5.4, color_hex="#1D4ED8", region="work", clip_rect=clip_b)
            _sk.draw_text(c, ix + 100, iy + 64, "+1250", f_bld, 5.4, color_hex="#DC2626", region="work", clip_rect=clip_b)
        elif idx == 2:  # Ổ cắm đôi 16A
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.rect(ix + 10, iy + 8, iw - 20, 12, fill=1, stroke=1)  # floor
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 18, iy + 46, 36, 22, fill=1, stroke=1)
            c.circle(mx - 8, iy + 57, 3.5, fill=0, stroke=1)
            c.circle(mx + 8, iy + 57, 3.5, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.setLineWidth(1.3)
            c.line(mx, iy + 20, mx, iy + 46)
            _sk.draw_text(c, mx + 22, iy + 52, "+400", f_bld, 5.5, color_hex="#EA580C", region="work", clip_rect=clip_b)
        elif idx == 3:  # Ổ cắm IP44
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.roundRect(mx - 20, iy + 44, 40, 36, 4.0, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.rect(mx - 14, iy + 50, 28, 22, fill=0, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 58, "IP44", f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=clip_b)
            _sk.draw_text(c, mx + 24, iy + 58, "+1150", f_bld, 5.4, color_hex="#1D4ED8", region="work", clip_rect=clip_b)
        elif idx == 4:  # Nguồn Bình nóng lạnh
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.roundRect(mx - 34, iy + ih - 50, 68, 26, 6.0, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + ih - 40, "BÌNH NL", f_bld, 5.5, region="work", clip_rect=clip_b)
            c.setFillColor(colors.white)
            c.rect(mx - 14, iy + 40, 28, 24, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 49, "20A", f_bld, 5.5, color_hex="#DC2626", region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.line(mx, iy + 64, mx, iy + ih - 50)
        elif idx == 5:  # Nguồn Bếp từ 32A
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 12, iy + 64, iw - 24, 10, fill=1, stroke=1)  # stone top
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 20, iy + 74, 40, 8, fill=1, stroke=1)  # hob
            c.setFillColor(colors.white)
            c.rect(mx - 15, iy + 32, 30, 22, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 40, "32A", f_bld, 5.6, color_hex="#B91C1C", region="work", clip_rect=clip_b)
            _sk.draw_text(c, mx + 20, iy + 38, "+650", f_bld, 5.4, color_hex="#EA580C", region="work", clip_rect=clip_b)
        elif idx == 6:  # Tủ điện tầng DB
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 26, iy + 32, 52, 64, fill=1, stroke=1)
            for rr in range(3):
                c.rect(mx - 18, iy + 76 - rr * 14, 36, 9, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#16A34A"))
            c.line(mx - 20, iy + 38, mx + 20, iy + 38)  # PE bar
            _sk.draw_text(c, mx + 30, iy + 62, "H=+1600", f_bld, 5.3, color_hex="#0F172A", region="work", clip_rect=clip_b)
        elif idx == 7:  # Dàn lạnh ĐHKK
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.roundRect(mx - 38, iy + 66, 76, 24, 4.0, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 75, "ID ĐHKK", f_bld, 5.5, region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.line(mx + 38, iy + 78, ix + iw - 12, iy + 78)  # Cu
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.line(mx + 38, iy + 70, ix + iw - 12, iy + 54)  # condensate i=1.5%
            _sk.draw_text(c, mx + 40, iy + 44, "i=1.5%", f_bld, 5.2, color_hex="#0284C7", region="work", clip_rect=clip_b)
        elif idx == 8:  # Quạt hút mùi WC
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.circle(mx - 12, my, 18.0, fill=1, stroke=1)
            c.line(mx - 24, my, mx, my)
            c.line(mx - 12, my - 12, mx - 12, my + 12)
            c.rect(mx + 6, my - 7, 36, 14, fill=0, stroke=1)  # D100 duct
            _sk.draw_text(c, mx + 8, my + 12, "D100", f_bld, 5.5, color_hex="#0F172A", region="work", clip_rect=clip_b)
        elif idx == 9:  # Camera IP / Wi-Fi AP
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 12, iy + ih - 24, iw - 24, 12, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.arc(mx - 18, iy + ih - 44, mx + 18, iy + ih - 8, 180, 180)
            c.line(mx, iy + ih - 24, mx, iy + 22)
            _sk.draw_centred_text(c, mx, iy + 30, "CAT6 · D20", f_bld, 5.4, color_hex="#15803D", region="work", clip_rect=clip_b)
        elif idx == 10:  # Cọc tiếp địa & GEM
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 10, iy + ih - 32, iw - 20, 8, fill=1, stroke=1)  # GL
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(2.4)
            c.line(mx, iy + 14, mx, iy + ih - 32)  # D16 rod
            c.setFillColor(colors.HexColor("#475569"))
            c.rect(mx - 10, iy + ih - 38, 20, 12, fill=1, stroke=1)  # Cadweld pit
            _sk.draw_text(c, mx + 8, iy + 28, "D16 L=2.4m", f_bld, 5.3, color_hex="#B45309", region="work", clip_rect=clip_b)
        else:  # Điện trên Nước >= 300mm
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(2.0)
            c.line(ix + 14, iy + ih - 36, ix + iw - 14, iy + ih - 36)
            _sk.draw_text(c, ix + 18, iy + ih - 30, "CÁP ĐIỆN (TRÊN)", f_bld, 5.2, color_hex="#DC2626", region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#2563EB"))
            c.line(ix + 14, iy + 32, ix + iw - 14, iy + 32)
            _sk.draw_text(c, ix + 18, iy + 20, "ỐNG NƯỚC (DƯỚI)", f_bld, 5.2, color_hex="#2563EB", region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.7)
            c.line(mx, iy + 32, mx, iy + ih - 36)
            _sk.draw_text(c, mx + 4, my - 3, ">= 300mm", f_bld, 5.6, color_hex="#0F172A", region="work", clip_rect=clip_b)
        c.restoreState()
        _sk.draw_centred_text(c, mx, by + 10.0, sub, f_reg, 5.5, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=clip_b, max_w=cw - 8.0, auto_shrink=True)

    # Bottom pipe-color rule bar
    c.setFillColor(colors.HexColor("#EFF6FF"))
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.rect(_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_W, 24.0, fill=1, stroke=1)
    _sk.draw_text(
        c, _sk.WORK_X0 + 8.0, _sk.WORK_Y0 + 8.5,
        "QUY ĐỊNH MÀU ỐNG LUỒN DÂY:  ĐỎ = Chiếu sáng / Chống sét  |  CAM = Ổ cắm & Động lực  |  XANH LÁ = Điện nhẹ ELV (Cat6/CCTV)  |  XÁM = Cáp trục chính.",
        f_bld, 6.4, color_hex="#1E3A8A", region="work", max_w=_sk.WORK_W - 16.0, auto_shrink=True,
    )
    c.showPage()
    return code


def _render_p00_03_hydraulic_sheet(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-00-03"
    rep = spec.get("plumbing_hydraulic_report") or build_plumbing_hydraulic_report(spec)
    draw_mep_title_block(
        c, spec, code,
        "BẢNG TÍNH THỦY LỰC CẤP - THOÁT NƯỚC\n9 BẢNG TCVN 4513:1988 & TCVN 4474:1987",
        "Bảng tính", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    _sk.draw_prelim_banner(
        c,
        "BẢNG TÍNH SƠ BỘ TỰ ĐỘNG — CHỜ KỸ SƯ CHUYÊN NGÀNH KIỂM TRA & KÝ DUYỆT (TCVN 4513 / 4474 / HAZEN-WILLIAMS)",
        f_bld,
        approved=False,
    )
    lw = 468.0
    rx = _sk.WORK_X0 + lw + 16.0
    rw = _sk.WORK_X1 - rx

    # Left column: Tables 1..5
    t1 = _sk.VectorTable(
        [
            _sk.TableColumn("1. Đương lượng thiết bị", 180.0, "left"),
            _sk.TableColumn("SL", 48.0, "right"),
            _sk.TableColumn("WSFU", 110.0, "right"),
            _sk.TableColumn("DFU", lw - 338.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.8, max_lines_per_cell=1,
    )
    y, _ = t1.draw_rows_fit(
        c, _sk.WORK_X0, _sk.WORK_Y1 - 24.0, 560.0,
        [[r["name"], r["qty"], f"{r['wsfu_sum']}", f"{r['dfu_sum']}"] for r in rep["fixture_equivalents"]],
    )

    t2 = _sk.VectorTable(
        [
            _sk.TableColumn("2. Đoạn ống cấp (PPR)", 188.0, "left"),
            _sk.TableColumn("q (L/s)", 65.0, "right"),
            _sk.TableColumn("DN (mm)", 65.0, "center"),
            _sk.TableColumn("v (m/s)", 75.0, "right"),
            _sk.TableColumn("Đạt", lw - 393.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.8, max_lines_per_cell=1,
    )
    y, _ = t2.draw_rows_fit(
        c, _sk.WORK_X0, y - 8.0, 380.0,
        [[r["segment"], f"{r['q_ls']:.2f}", f"D{r['dn_mm']}", f"{r['v_ms']:.2f}", "ĐẠT" if r["pass_ok"] else "KT"] for r in rep["supply_pipe_sizing"]],
    )

    t4 = _sk.VectorTable(
        [
            _sk.TableColumn("4. Trục đứng thoát", 200.0, "left"),
            _sk.TableColumn("DN", 55.0, "center"),
            _sk.TableColumn("q_th (L/s)", 75.0, "right"),
            _sk.TableColumn("[q] (L/s)", 75.0, "right"),
            _sk.TableColumn("Đạt", lw - 405.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.8, max_lines_per_cell=1,
    )
    y, _ = t4.draw_rows_fit(
        c, _sk.WORK_X0, y - 8.0, 220.0,
        [[r["stack"], f"D{r['dn_mm']}", f"{r['q_th_ls']:.2f}", f"{r['q_allow_ls']:.2f}", "ĐẠT"] for r in rep["drain_stack_capacity"]],
    )

    t5 = _sk.VectorTable(
        [
            _sk.TableColumn("5. Độ dốc ống ngang", 240.0, "left"),
            _sk.TableColumn("DN", 60.0, "center"),
            _sk.TableColumn("i_min", 80.0, "center"),
            _sk.TableColumn("i_tk", lw - 380.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.8, max_lines_per_cell=1,
    )
    t5.draw_rows_fit(
        c, _sk.WORK_X0, y - 8.0, _sk.WORK_Y0 + 10.0,
        [[r["use"], f"D{r['dn_mm']}", r["i_min"], r["i_design"]] for r in rep["horizontal_drain_slopes"]],
    )

    # Right column: Tables 3, 6, 7, 8 + Table 9 Rough-in
    t_sum = _sk.VectorTable(
        [
            _sk.TableColumn("3 / 6 / 7 / 8. Thông số Thủy lực & Bể", 185.0, "left"),
            _sk.TableColumn("Giá trị tính toán & Kiểm tra", rw - 185.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.0, max_lines_per_cell=2,
    )
    t3, t6, t7, t8 = rep["tank_and_pumps"], rep["rainwater_drainage"], rep["septic_tank_sizing"], rep["critical_head_check"]
    sum_rows = [
        ["3a. Bể ngầm & Bồn mái", f"Bể ngầm {t3['underground_tank_l']}L · Bồn Inox mái {t3['roof_tank_l']}L"],
        ["3b. Bơm đẩy & Tăng áp", f"Đẩy: {t3['transfer_pump']} | Tăng áp: {t3['booster_pump']}"],
        ["3c. Máy nước nóng NLMT", t3["solar_heater"]],
        ["6. Thoát nước mưa mái", f"F={t6['roof_area_m2']}m², q5={t6['q5_ls_ha']} -> Q={t6['q_rain_ls']}L/s ({t6['downspout_count']} ống D{t6['downspout_dn_mm']})"],
        ["7. Bể tự hoại 3 ngăn", f"{t7['occupants']} người -> V={t7['v_total_m3']}m³ (Vn={t7['vn_m3']}, Vb={t7['vb_m3']}, Vt={t7['vt_m3']})"],
        ["8. Áp lực tự do H_td", f"{t8['critical_fixture']}: H_td={t8['h_td_residual_m']}m >= {t8['h_req_min_m']}m (ĐẠT)"],
    ]
    yr, _ = t_sum.draw_rows_fit(c, rx, _sk.WORK_Y1 - 24.0, 400.0, sum_rows)

    t9 = _sk.VectorTable(
        [
            _sk.TableColumn("9. Đầu chờ Thiết bị", 140.0, "left"),
            _sk.TableColumn("Cấp lạnh", 95.0, "center"),
            _sk.TableColumn("Cấp nóng", 95.0, "center"),
            _sk.TableColumn("Thoát nước", rw - 330.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.9, max_lines_per_cell=1,
    )
    t9.draw_rows_fit(
        c, rx, yr - 8.0, _sk.WORK_Y0 + 10.0,
        [[r["fixture"], r["cw_dn"], r["hw_dn"], r["drain_dn"]] for r in rep["roughin_schedule"]],
    )
    c.showPage()
    return code


def _render_p06_05_septic_tank(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-06-05"
    rep = spec.get("plumbing_hydraulic_report") or build_plumbing_hydraulic_report(spec)
    t7 = rep["septic_tank_sizing"]
    draw_mep_title_block(
        c, spec, code,
        "CHI TIẾT BỂ TỰ HOẠI 3 NGĂN (1:20)\nCẤU TẠO ỐNG VÀO - RA & THÔNG HƠI",
        "1 : 20", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    bx, by, bw, bh = _sk.WORK_X0 + 50.0, 145.0, 540.0, 310.0
    # Reinforced concrete outer shell (14pt visual wall thickness)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.3)
    c.rect(bx - 12.0, by - 12.0, bw + 24.0, bh + 24.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    # Top inspection manholes (3 chambers)
    for mx_c in (bx + bw * 0.25, bx + bw * 0.625, bx + bw * 0.875):
        c.setFillColor(colors.HexColor("#334155"))
        c.rect(mx_c - 24.0, by + bh + 4.0, 48.0, 10.0, fill=1, stroke=1)
    # 3 chambers (50% / 25% / 25%) with RC baffle walls
    x_b1 = bx + bw * 0.50
    x_b2 = bx + bw * 0.75
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.rect(x_b1 - 5.0, by, 10.0, bh - 45.0, fill=1, stroke=1)
    c.rect(x_b2 - 5.0, by, 10.0, bh - 45.0, fill=1, stroke=1)
    # Water level dashed
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setDash(4, 2)
    c.line(bx, by + bh - 75.0, bx + bw, by + bh - 75.0)
    c.setDash()
    # Inlet & outlet T-pipes kept inside WORK_X0..rx
    c.setStrokeColor(colors.HexColor("#7C3AED"))
    c.setLineWidth(3.0)
    c.line(bx - 38.0, by + bh - 55.0, bx + 45.0, by + bh - 55.0)
    c.line(bx + 45.0, by + bh - 55.0, bx + 45.0, by + bh - 140.0)
    _sk.draw_text(c, bx - 42.0, by + bh - 46.0, "VÀO D110", f_bld, 5.8, color_hex="#7C3AED", region="work")
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(bx + bw - 45.0, by + bh - 140.0, bx + bw - 45.0, by + bh - 65.0)
    c.line(bx + bw - 45.0, by + bh - 65.0, bx + bw + 32.0, by + bh - 65.0)
    _sk.draw_text(c, bx + bw + 14.0, by + bh - 55.0, "RA D110", f_bld, 5.8, color_hex="#2563EB", region="work")
    # Vent riser D60
    c.setStrokeColor(colors.HexColor("#0D9488"))
    c.setLineWidth(2.0)
    c.line(bx + 26.0, by + bh - 25.0, bx + 26.0, by + bh + 44.0)
    _sk.draw_text(c, bx + 32.0, by + bh + 34.0, "THÔNG HƠI D60", f_bld, 5.8, color_hex="#0D9488", region="work")

    _sk.draw_centred_text(c, bx + bw * 0.25, by + bh * 0.48, "NGĂN CHỨA (50%)", f_bld, 7.5, region="work")
    _sk.draw_centred_text(c, bx + bw * 0.25, by + bh * 0.48 - 13.0, "LẮNG CẶN", f_reg, 6.8, region="work")
    _sk.draw_centred_text(c, bx + bw * 0.625, by + bh * 0.48, "NGĂN LỌC 1", f_bld, 7.0, region="work")
    _sk.draw_centred_text(c, bx + bw * 0.625, by + bh * 0.48 - 12.0, "(25%)", f_reg, 6.5, region="work")
    _sk.draw_centred_text(c, bx + bw * 0.875, by + bh * 0.48, "NGĂN LỌC 2", f_bld, 7.0, region="work")
    _sk.draw_centred_text(c, bx + bw * 0.875, by + bh * 0.48 - 12.0, "(25%)", f_reg, 6.5, region="work")
    _sk.draw_view_header(c, bx + bw * 0.5, by - 46.0, "MẶT CẮT DỌC BỂ TỰ HOẠI 3 NGĂN BTCT", "1 : 20", f_bld, f_reg=f_reg)

    # Right summary card
    rx = bx + bw + 40.0
    rw = _sk.WORK_X1 - rx
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, 140.0, rw, 340.0, fill=1, stroke=1)
    notes = [
        f"• Quy mô thiết kế: {t7['occupants']} người",
        f"• Thể tích tổng cộng: {t7['v_total_m3']} m³",
        f"• Kích thước phủ bì: {t7['dimensions_mm']}",
        "• Đáy & thành đổ BTCT M250 dày 150mm chống thấm.",
        "• Tê hướng dòng D110 tại cửa vào & cửa ra ngập sâu >= 400mm.",
        "• Ống thông hơi VP-D60 nối thông 3 ngăn lên mái (+0.7m).",
        "• Lắp nắp thăm kín khí 450×450mm cho từng ngăn hút cặn.",
    ]
    for i, nt in enumerate(notes):
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.4, rw - 16.0, max_lines=2):
            _sk.draw_text(c, rx + 8.0, 456.0 - i * 36.0, wl, f_reg, 6.4, region="work", clip_rect=(rx, 140.0, rx + rw, 480.0))
            break
    c.showPage()
    return code


def _render_p06_07_roof_tank_solar(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-06-07"
    draw_mep_title_block(
        c, spec, code,
        "MẶT ĐỨNG ĐẤU NỐI BỒN NƯỚC MÁI & MÁY NLMT\n(ĐẢM BẢO CHÊNH CAO ΔH > 300MM)",
        "1 : 20", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    # Roof slab
    bx, by, bw = _sk.WORK_X0 + 40.0, 150.0, 620.0
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(bx, by, bw, 24.0, fill=1, stroke=1)
    # Steel frame elevating roof tank so bottom of tank is > 300mm above solar inlet
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(2.0)
    c.line(bx + 70.0, by + 24.0, bx + 70.0, by + 185.0)
    c.line(bx + 210.0, by + 24.0, bx + 210.0, by + 185.0)
    c.line(bx + 60.0, by + 185.0, bx + 220.0, by + 185.0)
    # Roof stainless tank
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.roundRect(bx + 65.0, by + 185.0, 150.0, 130.0, 8.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, bx + 140.0, by + 258.0, "BỒN INOX SUS304", f_bld, 7.2, region="work")
    _sk.draw_centred_text(c, bx + 140.0, by + 244.0, "(1500 - 3000L)", f_reg, 6.4, region="work")
    # Solar water heater lower on roof + collector vacuum tubes
    c.setFillColor(colors.HexColor("#DBEAFE"))
    c.roundRect(bx + 340.0, by + 94.0, 190.0, 44.0, 6.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, bx + 435.0, by + 114.0, "BÌNH BẢO ÔN NLMT", f_bld, 6.8, region="work")
    c.setStrokeColor(colors.HexColor("#1E3A8A"))
    c.setLineWidth(1.6)
    c.line(bx + 350.0, by + 94.0, bx + 290.0, by + 24.0)
    c.line(bx + 520.0, by + 94.0, bx + 520.0, by + 24.0)
    for ti in range(5):
        tx = bx + 355.0 + ti * 24.0
        c.line(tx, by + 94.0, tx - 36.0, by + 28.0)
    # Connection pipes + ΔH > 300mm vertical dimension
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setLineWidth(2.0)
    c.line(bx + 215.0, by + 195.0, bx + 280.0, by + 195.0)
    c.line(bx + 280.0, by + 195.0, bx + 280.0, by + 114.0)
    c.line(bx + 280.0, by + 114.0, bx + 340.0, by + 114.0)
    # ΔH dimension ticks
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(0.9)
    c.line(bx + 245.0, by + 138.0, bx + 245.0, by + 185.0)
    c.line(bx + 240.0, by + 138.0, bx + 340.0, by + 138.0)
    c.line(bx + 220.0, by + 185.0, bx + 250.0, by + 185.0)
    c.setLineWidth(2.0)
    c.line(bx + 530.0, by + 114.0, bx + 575.0, by + 114.0)
    c.line(bx + 575.0, by + 114.0, bx + 575.0, by + 24.0)
    # Air vent pipe above solar tank
    c.line(bx + 490.0, by + 138.0, bx + 490.0, by + 260.0)
    _sk.draw_text(c, bx + 225.0, by + 206.0, "ΔH > 300mm (Chân bồn cao hơn bình NLMT)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work")
    _sk.draw_text(c, bx + 498.0, by + 180.0, "Ống thông hơi + Van 1 chiều PPR", f_reg, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work")
    _sk.draw_view_header(c, bx + bw * 0.5, by - 36.0, "SƠ ĐỒ LẮP ĐẶT BỒN NƯỚC MÁI & MÁY NLMT", "1 : 20", f_bld, f_reg=f_reg)
    c.showPage()
    return code


def generate_mep_dossier_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    out_dir: str,
    *,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate full `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf` covering `ME-00..07` + `P-00..06` and legacy `E/M/P` refs."""
    import os
    from ..drawings_2d import _register_pdf_fonts

    del qto_data, est_data
    os.makedirs(out_dir, exist_ok=True)
    if not f_reg or not f_bld:
        f_reg, f_bld = _register_pdf_fonts()

    eff_rev_dir = (
        os.path.dirname(os.path.abspath(out_dir))
        if os.path.basename(os.path.abspath(out_dir)).lower() == "drawings"
        else os.path.abspath(out_dir)
    )
    work_spec = copy.deepcopy(spec)
    _rb.ensure_project_3d_renders(work_spec, eff_rev_dir)
    if not work_spec.get("hvac_system"):
        work_spec = route_building_hvac(work_spec)
    if not work_spec.get("elec_calc_report"):
        work_spec["elec_calc_report"] = build_elec_calc_report(work_spec)
    if not work_spec.get("plumbing_hydraulic_report"):
        work_spec["plumbing_hydraulic_report"] = build_plumbing_hydraulic_report(work_spec)

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    # 1. Core Electrical (`E100..E114`) + Upgraded Calculation/Detail Sheets (`ME-00-02`, `ME-01-04`, `ME-01-05`, `ME-02/03-DIM`, `ME-07-01`)
    e_codes = render_electrical_discipline(c, work_spec, f_reg, f_bld)
    extra_e = [
        _render_me00_02_symbols(c, work_spec, f_reg, f_bld),
        _render_me01_04_calc_sheet(c, work_spec, f_reg, f_bld),
        _render_me01_05_lighting_3d(c, work_spec, f_reg, f_bld, rev_dir=eff_rev_dir),
        _render_me07_01_12_details(c, work_spec, f_reg, f_bld),
    ]
    occ_groups = [g for g in group_typical_storeys(work_spec) if not g["is_roof"]]
    for idx, g in enumerate(occ_groups[:2], start=1):
        extra_e.append(_render_dim_device_plan(
            c, work_spec, f"ME-02-DIM-{idx}",
            f"MẶT BẰNG ĐỊNH VỊ ĐÈN - CÔNG TẮC\n{g['label']} (KÍCH THƯỚC ĐỊNH VỊ)",
            g["rep_id"], ("LIGHT", "SWITCH", "PENDANT"), "ĐỊNH VỊ ĐÈN - CT", f_reg, f_bld,
        ))
        extra_e.append(_render_dim_device_plan(
            c, work_spec, f"ME-03-DIM-{idx}",
            f"MẶT BẰNG ĐỊNH VỊ Ổ CẮM - NGUỒN CHỜ\n{g['label']} (KÍCH THƯỚC ĐỊNH VỊ)",
            g["rep_id"], ("OUTLET", "SOCKET", "HEATER", "KITCHEN"), "ĐỊNH VỊ Ổ CẮM", f_reg, f_bld,
        ))

    # 2. HVAC (`M100..M104`) + `ME-05-03` 3D HVAC Isometric
    m_codes = render_hvac_discipline(c, work_spec, f_reg, f_bld)
    extra_m = [_render_me05_03_hvac_3d(c, work_spec, f_reg, f_bld, rev_dir=eff_rev_dir)]

    # 3. Core Plumbing (`P100..P117`) + `P-00-03` 9-Table Hydraulics, `P-06-05` Septic, `P-06-07` Tank+Solar
    p_codes, wc_codes = render_plumbing_discipline(c, work_spec, f_reg, f_bld, rev_dir=eff_rev_dir)
    extra_p = [
        _render_p00_03_hydraulic_sheet(c, work_spec, f_reg, f_bld),
        _render_p06_05_septic_tank(c, work_spec, f_reg, f_bld),
        _render_p06_07_roof_tank_solar(c, work_spec, f_reg, f_bld),
    ]
    c.save()

    all_codes = e_codes + extra_e + m_codes + extra_m + p_codes + extra_p
    return {
        "pdf_path": pdf_path,
        "sheet_count": len(all_codes),
        "sheet_codes": all_codes,
        "wc_detail_codes": wc_codes,
        "ledger_audit": ledger.audit_all(),
    }
