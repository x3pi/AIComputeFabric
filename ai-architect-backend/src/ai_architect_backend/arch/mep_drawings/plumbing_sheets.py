"""PHẦN CẤP THOÁT NƯỚC (`P100–P117`) — Separated Drainage & Supply, 3D Iso, Enlarged 1:25 WC Details & BOQ."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..cad_symbols_2d import draw_fixture_symbol_pdf
from ..lib_store import load_catalog
from ..sheet_scale import snap_scale
from .canvas_kit import (
    WORK_H,
    WORK_W,
    WORK_X0,
    WORK_X1,
    WORK_Y0,
    WORK_Y1,
    TagPlacer,
    draw_dim_chain,
    draw_mep_title_block,
    draw_plan_underlay,
    draw_riser_bubble,
    draw_section_cover_sheet,
    fit_plan_scale,
    group_typical_storeys,
)
from .iso3d_vector import draw_building_plumbing_iso3d, draw_wc_iso3d


def _draw_cached_3d_panel(
    c,
    spec: dict[str, Any],
    view_name: str,
    rev_dir: str | None,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    f_bld: str,
    title: str,
    *,
    f_reg: str | None = None,
    compact: bool = False,
) -> bool:
    if not rev_dir:
        return False
    from ..dossier import render_bridge as _rb

    info = _rb.get_or_render_view(spec, view_name, rev_dir=rev_dir)
    if info.get("mode") != "png" or not info.get("png_path"):
        return False
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.7)
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    cp = c.beginPath()
    cp.rect(bx + 1.5, by + 20.0, bw - 3.0, bh - 22.0)
    c.clipPath(cp, stroke=0, fill=0)
    c.drawImage(info["png_path"], bx + 3.0, by + 21.0, width=bw - 6.0, height=bh - 24.0, preserveAspectRatio=True, anchor="c")
    _rb.draw_3d_meta_overlay(c, info["png_path"], bx + 3.0, by + 21.0, bw - 6.0, bh - 24.0, f_reg or f_bld, f_bld, compact=compact)
    c.restoreState()
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 9.0)
    c.drawCentredString(bx + bw * 0.5, by + 8.0, title)
    return True


def _collect_unique_wcs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Return deduplicated representative WC archetypes (ordered F1 -> Fn) with detail sheet codes `P111+`."""
    storeys_rank = {str(s["id"]): idx for idx, s in enumerate(spec.get("storeys") or [])}
    all_wcs = sorted(
        [sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "wc" and sp.get("rect_mm")],
        key=lambda sp: (storeys_rank.get(str(sp.get("storey_id")), 99), float(sp["rect_mm"][1]), float(sp["rect_mm"][0])),
    )
    seen_sigs: dict[tuple[Any, ...], dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for sp in all_wcs:
        r = sp["rect_mm"]
        # Signature matches geometry (x, y, w, d) + F1 uniqueness
        is_f1 = 1 if str(sp.get("storey_id")) == "F1" else 0
        sig = (is_f1, round(float(r[0]), -2), round(float(r[1]), -2), round(float(r[2]), -2), round(float(r[3]), -2))
        if sig in seen_sigs:
            continue
        wc_num = len(out) + 1
        entry = {
            "wc_num": wc_num,
            "wc_code": f"WC {wc_num:02d}",
            "sheet_code": f"P{110 + wc_num}",
            "space": sp,
            "sig": sig,
        }
        seen_sigs[sig] = entry
        out.append(entry)
        if len(out) >= 5:
            break
    return out


def _find_wc_sheet_code(sp: dict[str, Any], wc_archetypes: list[dict[str, Any]]) -> str:
    r = sp.get("rect_mm") or [0, 0, 0, 0]
    is_f1 = 1 if str(sp.get("storey_id")) == "F1" else 0
    sig = (is_f1, round(float(r[0]), -2), round(float(r[1]), -2), round(float(r[2]), -2), round(float(r[3]), -2))
    for item in wc_archetypes:
        if item["sig"] == sig:
            return item["sheet_code"]
    return wc_archetypes[0]["sheet_code"] if wc_archetypes else "P111"


def _render_p101_drainage_schematic(c, spec: dict[str, Any], f_reg: str, f_bld: str, *, rev_dir: str | None = None) -> None:
    draw_mep_title_block(c, spec, "P101", "SƠ ĐỒ NGUYÊN LÝ THOÁT NƯỚC\n& 3D THOÁT NƯỚC TOÀN NHÀ", "Sơ đồ / 3D", f_reg, f_bld, "CẤP THOÁT NƯỚC")
    mep_sys = spec.get("mep_water_system") or {}
    stacks = mep_sys.get("stacks") or {}
    occ = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    roof_s = [s for s in (spec.get("storeys") or []) if s.get("is_roof")]
    levels = list(occ) + list(roof_s) + [{"id": "MÁI", "name": "MÁI"}]

    sx0, sx1 = WORK_X0, 505.0
    sy0, sy1 = WORK_Y0, WORK_Y1 - 125.0
    # Left top: Notes box
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, sx1 - WORK_X0, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.5)
    c.drawString(sx0 + 12.0, WORK_Y1 - 16.0, "THUYẾT MINH HẠNG MỤC THOÁT NƯỚC (TCVN 4474 / BS EN 12056):")
    notes = [
        "• Độ dốc ống thoát xí (SP) i = 1.5–2.0%; thoát sàn & rửa (WP) i = 2.0%.",
        "• Toàn bộ ống thoát dùng uPVC chịu áp PN10; lỗ chờ sleeve D150 đặt trước khi đổ bê tông.",
        "• Hệ thống thoát phân đen (SP) tách riêng thoát xám (WP) & nước mưa (RWP).",
        "• Trục thông hơi VP D60 nối từ bể tự hoại & từng tầng, vươn cao vượt mái +0.70m.",
    ]
    c.setFont(f_reg, 6.4)
    for ni, nt in enumerate(notes):
        c.drawString(sx0 + 12.0, WORK_Y1 - 32.0 - ni * 13.0, nt)

    # Storey dashed lines & riser pipes
    n_lvl = max(2, len(levels))
    y_bot = WORK_Y0 + 100.0
    y_top = WORK_Y1 - 115.0
    step_y = (y_top - y_bot) / max(1, n_lvl - 1)

    c.setFont(f_bld, 6.4)
    for li, st in enumerate(levels):
        yl = y_bot + li * step_y
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setDash(4, 3)
        c.setLineWidth(0.55)
        c.line(sx0 + 12.0, yl, sx1 - 12.0, yl)
        c.setDash()
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(sx0 + 12.0, yl + 3.0, str(st.get("name") or st.get("id")))

    # Vertical Stacks: VENT (x0+105), SOIL (x0+145), GREY (x0+245), KITCHEN (x0+315), RAIN (x0+415)
    x_vp, x_sp, x_wp, x_kp, x_rwp = sx0 + 105.0, sx0 + 145.0, sx0 + 250.0, sx0 + 325.0, sx1 - 48.0
    y_roof_line = y_bot + (n_lvl - 1) * step_y
    soil_dn = (stacks.get("soil_stack") or {}).get("dn_mm", 110)
    grey_dn = (stacks.get("grey_stack") or {}).get("dn_mm", 90)
    vent_dn = (stacks.get("vent_stack") or {}).get("dn_mm", 60)

    c.setLineWidth(1.6)
    c.setStrokeColor(colors.HexColor("#0D9488"))
    c.line(x_vp, y_bot - 15.0, x_vp, y_roof_line + 18.0)  # Vent stack above roof +0.7m
    c.setStrokeColor(colors.HexColor("#7C3AED"))
    c.line(x_sp, y_bot - 42.0, x_sp, y_roof_line)  # Soil stack into septic
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(x_wp, y_bot - 22.0, x_wp, y_roof_line - step_y * 0.4)  # Grey stack
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.line(x_kp, y_bot - 22.0, x_kp, y_roof_line - step_y * 0.4)  # Kitchen stack
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.line(x_rwp, y_bot - 22.0, x_rwp, y_roof_line)  # Rain stack

    # Branches per floor
    for li, st in enumerate(occ):
        yl = y_bot + li * step_y
        # WC block connecting to SP + WP + VP
        c.setStrokeColor(colors.HexColor("#7C3AED"))
        c.setLineWidth(1.1)
        c.line(x_sp, yl + 6.0, x_sp + 48.0, yl + 6.0)
        c.setStrokeColor(colors.HexColor("#0D9488"))
        c.line(x_vp, yl + 12.0, x_sp + 36.0, yl + 12.0)
        c.setStrokeColor(colors.HexColor("#2563EB"))
        c.line(x_sp + 56.0, yl + 4.0, x_wp, yl + 4.0)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(x_sp + 42.0, yl + 4.0, 38.0, 14.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.2)
        c.drawCentredString(x_sp + 61.0, yl + 8.5, f"WC {st['id']}")

        # Kitchen box & Balcony RWP
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.line(x_kp, yl + 8.0, x_kp + 45.0, yl + 8.0)
        c.setFillColor(colors.white)
        c.rect(x_kp + 34.0, yl + 5.0, 36.0, 13.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawCentredString(x_kp + 52.0, yl + 9.0, "THOÁT BẾP")

    # 3-Chamber Septic Tank at bottom
    c.setFillColor(colors.HexColor("#F3E8FF"))
    c.setStrokeColor(colors.HexColor("#581C87"))
    c.setLineWidth(1.2)
    c.rect(x_sp - 16.0, WORK_Y0 + 26.0, 125.0, 42.0, fill=1, stroke=1)
    c.line(x_sp + 26.0, WORK_Y0 + 26.0, x_sp + 26.0, WORK_Y0 + 68.0)
    c.line(x_sp + 68.0, WORK_Y0 + 26.0, x_sp + 68.0, WORK_Y0 + 68.0)
    c.setFillColor(colors.HexColor("#4C1D95"))
    c.setFont(f_bld, 6.4)
    c.drawCentredString(x_sp + 46.0, WORK_Y0 + 34.0, "BỂ TỰ HOẠI 3 NGĂN")

    # Grey + Rain -> Manhole out (keep strictly inside box)
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.line(x_wp, y_bot - 22.0, sx1 - 12.0, y_bot - 22.0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.2)
    c.drawCentredString(x_vp, y_roof_line + 24.0, f"THÔNG HƠI VƯỢT MÁI +0.7m (VP-D{vent_dn})")
    c.drawString(x_sp - 22.0, y_bot + 26.0, f"SP-D{soil_dn}")
    c.drawString(x_wp - 22.0, y_bot + 26.0, f"WP-D{grey_dn}")
    c.drawString(x_rwp + 4.0, y_bot + 26.0, "RWP-D110")
    c.setFont(f_bld, 8.8)
    c.drawCentredString(0.5 * (WORK_X0 + sx1), WORK_Y0 + 8.0, "SƠ ĐỒ NGUYÊN LÝ THOÁT NƯỚC")

    # Right half: 3D Building Drainage (Real 3D X-Ray BIM if rendered, else vector isometric)
    if not _draw_cached_3d_panel(c, spec, "mep_3d_drainage", rev_dir, sx1 + 12.0, WORK_Y0, WORK_X1 - (sx1 + 12.0), WORK_H, f_bld, "3D THOÁT NƯỚC TOÀN NHÀ (BIM X-RAY)", f_reg=f_reg, compact=False):
        draw_building_plumbing_iso3d(c, spec, "drainage", sx1 + 12.0, WORK_Y0, WORK_X1 - (sx1 + 12.0), WORK_H, f_reg, f_bld)
    c.showPage()


def _render_p106_supply_schematic(c, spec: dict[str, Any], f_reg: str, f_bld: str, *, rev_dir: str | None = None) -> None:
    draw_mep_title_block(c, spec, "P106", "SƠ ĐỒ NGUYÊN LÝ CẤP NƯỚC\n& 3D CẤP NƯỚC TOÀN NHÀ", "Sơ đồ / 3D", f_reg, f_bld, "CẤP THOÁT NƯỚC")
    mep_sys = spec.get("mep_water_system") or {}
    stacks = mep_sys.get("stacks") or {}
    occ = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    roof_s = [s for s in (spec.get("storeys") or []) if s.get("is_roof")]
    levels = list(occ) + list(roof_s) + [{"id": "MÁI", "name": "MÁI"}]

    sx0, sx1 = WORK_X0, 505.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, sx1 - WORK_X0, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.5)
    c.drawString(sx0 + 12.0, WORK_Y1 - 16.0, "THUYẾT MINH HẠNG MỤC CẤP NƯỚC (TCVN 4513 / BS EN 806):")
    notes = [
        "• Toàn bộ ống cấp nước lạnh & nóng dùng ống nhựa hàn nhiệt PPR PN16/PN20.",
        "• Cốt đầu chờ cấp xí +250mm; Lavabo +520mm; Sen tắm +1050mm; Bình nóng lạnh +2050mm.",
        "• Nước từ đồng hồ tổng -> Bể ngầm -> Bơm đẩy (IW-DN25) -> Bể mái -> Bơm tăng áp -> Cấp tầng.",
        "• Thái dương năng trên mái cấp trục nóng HW-DN25 đồng bộ xuống các WC & chậu rửa bếp.",
    ]
    c.setFont(f_reg, 6.4)
    for ni, nt in enumerate(notes):
        c.drawString(sx0 + 12.0, WORK_Y1 - 32.0 - ni * 13.0, nt)

    n_lvl = max(2, len(levels))
    y_bot = WORK_Y0 + 100.0
    y_top = WORK_Y1 - 115.0
    step_y = (y_top - y_bot) / max(1, n_lvl - 1)
    for li, st in enumerate(levels):
        yl = y_bot + li * step_y
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setDash(4, 3)
        c.line(sx0 + 12.0, yl, sx1 - 12.0, yl)
        c.setDash()
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.4)
        c.drawString(sx0 + 12.0, yl + 3.0, str(st.get("name") or st.get("id")))

    x_cw, x_hw, x_iw = sx0 + 160.0, sx0 + 275.0, sx0 + 395.0
    y_roof_line = y_bot + (n_lvl - 1) * step_y
    cw_dn = (stacks.get("cw_main") or {}).get("dn_mm", 32)
    hw_dn = (stacks.get("hw_main") or {}).get("dn_mm", 25)

    # Vertical risers
    c.setLineWidth(1.6)
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.line(x_cw, y_bot + 10.0, x_cw, y_roof_line - 12.0)  # CW downcomer
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.line(x_hw, y_bot + 10.0, x_hw, y_roof_line - 12.0)  # HW downcomer
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.line(x_iw, WORK_Y0 + 52.0, x_iw, y_roof_line - 12.0)  # Pump riser IW

    # Underground tank + Transfer pump
    c.setFillColor(colors.HexColor("#DCFCE7"))
    c.setStrokeColor(colors.HexColor("#15803D"))
    c.rect(sx0 + 85.0, WORK_Y0 + 28.0, 95.0, 36.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#14532D"))
    c.setFont(f_bld, 6.2)
    c.drawCentredString(sx0 + 132.0, WORK_Y0 + 42.0, "BỂ NƯỚC NGẦM")
    c.setFillColor(colors.white)
    c.circle(sx0 + 225.0, WORK_Y0 + 52.0, 9.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawCentredString(sx0 + 225.0, WORK_Y0 + 49.0, "B")
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.line(sx0 + 180.0, WORK_Y0 + 52.0, x_iw, WORK_Y0 + 52.0)

    # Roof Tank + Booster + Solar Heater
    c.setFillColor(colors.HexColor("#DBEAFE"))
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.rect(x_cw - 25.0, y_roof_line - 14.0, 95.0, 34.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.drawCentredString(x_cw + 22.0, y_roof_line - 1.0, "BỂ NƯỚC MÁI")
    c.setFillColor(colors.HexColor("#FEE2E2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.rect(x_hw + 15.0, y_roof_line - 14.0, 88.0, 30.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.drawCentredString(x_hw + 59.0, y_roof_line - 2.0, "THÁI DƯƠNG NĂNG")

    for li, st in enumerate(occ):
        yl = y_bot + li * step_y
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(1.0)
        c.line(x_cw, yl + 8.0, x_cw + 55.0, yl + 8.0)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.line(x_hw, yl + 12.0, x_hw - 35.0, yl + 12.0)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(x_cw + 48.0, yl + 5.0, 40.0, 14.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.2)
        c.drawCentredString(x_cw + 68.0, yl + 9.5, f"WC {st['id']}")

    c.setFont(f_bld, 6.2)
    c.drawString(x_cw - 40.0, y_bot + 20.0, f"CW-DN{cw_dn}")
    c.drawString(x_hw - 42.0, y_bot + 20.0, f"HW-DN{hw_dn}")
    c.drawString(x_iw + 5.0, y_bot + 20.0, "IW-DN25")
    c.setFont(f_bld, 8.8)
    c.drawCentredString(0.5 * (WORK_X0 + sx1), WORK_Y0 + 8.0, "SƠ ĐỒ NGUYÊN LÝ CẤP NƯỚC")

    if not _draw_cached_3d_panel(c, spec, "mep_3d_supply", rev_dir, sx1 + 12.0, WORK_Y0, WORK_X1 - (sx1 + 12.0), WORK_H, f_bld, "3D CẤP NƯỚC TOÀN NHÀ (BIM X-RAY)", f_reg=f_reg, compact=False):
        draw_building_plumbing_iso3d(c, spec, "supply", sx1 + 12.0, WORK_Y0, WORK_X1 - (sx1 + 12.0), WORK_H, f_reg, f_bld)
    c.showPage()


def _render_drainage_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    wc_archetypes: list[dict[str, Any]],
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(c, spec, code, f"MẶT BẰNG THOÁT NƯỚC\n{title_label}", f"1 : {den}", f_reg, f_bld, "THOÁT NƯỚC")
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG THOÁT NƯỚC {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    mep_sys = spec.get("mep_water_system") or {}
    stacks = mep_sys.get("stacks") or {}
    # Drainage runs ONLY (SOIL / GREY / VENT / RAIN)
    seen_sys_tags: set[str] = set()
    for r in spec.get("mep_runs") or []:
        if r.get("storey_id") != sid:
            continue
        sys_u = str(r.get("system") or "").upper()
        if not any(k in sys_u for k in ("SOIL", "GREY", "VENT", "RAIN", "DRAIN")):
            continue
        x1, y1 = ox + float(r["start_mm"][0]) * sc, oy + float(r["start_mm"][1]) * sc
        x2, y2 = ox + float(r["end_mm"][0]) * sc, oy + float(r["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) < 1.5:
            continue
        if "SOIL" in sys_u:
            col_h, pref, slope_s = "#7C3AED", "SP-uPVC", "-i=2.0%"
        elif "VENT" in sys_u:
            col_h, pref, slope_s = "#0D9488", "VP-uPVC", ""
        elif "RAIN" in sys_u:
            col_h, pref, slope_s = "#0284C7", "RWP-uPVC", "-i=1.5%"
        else:
            col_h, pref, slope_s = "#2563EB", "WP-uPVC", "-i=2.0%"
        c.setStrokeColor(colors.HexColor(col_h))
        c.setLineWidth(1.45 if "SOIL" in sys_u else 1.2)
        c.line(x1, y1, x2, y2)

        dn = int(round(float(r.get("diameter_mm") or 90)))
        tag = f"{pref}-D{dn}{slope_s}"
        if tag not in seen_sys_tags and math.hypot(x2 - x1, y2 - y1) > 10.0:
            seen_sys_tags.add(tag)
            placer.place_tag(c, 0.5 * (x1 + x2), 0.5 * (y1 + y2), tag, f_reg, 5.0, col_h, col_h)

    # Shaft riser bubbles
    for s_idx, (sk, top_t, s_col) in enumerate((
        ("soil_stack", "SP", "#7C3AED"),
        ("grey_stack", "WP", "#2563EB"),
        ("vent_stack", "VP", "#0D9488"),
    )):
        st_inf = stacks.get(sk)
        if not st_inf or not st_inf.get("xy_mm"):
            continue
        sx_p = ox + float(st_inf["xy_mm"][0]) * sc
        sy_p = oy + float(st_inf["xy_mm"][1]) * sc
        draw_riser_bubble(c, sx_p + 20.0 + s_idx * 28.0, sy_p + 20.0, top_t, f"D{st_inf.get('dn_mm', 110)}", f_bld, s_col, (sx_p, sy_p), placer=placer)

    # Ground-floor septic/manhole
    if sid == "F1":
        for eq in spec.get("mep_equipment") or []:
            if eq.get("storey_id") == sid and eq.get("kind") in ("SEPTIC_TANK", "MANHOLE"):
                ep, es = eq.get("pos_mm") or [0, 0, 0], eq.get("size_mm") or [800, 800, 800]
                ex = ox + (float(ep[0]) - float(es[0]) * 0.5) * sc
                ey = oy + (float(ep[1]) - float(es[1]) * 0.5) * sc
                c.setFillColor(colors.HexColor("#F3E8FF"))
                c.setStrokeColor(colors.HexColor("#7C3AED"))
                c.rect(ex, ey, max(8.0, float(es[0]) * sc), max(8.0, float(es[1]) * sc), fill=1, stroke=1)
                placer.place_tag(c, ex + 4, ey + 4, "BỂ TỰ HOẠI" if eq["kind"] == "SEPTIC_TANK" else "HỐ GA", f_bld, 5.2, "#581C87", "#7C3AED")

    # Dashed red callout rectangles around WC rooms linking to P111..P115 (`1 / P11x`)
    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or sp.get("kind") != "wc" or not sp.get("rect_mm"):
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        px0, py0, pw_r, ph_r = ox + rx * sc, oy + ry * sc, rw * sc, rd * sc
        sh_code = _find_wc_sheet_code(sp, wc_archetypes)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setDash(4, 2)
        c.setLineWidth(0.9)
        c.rect(px0 - 3, py0 - 3, pw_r + 6, ph_r + 6, fill=0, stroke=1)
        c.setDash()
        draw_riser_bubble(c, px0 - 16.0, py0 + ph_r * 0.5, "1", sh_code, f_bld, "#DC2626", (px0 - 3, py0 + ph_r * 0.5))

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.6)
    c.drawString(WORK_X0, WORK_Y0 - 6.0, "Ghi chú: Đóng khung nét đứt đỏ (1 / P11x) trỏ sang bản vẽ chi tiết thoát nước phòng WC tỷ lệ 1:25.")
    c.showPage()


def _render_supply_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    wc_archetypes: list[dict[str, Any]],
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(c, spec, code, f"MẶT BẰNG CẤP NƯỚC\n{title_label}", f"1 : {den}", f_reg, f_bld, "CẤP NƯỚC PPR")
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG CẤP NƯỚC {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    mep_sys = spec.get("mep_water_system") or {}
    stacks = mep_sys.get("stacks") or {}
    seen_tags: set[str] = set()
    for r in spec.get("mep_runs") or []:
        if r.get("storey_id") != sid:
            continue
        sys_u = str(r.get("system") or "").upper()
        if any(k in sys_u for k in ("SOIL", "GREY", "VENT", "RAIN", "DRAIN")):
            continue
        x1, y1 = ox + float(r["start_mm"][0]) * sc, oy + float(r["start_mm"][1]) * sc
        x2, y2 = ox + float(r["end_mm"][0]) * sc, oy + float(r["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) < 1.5:
            continue
        if "HW" in sys_u or "HOT" in sys_u:
            col_h, pref = "#DC2626", "HW-PPR"
        elif "PUMP" in sys_u or "IW" in sys_u:
            col_h, pref = "#EA580C", "IW-PPR"
        else:
            col_h, pref = "#16A34A", "CW-PPR"
        c.setStrokeColor(colors.HexColor(col_h))
        c.setLineWidth(1.35)
        c.line(x1, y1, x2, y2)

        dn = int(round(float(r.get("diameter_mm") or 25)))
        tag = f"{pref}-D{dn}-COP=FL+2950"
        if tag not in seen_tags and math.hypot(x2 - x1, y2 - y1) > 10.0:
            seen_tags.add(tag)
            placer.place_tag(c, 0.5 * (x1 + x2), 0.5 * (y1 + y2), tag, f_reg, 5.0, col_h, col_h)

    for s_idx, (sk, top_t, s_col) in enumerate((
        ("cw_main", "CW", "#16A34A"),
        ("hw_main", "HW", "#DC2626"),
        ("pump_riser", "IW", "#EA580C"),
    )):
        st_inf = stacks.get(sk)
        if not st_inf or not st_inf.get("xy_mm"):
            continue
        sx_p = ox + float(st_inf["xy_mm"][0]) * sc
        sy_p = oy + float(st_inf["xy_mm"][1]) * sc
        draw_riser_bubble(c, sx_p + 22.0 + s_idx * 30.0, sy_p - 18.0, top_t, f"D{st_inf.get('dn_mm', 25)}", f_bld, s_col, (sx_p, sy_p), placer=placer)

    # Tanks & Pumps on F1 / ROOF
    for eq in spec.get("mep_equipment") or []:
        if eq.get("storey_id") != sid or eq.get("kind") in ("SEPTIC_TANK", "MANHOLE", "WATER_HEATER_WC"):
            continue
        ep, es = eq.get("pos_mm") or [0, 0, 0], eq.get("size_mm") or [700, 700, 700]
        ex = ox + (float(ep[0]) - float(es[0]) * 0.5) * sc
        ey = oy + (float(ep[1]) - float(es[1]) * 0.5) * sc
        c.setFillColor(colors.HexColor("#DCFCE7"))
        c.setStrokeColor(colors.HexColor("#15803D"))
        c.rect(ex, ey, max(8.0, float(es[0]) * sc), max(8.0, float(es[1]) * sc), fill=1, stroke=1)
        placer.place_tag(c, ex + 4, ey + 4, str(eq.get("kind", "TANK")).replace("_", " "), f_bld, 5.0, "#14532D", "#15803D")

    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or sp.get("kind") != "wc" or not sp.get("rect_mm"):
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        px0, py0, pw_r, ph_r = ox + rx * sc, oy + ry * sc, rw * sc, rd * sc
        sh_code = _find_wc_sheet_code(sp, wc_archetypes)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setDash(4, 2)
        c.setLineWidth(0.9)
        c.rect(px0 - 3, py0 - 3, pw_r + 6, ph_r + 6, fill=0, stroke=1)
        c.setDash()
        draw_riser_bubble(c, px0 - 16.0, py0 + ph_r * 0.5, "2", sh_code, f_bld, "#DC2626", (px0 - 3, py0 + ph_r * 0.5))

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.6)
    c.drawString(WORK_X0, WORK_Y0 - 6.0, "Ghi chú: Đóng khung nét đứt đỏ (2 / P11x) trỏ sang bản vẽ chi tiết cấp nước phòng WC tỷ lệ 1:25.")
    c.showPage()


def _render_wc_detail_sheet(
    c,
    spec: dict[str, Any],
    wc_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    rev_dir: str | None = None,
    cat_items: dict[str, Any] | None = None,
) -> None:
    """Render 4-quadrant 1:25 enlarged WC detail sheet (`P111..P115`): 2D Drainage + 2D Supply + 2x 3D Isometric."""
    wc_code = wc_info["wc_code"]
    sh_code = wc_info["sheet_code"]
    sp = wc_info["space"]
    sid = str(sp.get("storey_id") or "F1")
    rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
    margin = 110.0
    x0_m, y0_m = rx - margin, ry - margin
    w_m, d_m = rw + 2.0 * margin, rd + 2.0 * margin

    quad_w = (WORK_W - 16.0) * 0.5
    top_y = 418.0
    top_h = WORK_Y1 - top_y
    bot_h = 358.0

    sc, den = snap_scale(min((quad_w - 48.0) / max(1200.0, w_m), (top_h - 52.0) / max(1200.0, d_m)), max_scale_pt_per_mm=(72.0 / 25.4 / 25.0))
    draw_mep_title_block(c, spec, sh_code, f"CHI TIẾT {wc_code}\n({sid}) — TỶ LỆ 1:{den}", f"1 : {den}", f_reg, f_bld, f"CHI TIẾT {wc_code}")
    z_floor_wc = float(next((s.get("elevation_mm") for s in (spec.get("storeys") or []) if s.get("id") == sid), 0.0) or 0.0)

    local_fx = [
        fx for fx in (spec.get("fixtures") or [])
        if fx.get("storey_id") == sid and (
            fx.get("space_id") == sp.get("id")
            or (rx - 150 <= float(fx["pos_mm"][0]) <= rx + rw + 150 and ry - 150 <= float(fx["pos_mm"][1]) <= ry + rd + 150)
        )
    ]

    def _clip_seg_2d(x1: float, y1: float, x2: float, y2: float, lo_x: float, lo_y: float, hi_x: float, hi_y: float):
        dx, dy = x2 - x1, y2 - y1
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, x1 - lo_x), (dx, hi_x - x1), (-dy, y1 - lo_y), (dy, hi_y - y1)):
            if abs(p) < 1e-9:
                if q < 0:
                    return None
            else:
                t = q / p
                if p < 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
        if t0 >= t1:
            return None
        return (x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy)

    def _draw_wc_plan(bx: float, by: float, bw: float, bh: float, mode: str, sub_ttl: str) -> None:
        ox_q = bx + 32.0 + max(0.0, (bw - 64.0 - w_m * sc) * 0.5) - x0_m * sc
        oy_q = by + 40.0 + max(0.0, (bh - 72.0 - d_m * sc) * 0.5) - y0_m * sc

        c.saveState()
        clip_p = c.beginPath()
        clip_p.rect(bx + 2.0, by + 24.0, bw - 4.0, bh - 26.0)
        c.clipPath(clip_p, stroke=0, fill=0)

        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setLineWidth(1.2)
        c.rect(ox_q + rx * sc, oy_q + ry * sc, rw * sc, rd * sc, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setDash(4, 2)
        c.setLineWidth(0.75)
        c.rect(ox_q + (rx - 100) * sc, oy_q + (ry - 100) * sc, (rw + 200) * sc, (rd + 200) * sc, fill=0, stroke=1)
        c.setDash()

        # Fixtures (true CAD architectural symbols matching KT-41)
        cat_db = cat_items or {}
        fx_xs = [rx, rx + rw]
        fx_ys = [ry, ry + rd]
        for fx in local_fx:
            px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
            fx_xs.append(px)
            fx_ys.append(py)
            sku = str(fx.get("sku") or fx.get("subtype") or "toilet")
            sz = fx.get("size_mm") or [450.0, 620.0]
            draw_fixture_symbol_pdf(
                c, sku, cat_db.get(sku, {}),
                ox_q + px * sc, oy_q + py * sc,
                max(8.0, float(sz[0]) * sc), max(8.0, float(sz[1]) * sc),
                rot_deg=float(fx.get("rot_deg") or 0.0),
                f_reg=f_reg, f_bld=f_bld,
            )

        # Exact mm dimension chains along top & left of WC!
        draw_dim_chain(c, fx_xs, "x", oy_q + (ry + rd + 78) * sc, ox_q, oy_q, sc, f_reg)
        draw_dim_chain(c, [rx, rx + rw], "x", oy_q + (ry - 72) * sc, ox_q, oy_q, sc, f_reg)
        draw_dim_chain(c, fx_ys, "y", ox_q + (rx - 72) * sc, ox_q, oy_q, sc, f_reg)

        # Cropped & cleanly clipped local pipes
        placer = TagPlacer((bx + 4.0, by + 26.0, bx + bw - 4.0, by + bh - 4.0))
        seen_t: set[str] = set()
        for r in spec.get("mep_runs") or []:
            if r.get("storey_id") != sid:
                continue
            sys_u = str(r.get("system") or "").upper()
            is_drain_r = any(k in sys_u for k in ("SOIL", "GREY", "VENT", "DRAIN"))
            if mode == "drainage" and not is_drain_r:
                continue
            if mode == "supply" and is_drain_r:
                continue
            p1, p2 = r["start_mm"], r["end_mm"]
            if mode == "supply" and max(float(p1[2]) if len(p1) > 2 else z_floor_wc, float(p2[2]) if len(p2) > 2 else z_floor_wc) < z_floor_wc - 50.0:
                continue
            clipped = _clip_seg_2d(
                float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]),
                rx - 220.0, ry - 220.0, rx + rw + 220.0, ry + rd + 220.0,
            )
            if not clipped:
                continue
            x1, y1 = ox_q + clipped[0] * sc, oy_q + clipped[1] * sc
            x2, y2 = ox_q + clipped[2] * sc, oy_q + clipped[3] * sc
            if math.hypot(x2 - x1, y2 - y1) < 1.5:
                continue
            if mode == "drainage":
                col_h = "#7C3AED" if "SOIL" in sys_u else ("#0D9488" if "VENT" in sys_u else "#2563EB")
                pref = "SP" if "SOIL" in sys_u else ("VP" if "VENT" in sys_u else "WP")
                t_lbl = f"{pref}-uPVC-D{int(r.get('diameter_mm') or 90)}-i=2.0%"
            else:
                col_h = "#DC2626" if "HW" in sys_u else "#16A34A"
                pref = "HW" if "HW" in sys_u else "CW"
                t_lbl = f"{pref}-PPR-D{int(r.get('diameter_mm') or 25)}"
            c.setStrokeColor(colors.HexColor(col_h))
            c.setLineWidth(1.6)
            c.line(x1, y1, x2, y2)
            if t_lbl not in seen_t:
                seen_t.add(t_lbl)
                placer.place_tag(c, 0.5 * (x1 + x2), 0.5 * (y1 + y2), t_lbl, f_reg, 5.2, col_h, col_h)

        c.restoreState()
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 9.2)
        c.drawCentredString(bx + bw * 0.5, by + 15.0, sub_ttl)
        c.setFont(f_reg, 7.0)
        c.drawCentredString(bx + bw * 0.5, by + 5.0, f"TL: 1 : {den}")

    # Top-Left: 2D Drainage 1:25; Top-Right: 2D Supply 1:25
    _draw_wc_plan(WORK_X0, top_y, quad_w, top_h, "drainage", f"CHI TIẾT THOÁT NƯỚC {wc_code}")
    _draw_wc_plan(WORK_X0 + quad_w + 16.0, top_y, quad_w, top_h, "supply", f"CHI TIẾT CẤP NƯỚC {wc_code}")

    # Bottom-Left: 3D Drainage Iso/Cutaway; Bottom-Right: 3D Supply Iso/Cutaway
    wid = str(sp.get("id") or wc_code)
    if not _draw_cached_3d_panel(c, spec, f"wc_mep_drain_{wid}", rev_dir, WORK_X0, WORK_Y0, quad_w, bot_h, f_bld, f"3D THOÁT NƯỚC {wc_code}", f_reg=f_reg, compact=True):
        draw_wc_iso3d(c, spec, sp, "drainage", WORK_X0, WORK_Y0, quad_w, bot_h, f_reg, f_bld, f"3D THOÁT NƯỚC {wc_code}")
    if not _draw_cached_3d_panel(c, spec, f"wc_mep_supply_{wid}", rev_dir, WORK_X0 + quad_w + 16.0, WORK_Y0, quad_w, bot_h, f_bld, f"3D CẤP NƯỚC {wc_code}", f_reg=f_reg, compact=True):
        draw_wc_iso3d(c, spec, sp, "supply", WORK_X0 + quad_w + 16.0, WORK_Y0, quad_w, bot_h, f_reg, f_bld, f"3D CẤP NƯỚC {wc_code}")
    c.showPage()


def _render_p116_plumbing_schedule(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(c, spec, "P116", "THỐNG KÊ VẬT TƯ\nPHẦN CẤP THOÁT NƯỚC (CTN)", "Bảng", f_reg, f_bld, "THỐNG KÊ CTN")
    mep_sys = spec.get("mep_water_system") or {}
    runs = spec.get("mep_runs") or []
    fx_cnts = mep_sys.get("fixture_counts") or {}

    def _pipe_m(filter_fn):
        return round(sum(float(r.get("length_mm") or 0.0) for r in runs if filter_fn(r)) / 1000.0, 1)

    rows = [
        ("1", "Bồn cầu 1 khối xả xoáy tiết kiệm nước (tâm xả 305mm)", "bộ", str(fx_cnts.get("TOILET", 0))),
        ("2", "Chậu rửa Lavabo bàn đá kèm vòi nóng lạnh", "bộ", str(fx_cnts.get("BASIN", 0))),
        ("3", "Sen tắm đứng cây nóng lạnh + Phễu thu sàn D60 chống hôi", "bộ", str(fx_cnts.get("SHOWER", 0))),
        ("4", "Bình nóng lạnh gián tiếp 20–30L treo tường WC (+2.05m)", "bộ", str(len(mep_sys.get("water_heaters") or []))),
        ("5", "Bồn nước ngầm BTCT / Inox + Bồn mái Inox + Thái dương năng", "bộ", "3"),
        ("6", "Bơm đẩy tăng áp biến tần & Bơm cấp bể mái tự động", "bộ", "2"),
        ("7", "Bể tự hoại 3 ngăn (50% Chứa - 25% Lắng - 25% Lọc) + Hố ga", "hệ", "2"),
        ("8", "Ống cấp nước lạnh & bơm PPR PN16 (D20 / D25 / D32)", "m", f"{_pipe_m(lambda r: any(k in str(r.get('system','')).upper() for k in ('CW','PUMP','WATER'))):.1f}"),
        ("9", "Ống cấp nước nóng PPR PN20 chịu nhiệt (D20 / D25)", "m", f"{_pipe_m(lambda r: 'HW' in str(r.get('system','')).upper()):.1f}"),
        ("10", "Ống thoát xí uPVC Class 2 (D110 / D140, i=2.0%)", "m", f"{_pipe_m(lambda r: 'SOIL' in str(r.get('system','')).upper()):.1f}"),
        ("11", "Ống thoát sàn/rửa uPVC & Thông hơi (D60 / D90 / D110)", "m", f"{_pipe_m(lambda r: any(k in str(r.get('system','')).upper() for k in ('GREY','VENT'))):.1f}"),
        ("12", "Ống thoát nước mưa ban công & mái uPVC D110", "m", f"{_pipe_m(lambda r: 'RAIN' in str(r.get('system','')).upper()):.1f}"),
        ("13", "Phụ kiện cút, chếch 45°, tê Y, van khóa & ống sleeve D150", "cái", str(len(spec.get("mep_fittings") or []))),
    ]

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, WORK_W, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0369A1"))
    c.rect(WORK_X0, WORK_Y1 - 26.0, WORK_W, 26.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 9.0)
    c.drawString(WORK_X0 + 12.0, WORK_Y1 - 17.0, "BẢNG THỐNG KÊ KHỐI LƯỢNG THIẾT BỊ VỆ SINH & ĐƯỜNG ỐNG CẤP THOÁT NƯỚC")

    hdr_y = WORK_Y1 - 48.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(WORK_X0, hdr_y, WORK_W, 22.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(WORK_X0 + 12, hdr_y + 7, "STT")
    c.drawString(WORK_X0 + 70, hdr_y + 7, "TÊN VẬT TƯ / THIẾT BỊ VỆ SINH & ĐƯỜNG ỐNG")
    c.drawString(WORK_X0 + 620, hdr_y + 7, "ĐƠN VỊ")
    c.drawRightString(WORK_X0 + 830, hdr_y + 7, "KHỐI LƯỢNG")

    for ri, (s_no, nm, un, qt) in enumerate(rows):
        ry = hdr_y - (ri + 1) * 28.0
        c.setFillColor(colors.white if ri % 2 == 0 else colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(WORK_X0, ry, WORK_W, 28.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.5)
        c.drawString(WORK_X0 + 16, ry + 10, s_no)
        c.drawString(WORK_X0 + 70, ry + 10, nm)
        c.drawString(WORK_X0 + 625, ry + 10, un)
        c.setFont(f_bld, 7.8)
        c.drawRightString(WORK_X0 + 830, ry + 10, qt)
    c.showPage()


def _render_p117_plumbing_install_details(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(c, spec, "P117", "CHI TIẾT LẮP ĐẶT PHẦN CTN\n(SLEEVE, PHỄU THU, THÔNG HƠI)", "1 : 10", f_reg, f_bld, "CHI TIẾT LẮP ĐẶT CTN")

    boxes = [
        (WORK_X0, 428.0, 420.0, WORK_Y1 - 428.0, "1. CHI TIẾT CHỐNG THẤM CỔ ỐNG XUYÊN SÀN (SLEEVE + HYPERSTOP)"),
        (WORK_X0 + 436.0, 428.0, WORK_X1 - (WORK_X0 + 436.0), WORK_Y1 - 428.0, "2. CHI TIẾT LẮP PHỄU THU SÀN & BẪY NƯỚC NGĂN MÙI P-TRAP"),
        (WORK_X0, WORK_Y0, 420.0, 368.0, "3. CHI TIẾT BỐ TRÍ ĐẦU CHỜ CẤP & XẢ BỒN CẦU (TÂM 300MM)"),
        (WORK_X0 + 436.0, WORK_Y0, WORK_X1 - (WORK_X0 + 436.0), 368.0, "4. CHI TIẾT ỐNG THÔNG HƠI VƯỢT MÁI +0.7M & CHỤP NGĂN MƯA"),
    ]
    for idx, (bx, by, bw, bh, title) in enumerate(boxes):
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.9)
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0369A1"))
        c.rect(bx, by + bh - 22.0, bw, 22.0, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.3)
        c.drawString(bx + 10.0, by + bh - 15.0, title)

        cx_b = bx + bw * 0.5
        cy_b = by + bh * 0.45
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 6.7)
        if idx == 0:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 55, cy_b - 22, bw - 110, 38, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#7C3AED"))
            c.rect(cx_b - 18, cy_b - 82, 36, 155, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#DC2626"))
            c.rect(cx_b - 24, cy_b - 4, 48, 8, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, by + 26.0, "Quấn thanh trương nở Hyperstop + Đổ vữa Sikagrout 214 không co ngót + Bo Sika 2 lớp")
        elif idx == 1:
            c.setFillColor(colors.HexColor("#E0F2FE"))
            c.rect(bx + 55, cy_b, bw - 110, 26, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#2563EB"))
            c.setLineWidth(3.0)
            c.line(cx_b, cy_b + 10, cx_b, cy_b - 45)
            c.arc(cx_b, cy_b - 65, cx_b + 44, cy_b - 25, 180, 180)
            c.line(cx_b + 44, cy_b - 45, bx + bw - 65, cy_b - 48)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, by + 26.0, "Phễu thu Inox 304 đặt thấp hơn mặt gạch -20mm · Nền tạo dốc 1.5% · Con thỏ chống hôi Ø60")
        elif idx == 2:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(bx + 70, cy_b - 60, 24, 155, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#7C3AED"))
            c.setLineWidth(3.4)
            c.line(bx + 150, cy_b - 60, bx + 150, cy_b - 108)
            c.setStrokeColor(colors.HexColor("#16A34A"))
            c.setLineWidth(2.0)
            c.line(bx + 94, cy_b + 20, bx + 115, cy_b + 20)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawString(bx + 178, cy_b + 20, "• Tâm ống thoát phân D110 cách tường hoàn thiện 300mm")
            c.drawString(bx + 178, cy_b + 2, "• Đầu chờ cấp lạnh PPR D20 +250mm bên trái tâm cầu")
            c.drawString(bx + 178, cy_b - 16, "• Lắp tê nối vòi xịt + van khóa góc Inox")
        else:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 55, cy_b - 48, bw - 110, 26, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#0D9488"))
            c.setLineWidth(2.8)
            c.line(cx_b, cy_b - 80, cx_b, cy_b + 64)
            c.arc(cx_b, cy_b + 46, cx_b + 36, cy_b + 82, 0, 180)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, by + 26.0, "Ống thông hơi VP-D60 vươn cao khỏi mặt sàn mái >= +700mm, lắp co 180° + lưới chắn côn trùng")
    c.showPage()


def render_plumbing_discipline(c, spec: dict[str, Any], f_reg: str, f_bld: str, *, rev_dir: str | None = None) -> tuple[list[str], list[str]]:
    """Render Section P (`P100–P117`) onto canvas `c` and return `(sheet_codes, wc_codes)`."""
    cat_items = (load_catalog() or {}).get("items") or {}
    groups = group_typical_storeys(spec)
    occ_groups = [g for g in groups if not g["is_roof"]]
    roof_group = next((g for g in groups if g["is_roof"]), None)
    wc_archetypes = _collect_unique_wcs(spec)

    toc: list[tuple[str, str]] = [
        ("P100", "PHẦN CẤP THOÁT NƯỚC — DANH MỤC"),
        ("P101", "SƠ ĐỒ NGUYÊN LÝ THOÁT NƯỚC & 3D"),
    ]
    drain_plans: list[tuple[str, str, str]] = []
    supply_plans: list[tuple[str, str, str]] = []

    for idx, g in enumerate(occ_groups, start=1):
        dc = f"P{101 + idx}"
        sc_code = f"P{106 + idx}"
        drain_plans.append((dc, g["label"], g["rep_id"]))
        supply_plans.append((sc_code, g["label"], g["rep_id"]))
        toc.append((dc, f"MẶT BẰNG THOÁT NƯỚC {g['label']}"))
    if roof_group:
        drain_plans.append(("P105", "TẦNG ÁP MÁI", roof_group["rep_id"]))
        toc.append(("P105", "MẶT BẰNG THOÁT NƯỚC TẦNG ÁP MÁI"))

    toc.append(("P106", "SƠ ĐỒ NGUYÊN LÝ CẤP NƯỚC & 3D"))
    for sc_code, glbl, _ in supply_plans:
        toc.append((sc_code, f"MẶT BẰNG CẤP NƯỚC {glbl}"))
    if roof_group:
        supply_plans.append(("P110", "TẦNG ÁP MÁI", roof_group["rep_id"]))
        toc.append(("P110", "MẶT BẰNG CẤP NƯỚC TẦNG ÁP MÁI"))

    for wi in wc_archetypes:
        toc.append((wi["sheet_code"], f"CHI TIẾT {wi['wc_code']} (1:25 + 3D)"))
    toc.extend([
        ("P116", "THỐNG KÊ PHẦN CẤP THOÁT NƯỚC"),
        ("P117", "CHI TIẾT LẮP ĐẶT PHẦN CTN"),
    ])

    draw_section_cover_sheet(c, spec, "P100", "PHẦN CẤP THOÁT NƯỚC", toc, f_reg, f_bld)
    _render_p101_drainage_schematic(c, spec, f_reg, f_bld, rev_dir=rev_dir)
    for dc, glbl, rep_sid in drain_plans:
        _render_drainage_plan_sheet(c, spec, dc, glbl, rep_sid, wc_archetypes, f_reg, f_bld)
    _render_p106_supply_schematic(c, spec, f_reg, f_bld, rev_dir=rev_dir)
    for sc_code, glbl, rep_sid in supply_plans:
        _render_supply_plan_sheet(c, spec, sc_code, glbl, rep_sid, wc_archetypes, f_reg, f_bld)
    for wi in wc_archetypes:
        _render_wc_detail_sheet(c, spec, wi, f_reg, f_bld, rev_dir=rev_dir, cat_items=cat_items)
    _render_p116_plumbing_schedule(c, spec, f_reg, f_bld)
    _render_p117_plumbing_install_details(c, spec, f_reg, f_bld)
    return [row[0] for row in toc], [wi["sheet_code"] for wi in wc_archetypes]
