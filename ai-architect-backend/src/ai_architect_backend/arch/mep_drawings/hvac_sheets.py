"""PHẦN ĐIỀU HÒA THÔNG GIÓ (`M100–M104`) — AC Indoor/Outdoor, Copper Gas/Liquid, Condensate & Exhaust."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from .canvas_kit import (
    WORK_H,
    WORK_W,
    WORK_X0,
    WORK_X1,
    WORK_Y0,
    WORK_Y1,
    TagPlacer,
    draw_mep_title_block,
    draw_plan_underlay,
    draw_section_cover_sheet,
    fit_plan_scale,
    group_typical_storeys,
)


def _render_hvac_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(
        c, spec, code,
        f"MẶT BẰNG ĐIỀU HÒA THÔNG GIÓ\n{title_label}",
        f"1 : {den}", f_reg, f_bld, "ĐIỀU HÒA THÔNG GIÓ"
    )
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG ĐIỀU HÒA THÔNG GIÓ {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))
    hv = spec.get("hvac_system") or {}

    # Copper gas/liquid refrigerant lines (amber/green)
    for r in hv.get("copper_runs") or []:
        if r.get("storey_id") != sid:
            continue
        x1, y1 = ox + float(r["start_mm"][0]) * sc, oy + float(r["start_mm"][1]) * sc
        x2, y2 = ox + float(r["end_mm"][0]) * sc, oy + float(r["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) < 1.5:
            continue
        is_gas = r.get("kind") == "CP_GAS"
        c.setStrokeColor(colors.HexColor("#15803D" if is_gas else "#CA8A04"))
        c.setLineWidth(1.3 if is_gas else 0.95)
        c.line(x1, y1, x2, y2)

    # Condensate drain DP-DN21 (cyan-blue dashed)
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(1.05)
    c.setDash(3, 2)
    for r in hv.get("condensate_runs") or []:
        if r.get("storey_id") != sid:
            continue
        x1, y1 = ox + float(r["start_mm"][0]) * sc, oy + float(r["start_mm"][1]) * sc
        x2, y2 = ox + float(r["end_mm"][0]) * sc, oy + float(r["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) >= 1.5:
            c.line(x1, y1, x2, y2)
    c.setDash()

    # Exhaust ducts (pink/magenta thick strip)
    c.setStrokeColor(colors.HexColor("#EC4899"))
    c.setLineWidth(2.6)
    for r in hv.get("exhaust_ducts") or []:
        if r.get("storey_id") != sid:
            continue
        x1, y1 = ox + float(r["start_mm"][0]) * sc, oy + float(r["start_mm"][1]) * sc
        x2, y2 = ox + float(r["end_mm"][0]) * sc, oy + float(r["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) >= 1.5:
            c.line(x1, y1, x2, y2)
            placer.place_tag(c, 0.5 * (x1 + x2), 0.5 * (y1 + y2), str(r.get("tag", "EAD-D100")), f_reg, 5.0, "#9D174D", "#EC4899")

    # Exhaust grilles EAG 250x250
    for gr in hv.get("grilles") or []:
        if gr.get("storey_id") != sid:
            continue
        gx = ox + float(gr["pos_mm"][0]) * sc
        gy = oy + float(gr["pos_mm"][1]) * sc
        c.setFillColor(colors.HexColor("#FCE7F3"))
        c.setStrokeColor(colors.HexColor("#BE185D"))
        c.setLineWidth(0.75)
        c.rect(gx - 4.0, gy - 4.0, 8.0, 8.0, fill=1, stroke=1)
        c.line(gx - 4.0, gy - 4.0, gx + 4.0, gy + 4.0)
        c.line(gx - 4.0, gy + 4.0, gx + 4.0, gy - 4.0)
        placer.place_tag(c, gx, gy, "EAG 250X250", f_reg, 5.0, "#BE185D", "#EC4899")

    # Register indoor & outdoor device boxes as obstacles before placing tags (prevents M101 axis-1 overlap)
    for idu in hv.get("indoor_units") or []:
        if idu.get("storey_id") == sid:
            ix = ox + float(idu["pos_mm"][0]) * sc
            iy = oy + float(idu["pos_mm"][1]) * sc
            placer.register_obstacle(ix - 8.5, iy - 3.5, ix + 8.5, iy + 3.5)
    for odu in hv.get("outdoor_units") or []:
        if odu.get("storey_id") == sid:
            oxu = ox + float(odu["pos_mm"][0]) * sc
            oyu = oy + float(odu["pos_mm"][1]) * sc
            placer.register_obstacle(oxu - 7.0, oyu - 5.0, oxu + 7.0, oyu + 5.0)

    # Indoor AC units (ID)
    for idu in hv.get("indoor_units") or []:
        if idu.get("storey_id") != sid:
            continue
        ix = ox + float(idu["pos_mm"][0]) * sc
        iy = oy + float(idu["pos_mm"][1]) * sc
        c.setFillColor(colors.HexColor("#DBEAFE"))
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(0.95)
        c.rect(ix - 8.5, iy - 3.5, 17.0, 7.0, fill=1, stroke=1)
        placer.place_tag(c, ix, iy, f"{idu['tag']} ({idu['btu_h']}Btu/h)", f_bld, 5.0, "#1E3A8A", "#2563EB")

    # Outdoor condensers (OD)
    for odu in hv.get("outdoor_units") or []:
        if odu.get("storey_id") != sid:
            continue
        oxu = ox + float(odu["pos_mm"][0]) * sc
        oyu = oy + float(odu["pos_mm"][1]) * sc
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.0)
        c.rect(oxu - 7.0, oyu - 5.0, 14.0, 10.0, fill=1, stroke=1)
        c.circle(oxu - 2.0, oyu, 3.0, fill=0, stroke=1)
        placer.place_tag(c, oxu, oyu, f"{odu['tag']} ({odu['model']})", f_bld, 5.0, "#0F172A", "#334155")

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.6)
    c.drawString(WORK_X0, WORK_Y0 - 6.0, "Ghi chú: Ống đồng bảo ôn kép CP-Cu-6.4 / 12.7-COP=FL+3000; Ống thoát ngưng DP-DN21-BOP=FFL+2920 (i=1.5%); Ống gió thải EAD-D100.")
    c.showPage()


def _render_m104_hvac_schedule(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(c, spec, "M104", "THỐNG KÊ PHẦN ĐIỀU HÒA\nTHÔNG GIÓ (TCVN 5687)", "Bảng", f_reg, f_bld, "THỐNG KÊ ĐHKK")
    hv = spec.get("hvac_system") or {}
    hvs = hv.get("summary") or {}
    id_units = hv.get("indoor_units") or []

    btu_counts: dict[int, int] = {}
    for u in id_units:
        btu_counts[int(u.get("btu_h") or 9000)] = btu_counts.get(int(u.get("btu_h") or 9000), 0) + 1

    rows: list[tuple[str, str, str, str]] = []
    stt = 1
    for btu_v in sorted(btu_counts):
        rows.append((str(stt), f"Điều hòa Inverter hai chiều công suất {btu_v} Btu/h (ID + OD)", "bộ", str(btu_counts[btu_v])))
        stt += 1
    rows.extend([
        (str(stt), "Ống đồng dẫn gas lạnh Ø6.4 / Ø12.7 + Bảo ôn Superlon 19mm", "m", f"{float(hvs.get('copper_m') or 0.0):.1f}"),
        (str(stt + 1), "Ống thoát nước ngưng uPVC DN21 + Bảo ôn chống đọng sương", "m", f"{float(hvs.get('condensate_m') or 0.0):.1f}"),
        (str(stt + 2), "Quạt hút mùi WC âm trần kèm van một chiều", "bộ", str(len([d for d in (spec.get('elec_devices') or []) if d.get('kind') == 'EXHAUST_FAN']))),
        (str(stt + 3), "Ống gió mềm / tôn D100 (EAD / KEAD) + Cửa gió EAG 250x250", "m", f"{float(hvs.get('exhaust_duct_m') or 0.0):.1f}"),
    ])

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, WORK_W, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F766E"))
    c.rect(WORK_X0, WORK_Y1 - 26.0, WORK_W, 26.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 9.0)
    c.drawString(WORK_X0 + 12.0, WORK_Y1 - 17.0, "BẢNG THỐNG KÊ THIẾT BỊ & VẬT TƯ PHẦN ĐIỀU HÒA THÔNG GIÓ")

    hdr_y = WORK_Y1 - 48.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(WORK_X0, hdr_y, WORK_W, 22.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(WORK_X0 + 12, hdr_y + 7, "STT")
    c.drawString(WORK_X0 + 70, hdr_y + 7, "TÊN THIẾT BỊ / VẬT TƯ ĐHKK & THÔNG GIÓ")
    c.drawString(WORK_X0 + 620, hdr_y + 7, "ĐƠN VỊ")
    c.drawRightString(WORK_X0 + 830, hdr_y + 7, "KHỐI LƯỢNG")

    for ri, (s_no, nm, un, qt) in enumerate(rows):
        ry = hdr_y - (ri + 1) * 30.0
        c.setFillColor(colors.white if ri % 2 == 0 else colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(WORK_X0, ry, WORK_W, 30.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.6)
        c.drawString(WORK_X0 + 16, ry + 11, s_no)
        c.drawString(WORK_X0 + 70, ry + 11, nm)
        c.drawString(WORK_X0 + 625, ry + 11, un)
        c.setFont(f_bld, 8.0)
        c.drawRightString(WORK_X0 + 830, ry + 11, qt)
    c.showPage()


def render_hvac_discipline(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> list[str]:
    """Render Section M (`M100–M104`) onto canvas `c` and return generated sheet codes."""
    groups = [g for g in group_typical_storeys(spec) if not g["is_roof"]]
    toc: list[tuple[str, str]] = [("M100", "PHẦN ĐIỀU HÒA THÔNG GIÓ — DANH MỤC")]
    plans: list[tuple[str, str, str]] = []
    for idx, g in enumerate(groups, start=1):
        mc = f"M{100 + idx}"
        plans.append((mc, g["label"], g["rep_id"]))
        toc.append((mc, f"MẶT BẰNG ĐIỀU HÒA THÔNG GIÓ {g['label']}"))
    toc.append(("M104", "THỐNG KÊ PHẦN ĐIỀU HÒA THÔNG GIÓ"))

    draw_section_cover_sheet(c, spec, "M100", "PHẦN ĐIỀU HÒA THÔNG GIÓ", toc, f_reg, f_bld)
    for mc, glbl, rep_sid in plans:
        _render_hvac_plan_sheet(c, spec, mc, glbl, rep_sid, f_reg, f_bld)
    _render_m104_hvac_schedule(c, spec, f_reg, f_bld)
    return [row[0] for row in toc]
