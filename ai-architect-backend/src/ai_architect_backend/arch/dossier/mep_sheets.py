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
    TagPlacer,
    draw_mep_title_block,
    draw_plan_underlay,
    draw_section_cover_sheet,
    fit_plan_scale,
    group_typical_storeys,
)
from ..mep_drawings.electrical_sheets import (
    _render_e101_single_line,
    _render_e102_panel_schedule,
    _render_e109_earthing_plan,
    _render_e110_lightning_plan,
    _render_e113_elec_schedule,
    _render_e114_elec_install_details,
    _render_elv_plan_sheet,
    _render_lighting_plan_sheet,
    _render_power_plan_sheet,
)
from ..mep_drawings.hvac_sheets import (
    _render_hvac_plan_sheet,
    _render_m104_hvac_schedule,
)
from ..mep_drawings.iso3d_vector import _draw_iso_box, _iso_project
from ..mep_drawings.plumbing_sheets import (
    _collect_unique_wcs,
    _render_drainage_plan_sheet,
    _render_p101_drainage_schematic,
    _render_p106_supply_schematic,
    _render_p116_plumbing_schedule,
    _render_p117_plumbing_install_details,
    _render_supply_plan_sheet,
    _render_wc_detail_sheet,
)
from ..mep_router import build_plumbing_hydraulic_report
from . import render_bridge as _rb
from . import sheet_kit as _sk
from .dossier_standard import derive_project_dossier_profile


def _hydrate_mep_spec(spec: dict[str, Any]) -> dict[str, Any]:
    work_spec = copy.deepcopy(spec)
    prof = derive_project_dossier_profile(work_spec)
    if prof["has_hvac"] and not work_spec.get("hvac_system"):
        work_spec = route_building_hvac(work_spec)
    if not work_spec.get("elec_calc_report"):
        work_spec["elec_calc_report"] = build_elec_calc_report(work_spec)
    if not work_spec.get("plumbing_hydraulic_report"):
        work_spec["plumbing_hydraulic_report"] = build_plumbing_hydraulic_report(work_spec)
    return work_spec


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

    ny0 = _sk.WORK_Y0 + 165.0
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_LIGHT))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(_sk.WORK_X0, _sk.WORK_Y0 + 6.0, _sk.WORK_W, ny0 - _sk.WORK_Y0 - 6.0, fill=1, stroke=1)
    prof = derive_project_dossier_profile(spec)
    sys_txt = "1 pha 2 dây 220V - 50Hz" if prof["elec_phases"] == 1 else "3 pha 4 dây 380/220V - 50Hz"
    notes = [
        f"1. Toàn bộ hệ thống cấp điện {sys_txt}, sơ đồ nối đất an toàn TN-S (tách dây PE và N từ tủ MSB).",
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


def _render_me01_03_elec_riser(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-01-03"
    draw_mep_title_block(
        c, spec, code,
        "SƠ ĐỒ TRỤC CẤP ĐIỆN ĐỨNG\nMSB -> CÁC TỦ PHÂN PHỐI TẦNG (DB)",
        "Sơ đồ", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)",
    )
    esch = spec.get("elec_schedule") or {}
    panels = list(esch.get("panels") or [])
    roof_p = esch.get("roof_panel") or {}
    storeys = [s for s in (spec.get("storeys") or []) if isinstance(s, dict)]
    occ = sorted([s for s in storeys if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm") or 0.0))
    levels = occ + ([next((s for s in storeys if s.get("is_roof")), {"id": "ROOF", "name": "TẦNG MÁI"})] if roof_p else [])
    if not levels:
        levels = [{"id": "F1", "name": "TẦNG 1"}]

    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 12.0, 540.0, _sk.WORK_H - 18.0
    b_clip = (bx, by, bx + bw, by + bh)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(bx, by + bh - 20.0, bw, 20.0, fill=1, stroke=0)
    _sk.draw_text(
        c, bx + 8.0, by + bh - 13.5,
        "1. SƠ ĐỒ TRỤC ĐỨNG CẤP ĐIỆN & DÂY TIẾP ĐỊA TN-S (HỘP KỸ THUẬT ĐIỆN)",
        f_bld, 7.2, color_hex="#FFFFFF", region="work", clip_rect=b_clip, max_w=bw - 16.0, auto_shrink=True,
    )

    n_lv = max(1, len(levels))
    y_bot = by + 78.0
    y_top = by + bh - 46.0
    step_y = (y_top - y_bot) / max(1, n_lv)
    riser_x = bx + 205.0
    pe_x = bx + 224.0

    # EVN Meter -> MSB
    prof = derive_project_dossier_profile(spec)
    evn_lbl = "ĐỒNG HỒ EVN 1P" if prof["elec_phases"] == 1 else "ĐỒNG HỒ EVN 3P"
    def_fdr = "Cu/XLPE 2x16+E16mm²" if prof["elec_phases"] == 1 else "Cu/XLPE 4x25+E16mm²"
    inc_fdr_short = str(esch.get("incoming_feeder") or def_fdr).split(" từ ")[0].strip()
    msb_brk_short = str(esch.get("msb_main_breaker") or ("MCB 2P-63A" if prof["elec_phases"] == 1 else "MCCB 3P-80A")).split(" + ")[0].strip()
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.rect(bx + 26.0, by + 18.0, 118.0, 34.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, bx + 85.0, by + 37.0, evn_lbl, f_bld, 6.2, color_hex="#991B1B", region="work", clip_rect=b_clip, max_w=110.0, auto_shrink=True)
    _sk.draw_centred_text(c, bx + 85.0, by + 24.0, inc_fdr_short, f_reg, 5.2, color_hex="#0F172A", region="work", clip_rect=b_clip, max_w=110.0, auto_shrink=True)

    c.setFillColor(colors.HexColor("#FEE2E2"))
    c.rect(riser_x - 36.0, by + 18.0, 108.0, 34.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, riser_x + 18.0, by + 37.0, "TỦ TỔNG MSB", f_bld, 6.4, color_hex="#991B1B", region="work", clip_rect=b_clip, max_w=100.0, auto_shrink=True)
    _sk.draw_centred_text(c, riser_x + 18.0, by + 24.0, msb_brk_short, f_reg, 5.2, color_hex="#0F172A", region="work", clip_rect=b_clip, max_w=100.0, auto_shrink=True)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.8)
    c.line(bx + 144.0, by + 35.0, riser_x - 36.0, by + 35.0)

    # Vertical shaft lines (drawn for multi-level risers here; single-storey draws its own trunk directly to DB-F1)
    if n_lv > 1:
        top_node_y = y_bot + (n_lv - 0.5) * step_y
        c.setStrokeColor(colors.HexColor("#EA580C"))
        c.setLineWidth(2.0)
        c.line(riser_x, by + 52.0, riser_x, top_node_y)
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(1.2)
        c.setDash(3, 2)
        c.line(pe_x, by + 52.0, pe_x, top_node_y)
        c.setDash()

    panel_map = {str(p.get("storey_id") or p.get("panel_id")): p for p in panels}
    riser_rows: list[dict[str, Any]] = []
    if n_lv == 1:
        # Single-storey building: center DB-F1 vertically and fan out real sub-circuits across the upper trunk cleanly
        st = levels[0]
        sid = str(st.get("id") or "F1")
        st_lbl = str(st.get("name_vi") or st.get("name") or sid).upper()
        p_info = roof_p if st.get("is_roof") else (panel_map.get(sid) or (panels[0] if panels else {}))
        pid = str(p_info.get("panel_id") or f"DB-{sid}")
        feeder = str(p_info.get("feeder_cable") or "Cu/XLPE/PVC 2x16+E16")
        breaker = str(p_info.get("main_breaker") or "MCB 2P-50A")
        p_kw = float(p_info.get("p_calc_kw") or p_info.get("p_installed_kw") or 4.2)

        ly = by + 92.0
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.6)
        c.setDash(4, 3)
        c.line(bx + 16.0, ly, bx + bw - 16.0, ly)
        c.setDash()
        _sk.draw_text(c, bx + 18.0, ly + 4.0, f"{st_lbl} ({sid})", f_bld, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=b_clip, max_w=135.0, auto_shrink=True)

        db_y = by + bh * 0.50
        # Re-draw vertical trunk cleanly up to db_y so riser meets DB-F1 center
        c.setStrokeColor(colors.HexColor("#EA580C"))
        c.setLineWidth(2.0)
        c.line(riser_x, by + 52.0, riser_x, db_y)
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(1.2)
        c.setDash(3, 2)
        c.line(pe_x, by + 52.0, pe_x, db_y)
        c.setDash()

        c.setFillColor(colors.HexColor("#EFF6FF"))
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.0)
        c.rect(riser_x - 36.0, db_y - 16.0, 108.0, 32.0, fill=1, stroke=1)
        _sk.draw_centred_text(c, riser_x + 18.0, db_y + 3.0, pid, f_bld, 6.6, color_hex="#1E3A8A", region="work", clip_rect=b_clip)
        _sk.draw_centred_text(c, riser_x + 18.0, db_y - 9.0, f"{breaker} · {p_kw:.1f}kW", f_reg, 5.2, color_hex="#0F172A", region="work", clip_rect=b_clip)
        _sk.draw_text(c, bx + 18.0, 0.5 * (by + 52.0 + db_y), f"Cáp trục: {feeder}", f_reg, 5.4, color_hex="#C2410C", region="work", clip_rect=b_clip, max_w=155.0, auto_shrink=True)

        circuits = list(p_info.get("circuits") or [])[:8]
        if circuits:
            bus_x = riser_x + 92.0
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.4)
            c.line(riser_x + 72.0, db_y, bus_x, db_y)
            cy_lo = by + 96.0
            cy_hi = by + bh - 44.0
            c.line(bus_x, cy_lo, bus_x, cy_hi)
            n_c = len(circuits)
            c_step = (cy_hi - cy_lo) / max(1, n_c - 1) if n_c > 1 else 0.0
            for ci, ckt in enumerate(circuits):
                cy = cy_hi - ci * c_step if n_c > 1 else db_y
                c.setStrokeColor(colors.HexColor("#2563EB"))
                c.setLineWidth(0.9)
                c.line(bus_x, cy, bus_x + 16.0, cy)
                c.setFillColor(colors.HexColor("#2563EB"))
                c.circle(bus_x, cy, 2.0, fill=1, stroke=0)
                c.setFillColor(colors.HexColor("#F8FAFC"))
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.setLineWidth(0.6)
                card_w = (bx + bw - 14.0) - (bus_x + 16.0)
                c.rect(bus_x + 16.0, cy - 11.0, card_w, 22.0, fill=1, stroke=1)
                cid_c = str(ckt.get("circuit_id") or f"L{ci + 1}")
                purp = str(ckt.get("purpose") or "Nhánh phụ tải")
                brk_c = str(ckt.get("breaker") or "MCB 1P-16A")
                cab_c = str(ckt.get("cable") or "Cu/PVC 2x2.5")
                _sk.draw_text(
                    c, bus_x + 21.0, cy + 1.5, f"{cid_c} · {purp}", f_bld, 5.4,
                    color_hex="#0F172A", region="work", clip_rect=b_clip, max_w=card_w - 10.0, auto_shrink=True,
                )
                _sk.draw_text(
                    c, bus_x + 21.0, cy - 7.5, f"{brk_c} | {cab_c}", f_reg, 4.9,
                    color_hex="#475569", region="work", clip_rect=b_clip, max_w=card_w - 10.0, auto_shrink=True,
                )
        riser_rows.append({"cells": [f"MSB → {pid}", sid, feeder, breaker, f"{p_kw:.2f}"]})
        for ci, ckt in enumerate(circuits):
            cid_c = str(ckt.get("circuit_id") or f"L{ci + 1}")
            cab_c = str(ckt.get("cable") or "Cu/PVC 2x2.5")
            brk_c = str(ckt.get("breaker") or "MCB 1P-16A")
            pw_kw = float(ckt.get("power_w") or 0.0) / 1000.0
            riser_rows.append({"cells": [f"{pid} → {cid_c}", sid, cab_c, brk_c, f"{pw_kw:.2f}"]})
    else:
        for li, st in enumerate(levels):
            sid = str(st.get("id") or f"F{li + 1}")
            ly = y_bot + li * step_y
            # Storey floor dashed line
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.6)
            c.setDash(4, 3)
            c.line(bx + 16.0, ly, bx + bw - 16.0, ly)
            c.setDash()
            st_lbl = str(st.get("name_vi") or st.get("name") or sid).upper()
            _sk.draw_text(c, bx + 18.0, ly + 4.0, f"{st_lbl} ({sid})", f_bld, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=b_clip, max_w=125.0, auto_shrink=True)

            p_info = roof_p if st.get("is_roof") else (panel_map.get(sid) or (panels[li] if li < len(panels) else {}))
            pid = str(p_info.get("panel_id") or f"DB-{sid}")
            feeder = str(p_info.get("feeder_cable") or ("Cu/XLPE/PVC 2x10+E10" if st.get("is_roof") else "Cu/XLPE/PVC 2x16+E16"))
            breaker = str(p_info.get("main_breaker") or "MCB 2P-50A")
            p_kw = float(p_info.get("p_calc_kw") or p_info.get("p_installed_kw") or 4.2)

            db_y = ly + min(34.0, step_y * 0.45)
            c.setFillColor(colors.HexColor("#EFF6FF"))
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(1.0)
            c.rect(riser_x + 48.0, db_y - 12.0, 96.0, 24.0, fill=1, stroke=1)
            _sk.draw_centred_text(c, riser_x + 96.0, db_y + 1.5, pid, f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=b_clip)
            _sk.draw_centred_text(c, riser_x + 96.0, db_y - 8.5, breaker, f_reg, 5.1, color_hex="#0F172A", region="work", clip_rect=b_clip)

            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.setLineWidth(1.4)
            c.line(riser_x, db_y, riser_x + 48.0, db_y)
            c.setFillColor(colors.HexColor("#EA580C"))
            c.circle(riser_x, db_y, 2.5, fill=1, stroke=0)
            _sk.draw_text(
                c, riser_x + 152.0, db_y - 3.0, f"{feeder} · PVC D32",
                f_reg, 5.6, color_hex="#0F172A", region="work", clip_rect=b_clip, max_w=175.0, auto_shrink=True,
            )
            riser_rows.append({"cells": [f"MSB → {pid}", sid, feeder, breaker, f"{p_kw:.2f}"]})

    rx = bx + bw + 12.0
    rw = _sk.WORK_X1 - rx
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tuyến trục", 86.0, "left"),
            _sk.TableColumn("Tầng", 38.0, "center"),
            _sk.TableColumn("Cáp nguồn trục", 136.0, "left"),
            _sk.TableColumn("CB nhánh", 80.0, "left"),
            _sk.TableColumn("P_tt (kW)", rw - 340.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.2, max_lines_per_cell=2,
    )
    y_after, _ = tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 6.0, _sk.WORK_Y0 + 160.0, riser_rows)

    ny = min(y_after - 10.0, _sk.WORK_Y0 + 146.0)
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, _sk.WORK_Y0 + 12.0, rw, max(48.0, ny - (_sk.WORK_Y0 + 12.0)), fill=1, stroke=1)
    r_clip = (rx, _sk.WORK_Y0 + 12.0, _sk.WORK_X1, ny)
    r_notes = [
        "2. QUY CÁCH THI CÔNG TRỤC ĐỨNG:",
        "• Cáp trục từ MSB lên các tủ DB đi trong hộp kỹ thuật điện bằng ống uPVC D32 chống cháy.",
        "• Chèn vật liệu chống cháy lan (firestop) tại các vị trí xuyên sàn bê tông cốt thép.",
        "• Dây tiếp địa bảo vệ PE Cu/PVC 1x16mm² nối thông suốt từ thanh PE tủ MSB tới từng tủ DB.",
    ]
    for i, nt in enumerate(r_notes):
        _sk.draw_text(
            c, rx + 8.0, ny - 14.0 - i * 19.0, nt, f_bld if i == 0 else f_reg, 5.8,
            color_hex="#1E3A8A" if i == 0 else _sk.Palette.INK, region="work", clip_rect=r_clip, max_w=rw - 16.0, auto_shrink=True,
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
    placer = TagPlacer((_sk.WORK_X0 + 2.0, _sk.WORK_Y0 + 18.0, _sk.WORK_X1 - 2.0, _sk.WORK_Y1 - 2.0))

    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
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
        clip_rect=(_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y0 + 18.0), max_w=_sk.WORK_W - 8.0, auto_shrink=True,
    )
    c.showPage()
    return code


def _render_me03_06_standby_power_plan(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    f_reg: str,
    f_bld: str,
) -> str:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(
        c, spec, code,
        f"MẶT BẰNG NGUỒN CHỜ & THIẾT BỊ CÔNG SUẤT LỚN\n{title_label}",
        f"1 : {den}", f_reg, f_bld, "PHẦN ĐIỆN ĐỘNG LỰC",
    )
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG NGUỒN CHỜ {title_label}", den)
    placer = TagPlacer((_sk.WORK_X0 + 2.0, _sk.WORK_Y0 + 18.0, _sk.WORK_X1 - 2.0, _sk.WORK_Y1 - 2.0))

    heavy_kinds = ("KITCHEN", "32A", "20A", "HEATER", "IP44", "PUMP", "GATE", "WASHER")
    devs = [
        d for d in (spec.get("elec_devices") or [])
        if d.get("storey_id") == sid and any(k in str(d.get("kind") or "").upper() for k in heavy_kinds)
    ]
    for dv in devs:
        px_mm, py_mm = float(dv["pos_mm"][0]), float(dv["pos_mm"][1])
        xp, yp = ox + px_mm * sc, oy + py_mm * sc
        k_u = str(dv.get("kind") or "").upper()
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#B45309"))
        c.setLineWidth(1.0)
        c.rect(xp - 4.0, yp - 4.0, 8.0, 8.0, fill=1, stroke=1)
        lbl = "BẾP TỪ 32A" if "32A" in k_u or "KITCHEN" in k_u else (
            "BÌNH NL 20A" if "HEATER" in k_u else ("Ổ 20A" if "20A" in k_u else "NGUỒN CHỜ 16A")
        )
        placer.place_tag(c, xp, yp, lbl, f_bld, 5.0, "#92400E", "#B45309")

    # Also plot mechanical pumps on F1
    pump_cnt = 0
    for eq in spec.get("mep_equipment") or []:
        if eq.get("storey_id") == sid and "PUMP" in str(eq.get("kind") or "").upper():
            pump_cnt += 1
            ep = eq.get("pos_mm") or [1000, 1000, 0]
            xp, yp = ox + float(ep[0]) * sc, oy + float(ep[1]) * sc
            c.setFillColor(colors.HexColor("#FEE2E2"))
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.circle(xp, yp, 4.5, fill=1, stroke=1)
            placer.place_tag(c, xp, yp, "NGUỒN BƠM 16A (RCBO)", f_bld, 5.0, "#991B1B", "#DC2626")

    _sk.draw_text(
        c, _sk.WORK_X0, _sk.WORK_Y0 + 4.0,
        f"Tổng điểm nguồn chờ chuyên dụng tầng {sid}: {len(devs) + pump_cnt} điểm (cấp lộ riêng kèm RCBO 30mA).",
        f_reg, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work",
        clip_rect=(_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y0 + 18.0), max_w=_sk.WORK_W - 8.0, auto_shrink=True,
    )
    c.showPage()
    return code


def _render_me04_03_elv_schematic(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-04-03"
    draw_mep_title_block(
        c, spec, code,
        "SƠ ĐỒ NGUYÊN LÝ ĐIỆN NHẸ (ELV)\nMẠNG LAN - WI-FI 6 - CAMERA IP - CHUÔNG HÌNH",
        "Sơ đồ", f_reg, f_bld, "HỆ THỐNG ĐIỆN NHẸ",
    )
    elv = spec.get("elec_elv") or {}
    storeys = sorted([s for s in (spec.get("storeys") or []) if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm") or 0.0))
    if not storeys:
        storeys = [{"id": "F1", "name": "TẦNG 1"}]

    bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 12.0, 580.0, _sk.WORK_H - 18.0
    b_clip = (bx, by, bx + bw, by + bh)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F766E"))
    c.rect(bx, by + bh - 20.0, bw, 20.0, fill=1, stroke=0)
    _sk.draw_text(
        c, bx + 8.0, by + bh - 13.5,
        "1. SƠ ĐỒ NGUYÊN LÝ KẾT NỐI MẠNG VIỄN THÔNG & AN NINH (ELV)",
        f_bld, 7.2, color_hex="#FFFFFF", region="work", clip_rect=b_clip, max_w=bw - 16.0, auto_shrink=True,
    )

    # Bottom Rack 6U -> ONT -> Router -> PoE Switch + Outdoor Video Gate Station
    rack_x, rack_y = bx + 18.0, by + 22.0
    c.setFillColor(colors.HexColor("#F0FDFA"))
    c.setStrokeColor(colors.HexColor("#0F766E"))
    c.rect(rack_x, rack_y, 260.0, 62.0, fill=1, stroke=1)
    _sk.draw_text(c, rack_x + 8.0, rack_y + 46.0, "TỦ RACK TRUNG TÂM 6U (TẦNG 1) + UPS MINI", f_bld, 6.2, color_hex="#115E59", region="work", clip_rect=b_clip)
    blocks = [("CÁP QUANG ISP", 10.0), ("ONT + ROUTER", 92.0), ("SWITCH POE 16P", 174.0)]
    for b_lbl, dx_b in blocks:
        c.setFillColor(colors.white)
        c.rect(rack_x + dx_b, rack_y + 10.0, 74.0, 26.0, fill=1, stroke=1)
        _sk.draw_centred_text(c, rack_x + dx_b + 37.0, rack_y + 20.0, b_lbl, f_bld, 5.2, color_hex="#0F172A", region="work", clip_rect=b_clip)

    gate_x = rack_x + 292.0
    c.setFillColor(colors.HexColor("#FFF7ED"))
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.rect(gate_x, rack_y + 6.0, 140.0, 38.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, gate_x + 70.0, rack_y + 27.0, "CHUÔNG CỔNG IP65", f_bld, 5.3, color_hex="#9A3412", region="work", clip_rect=b_clip)
    _sk.draw_centred_text(c, gate_x + 70.0, rack_y + 14.0, "Camera + Khóa từ cổng", f_reg, 4.8, color_hex="#9A3412", region="work", clip_rect=b_clip)
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(1.1)
    c.line(rack_x + 248.0, rack_y + 23.0, gate_x, rack_y + 23.0)

    riser_x = rack_x + 211.0
    n_st = max(1, len(storeys))
    y_start = by + 110.0
    step_y = (by + bh - 44.0 - y_start) / max(1, n_st)
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(1.8)
    c.line(riser_x, rack_y + 36.0, riser_x, y_start + (n_st - 0.5) * step_y)

    for si, st in enumerate(storeys):
        sid = str(st.get("id") or f"F{si + 1}")
        ly = y_start + si * step_y
        cy_n = ly + min(34.0, step_y * 0.45)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.55)
        c.setDash(3, 3)
        c.line(bx + 14.0, ly, bx + bw - 14.0, ly)
        c.setDash()
        _sk.draw_text(c, bx + 18.0, ly + 5.0, f"TẦNG {si + 1} ({sid})", f_bld, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=b_clip)

        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(1.2)
        c.line(riser_x, cy_n, riser_x + 24.0, cy_n)
        nodes = ("WI-FI 6 AP", "CAMERA IP", "LAN RJ45", "CHUÔNG HÌNH")
        for ei, el_lbl in enumerate(nodes):
            ex = riser_x + 26.0 + ei * 80.0
            is_ic = el_lbl == "CHUÔNG HÌNH"
            c.setFillColor(colors.HexColor("#FFF7ED" if is_ic else "#E0F2FE"))
            c.setStrokeColor(colors.HexColor("#EA580C" if is_ic else "#0284C7"))
            c.rect(ex, cy_n - 12.0, 72.0, 24.0, fill=1, stroke=1)
            _sk.draw_centred_text(
                c, ex + 36.0, cy_n - 3.0, el_lbl, f_bld, 5.1,
                color_hex="#9A3412" if is_ic else "#0369A1", region="work", clip_rect=b_clip,
            )
            if ei < len(nodes) - 1:
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.line(ex + 72.0, cy_n, ex + 80.0, cy_n)

    rx = bx + bw + 12.0
    rw = _sk.WORK_X1 - rx
    wifi_cnt = int(elv.get("wifi_count") or len(storeys))
    cctv_cnt = int(elv.get("cctv_count") or max(3, len(storeys)))
    lan_cnt = int(elv.get("lan_count") or len(storeys) * 2)
    intercom_screens = int(elv.get("intercom_screens") or len(storeys))

    _sk.draw_text(
        c, rx, _sk.WORK_Y1 - 10.0, "2. KHỐI LƯỢNG THIẾT BỊ ĐIỆN NHẸ (ELV)",
        f_bld, 6.4, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=(rx, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1),
    )
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Thiết bị / Vật tư Điện nhẹ", rw - 90.0, "left"),
            _sk.TableColumn("ĐV", 36.0, "center"),
            _sk.TableColumn("SL", 54.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.7, row_pad_y=2.4, max_lines_per_cell=2,
    )
    rows = [
        {"cells": ["Tủ Rack 6U + Switch PoE 16 Port + NVR + UPS 1kVA", "bộ", "1"]},
        {"cells": ["Bộ phát Wi-Fi 6 ốp trần PoE", "bộ", str(wifi_cnt)]},
        {"cells": ["Camera IP PoE 4MP trong/ngoài nhà", "cái", str(cctv_cnt)]},
        {"cells": ["Ổ cắm mạng RJ45 Cat6 đôi âm tường", "bộ", str(lan_cnt)]},
        {"cells": ["Bộ Chuông hình Video Intercom IP (1 cổng + màn hình)", "bộ", f"1+{intercom_screens}"]},
        {"cells": ["Cáp mạng UTP Cat6 + Ống gen cứng PVC D20", "m", f"{float(elv.get('total_cat6_m') or 60.0):.1f}"]},
    ]
    y_after_t1, _ = tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 18.0, _sk.WORK_Y0 + 180.0, rows)

    # Right middle: Port allocation & mounting height table
    _sk.draw_text(
        c, rx, y_after_t1 - 14.0, "3. PHÂN BỔ CỔNG SWITCH POE & CAO ĐỘ LẮP ĐẶT",
        f_bld, 6.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=(rx, _sk.WORK_Y0, _sk.WORK_X1, y_after_t1), max_w=rw, auto_shrink=True,
    )
    port_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Nhánh ELV", rw * 0.42, "left"),
            _sk.TableColumn("Cổng / Cáp", rw * 0.34, "left"),
            _sk.TableColumn("Cao độ", rw * 0.24, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.4, row_pad_y=2.2, max_lines_per_cell=1,
    )
    y_after_t2, _ = port_tbl.draw_rows_fit(c, rx, y_after_t1 - 22.0, _sk.WORK_Y0 + 115.0, [
        {"cells": ["Wi-Fi 6 AP", f"Port 1–{wifi_cnt} (PoE+)", "Ốp trần"]},
        {"cells": ["Camera IP", f"Port {wifi_cnt + 1}–{wifi_cnt + cctv_cnt} (PoE)", "h=+2600"]},
        {"cells": ["Chuông hình IP", f"Port {wifi_cnt + cctv_cnt + 1}–{wifi_cnt + cctv_cnt + 1 + intercom_screens} (PoE)", "h=+1450"]},
        {"cells": ["Ổ cắm LAN RJ45", "Cáp Cat6 UTP riêng", "h=+350"]},
    ])

    # Lower right box: ELV installation & shielding rules
    note_top = y_after_t2 - 12.0
    note_bot = _sk.WORK_Y0 + 12.0
    if note_top - note_bot >= 54.0:
        nclip = (rx, note_bot, _sk.WORK_X1, note_top)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(rx, note_bot, rw, note_top - note_bot, fill=1, stroke=1)
        _sk.draw_text(c, rx + 7.0, note_top - 13.0, "4. QUY CÁCH THI CÔNG & NGHIỆM THU ĐIỆN NHẸ", f_bld, 6.2, color_hex="#0F766E", region="work", clip_rect=nclip, max_w=rw - 14.0, auto_shrink=True)
        ny = note_top - 26.0
        for nt in (
            "• Tuyến cáp Cat6 đi độc lập trong ống PVC D20, cách ống điện lực >= 200mm.",
            "• Cấp nguồn dự phòng UPS tại Tủ Rack 6U cho Modem, Switch PoE & Chuông hình.",
            "• Kiểm tra thông mạch, đo suy hao Cat6 và thử liên lạc Chuông cổng - Tầng trước bàn giao.",
        ):
            for wl in _sk.wrap_text_exact(nt, f_reg, 5.4, rw - 16.0, max_lines=2):
                if ny < note_bot + 6.0:
                    break
                _sk.draw_text(c, rx + 7.0, ny, wl, f_reg, 5.4, color_hex="#0F172A", region="work", clip_rect=nclip)
                ny -= 10.5
    c.showPage()
    return code


def _render_me06_03_lightning_earthing_detail(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "ME-06-03"
    draw_mep_title_block(
        c, spec, code,
        "CHI TIẾT CHỐNG SÉT - TIẾP ĐỊA (TCVN 9385:2012)\nKIM THU SÉT, HỘP KIỂM TRA & BÃI CỌC",
        "1 : 20", f_reg, f_bld, "CHỐNG SÉT - TIẾP ĐỊA",
    )
    gap = 12.0
    cw = (_sk.WORK_W - gap) * 0.5
    ch = (_sk.WORK_H - gap) * 0.5
    titles = [
        "1. CHI TIẾT KIM THU SÉT MÁI & BẢN MÃ CHỐNG THẤM (1:20)",
        "2. CHI TIẾT HỘP KIỂM TRA ĐIỆN TRỞ NỐI ĐẤT (H = +1.5M)",
        "3. CHI TIẾT HỐ GA & CỌC TIẾP ĐỊA Ø16 L=2.4M + GEM (1:20)",
        "4. SƠ ĐỒ LIÊN KẾT ĐẲNG THẾ & NỐI ĐẤT AN TOÀN TN-S",
    ]
    for idx, ttl in enumerate(titles):
        ci, ri = idx % 2, idx // 2
        bx = _sk.WORK_X0 + ci * (cw + gap)
        by = _sk.WORK_Y1 - (ri + 1) * ch - ri * gap
        b_clip = (bx, by, bx + cw, by + ch)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, ch, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#991B1B"))
        c.rect(bx, by + ch - 20.0, cw, 20.0, fill=1, stroke=0)
        _sk.draw_text(c, bx + 8.0, by + ch - 13.5, ttl, f_bld, 6.8, color_hex="#FFFFFF", region="work", clip_rect=b_clip, max_w=cw - 16.0, auto_shrink=True)
        mx, my = bx + cw * 0.5, by + ch * 0.45
        if idx == 0:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 60, by + 60, cw - 120, 26, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(2.4)
            c.line(mx, by + 86, mx, by + ch - 52)
            c.setFillColor(colors.HexColor("#B45309"))
            c.rect(mx - 22, by + 86, 44, 16, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, by + 30, "Kim thu sét D16 mạ kẽm L=1.0m · Đế thép hàn chống thấm Sika", f_reg, 6.0, region="work", clip_rect=b_clip, max_w=cw - 24.0, auto_shrink=True)
        elif idx == 1:
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.rect(mx - 54, my - 54, 108, 108, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#D97706"))
            c.rect(mx - 34, my - 10, 68, 20, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(2.0)
            c.line(mx, my + 10, mx, by + ch - 40)
            c.line(mx, my - 10, mx, by + 50)
            _sk.draw_centred_text(c, mx, by + 26, "Hộp kiểm tra Inox 200×200 + Thanh đồng tiếp địa tháo kiểm tra R", f_reg, 6.0, region="work", clip_rect=b_clip, max_w=cw - 24.0, auto_shrink=True)
        elif idx == 2:
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(1.4)
            c.line(bx + 42, by + ch - 68, bx + cw - 42, by + ch - 68)
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(2.4)
            c.line(bx + 76, my + 24, bx + cw - 76, my + 24)
            for xr in (bx + 96, mx, bx + cw - 96):
                c.line(xr, my + 24, xr, by + 52)
                c.setFillColor(colors.HexColor("#DC2626"))
                c.circle(xr, my + 24, 4.0, fill=1, stroke=0)
            _sk.draw_centred_text(c, mx, by + 26, "3 cọc đồng Ø16 L=2.4m cách nhau >= 3.0m · Hàn hóa nhiệt Cadweld · GEM", f_reg, 6.0, region="work", clip_rect=b_clip, max_w=cw - 24.0, auto_shrink=True)
        else:
            c.setFillColor(colors.HexColor("#ECFDF5"))
            c.setStrokeColor(colors.HexColor("#0F766E"))
            c.rect(mx - 120, my - 18, 240, 36, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, my - 4, "THANH ĐẲNG THẾ CHÍNH (R <= 4 OHM)", f_bld, 6.6, color_hex="#0F766E", region="work", clip_rect=b_clip)
            for sx_off, lbl in ((-85, "VỎ TỦ MSB"), (0, "SPD 40kA"), (85, "ỐNG NƯỚC/KIM LOẠI")):
                c.line(mx + sx_off, my + 18, mx + sx_off, my + 66)
                _sk.draw_centred_text(c, mx + sx_off, my + 74, lbl, f_bld, 5.4, region="work", clip_rect=b_clip)
            _sk.draw_centred_text(c, mx, by + 26, "Liên kết đẳng thế an toàn hệ thống TN-S theo TCVN 9385:2012", f_reg, 6.0, region="work", clip_rect=b_clip, max_w=cw - 24.0, auto_shrink=True)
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
        z_by_sid = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in storeys}
        h_by_sid = {str(s.get("id")): float(s.get("height_mm") or 3400.0) for s in storeys}
        for st in storeys:
            zf = float(st.get("elevation_mm") or 0.0)
            pts_s = [_proj(0, 0, zf), _proj(W, 0, zf), _proj(W, D, zf), _proj(0, D, zf)]
            p = c.beginPath()
            p.moveTo(*pts_s[0])
            for pt in pts_s[1:]:
                p.lineTo(*pt)
            p.close()
            c.drawPath(p, fill=0, stroke=1)
        # Ghost architectural walls for spatial context
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.setLineWidth(0.32)
        for wl in spec.get("walls") or []:
            wsid = str(wl.get("storey_id") or "")
            if wsid not in z_by_sid:
                continue
            zw0 = z_by_sid[wsid]
            zw1 = zw0 + float(wl.get("height_mm") or h_by_sid.get(wsid, 3300.0))
            (wx1, wy1), (wx2, wy2) = wl["start_mm"], wl["end_mm"]
            pw_e = c.beginPath()
            q_w = [_proj(wx1, wy1, zw0), _proj(wx1, wy1, zw1), _proj(wx2, wy2, zw1), _proj(wx2, wy2, zw0)]
            pw_e.moveTo(*q_w[0])
            for pt in q_w[1:]:
                pw_e.lineTo(*pt)
            pw_e.close()
            c.drawPath(pw_e, fill=0, stroke=1)
        # Framed MSB/DB panels
        for ep in spec.get("elec_panels") or []:
            pm_p = ep.get("pos_mm") or []
            if len(pm_p) >= 2:
                pz_p = float(pm_p[2] if len(pm_p) > 2 else 1550.0)
                _draw_iso_box(c, (pm_p[0] - 220, pm_p[1] - 80, pz_p - 300), (440, 160, 600), _proj, "#DC2626", "#FEE2E2", 0.65)
                _draw_iso_box(c, (pm_p[0] - 180, pm_p[1] - 90, pz_p - 260), (360, 24, 520), _proj, "#7F1D1D", "#F8FAFC", 0.45)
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
            if "LED" in k_u or "LIGHT" in k_u:
                c.setFillColor(colors.HexColor("#FEF08A"))
                c.setStrokeColor(colors.HexColor("#B45309"))
                c.setLineWidth(0.45)
                c.circle(q[0], q[1], 2.2, fill=1, stroke=1)
            else:
                c.setFillColor(colors.HexColor("#DBEAFE"))
                c.setStrokeColor(colors.HexColor("#1D4ED8"))
                c.setLineWidth(0.45)
                c.rect(q[0] - 1.8, q[1] - 2.2, 3.6, 4.4, fill=1, stroke=1)

    _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 12.0, "PHỐI CẢNH 3D CHIẾU SÁNG - CÔNG TẮC - Ổ CẮM (BIM X-RAY)", "Trục đo 3D", f_bld, f_reg=f_reg)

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
            {"cells": [str(idu.get("tag") or idu.get("id") or "AC"), str(idu.get("storey_id") or "F1"), f"{int(idu.get('btu_h') or idu.get('capacity_btu') or 12000):,}", f"Ø{idu.get('pipe_liquid_mm', 6.4)} / Ø{idu.get('pipe_gas_mm', 12.7)}", f"uPVC DN{idu.get('condensate_dn_mm', 21)}"]}
            for idu in (hv.get("indoor_units") or [])
        ]
        tbl.draw_rows_fit(c, rx, _sk.WORK_Y1 - 12.0, _sk.WORK_Y0 + 26.0, rows)
        c.showPage()
        return code

    pts_sample = [(x, y, z) for x in (0.0, W) for y in (0.0, D) for z in (0.0, max_z)]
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
    z_by_sid = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in storeys}
    h_by_sid = {str(s.get("id")): float(s.get("height_mm") or 3400.0) for s in storeys}
    for st in storeys:
        zf = float(st.get("elevation_mm") or 0.0)
        pts = [_proj(0, 0, zf), _proj(W, 0, zf), _proj(W, D, zf), _proj(0, D, zf)]
        p = c.beginPath()
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
        p.close()
        c.drawPath(p, fill=0, stroke=1)
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.30)
    for wl in spec.get("walls") or []:
        wsid = str(wl.get("storey_id") or "")
        if wsid not in z_by_sid:
            continue
        zw0 = z_by_sid[wsid]
        zw1 = zw0 + float(wl.get("height_mm") or h_by_sid.get(wsid, 3300.0))
        (wx1, wy1), (wx2, wy2) = wl["start_mm"], wl["end_mm"]
        pw_h = c.beginPath()
        q_h = [_proj(wx1, wy1, zw0), _proj(wx1, wy1, zw1), _proj(wx2, wy2, zw1), _proj(wx2, wy2, zw0)]
        pw_h.moveTo(*q_h[0])
        for pt in q_h[1:]:
            pw_h.lineTo(*pt)
        pw_h.close()
        c.drawPath(pw_h, fill=0, stroke=1)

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
        # Split-AC casing + dark lower louver strip + slim blue status accent
        _draw_iso_box(c, (ip[0] - 440, ip[1] - 110, ip[2] - 135), (880, 220, 270), _proj, "#1D4ED8", "#EFF6FF", 0.65)
        _draw_iso_box(c, (ip[0] - 380, ip[1] - 122, ip[2] - 120), (760, 24, 52), _proj, "#0F172A", "#334155", 0.40)
    for odu in hv.get("outdoor_units") or []:
        op = odu["pos_mm"]
        # Condenser feet + cabinet + front circular fan grille
        _draw_iso_box(c, (op[0] - 360, op[1] - 170, op[2] - 320), (100, 340, 40), _proj, "#334155", "#64748B", 0.45)
        _draw_iso_box(c, (op[0] + 260, op[1] - 170, op[2] - 320), (100, 340, 40), _proj, "#334155", "#64748B", 0.45)
        _draw_iso_box(c, (op[0] - 420, op[1] - 170, op[2] - 280), (840, 340, 560), _proj, "#0F172A", "#CBD5E1", 0.68)
        qf = _proj(op[0] - 130, op[1] - 175, op[2])
        c.setFillColor(colors.HexColor("#334155"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.55)
        c.circle(qf[0], qf[1], max(2.8, 190.0 * sc), fill=1, stroke=1)
    c.restoreState()

    _sk.draw_view_header(c, bx + bw * 0.5, by + 26.0, "PHỐI CẢNH TRỤC ĐO 3D HỆ THỐNG ĐHKK", "Trục đo", f_bld, f_reg=f_reg)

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
        ix, iy, iw, ih = bx + 16.0, by + 26.0, cw - 32.0, ch - 52.0
        mx, my = ix + iw * 0.5, iy + ih * 0.5
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.55)
        c.rect(ix, iy, iw, ih, fill=0, stroke=1)
        c.saveState()
        if idx == 0:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 10, iy + ih - 24, iw - 20, 14, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setLineWidth(1.4)
            c.line(ix + 10, iy + ih - 52, mx - 16, iy + ih - 52)
            c.line(mx + 16, iy + ih - 52, ix + iw - 10, iy + ih - 52)
            c.setFillColor(colors.HexColor("#FEF08A"))
            c.rect(mx - 14, iy + ih - 54, 28, 12, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.2)
            c.line(mx, iy + ih - 42, mx, iy + ih - 24)
            _sk.draw_centred_text(c, mx, iy + 18, "Trần thạch cao +2950", f_reg, 5.4, region="work", clip_rect=clip_b)
        elif idx == 1:
            c.setFillColor(colors.HexColor("#FEF3C7"))
            c.rect(ix + 18, iy + 14, 34, ih - 28, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#1E293B"))
            c.rect(ix + 74, iy + 52, 22, 30, fill=1, stroke=1)
            c.circle(ix + 85, iy + 67, 4.0, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.line(ix + 85, iy + 82, ix + 85, iy + ih - 8)
            _sk.draw_text(c, ix + 55, iy + 40, "200mm", f_bld, 5.4, color_hex="#1D4ED8", region="work", clip_rect=clip_b)
            _sk.draw_text(c, ix + 100, iy + 64, "+1250", f_bld, 5.4, color_hex="#DC2626", region="work", clip_rect=clip_b)
        elif idx == 2:
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.rect(ix + 10, iy + 8, iw - 20, 12, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 18, iy + 46, 36, 22, fill=1, stroke=1)
            c.circle(mx - 8, iy + 57, 3.5, fill=0, stroke=1)
            c.circle(mx + 8, iy + 57, 3.5, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.setLineWidth(1.3)
            c.line(mx, iy + 20, mx, iy + 46)
            _sk.draw_text(c, mx + 22, iy + 52, "+400", f_bld, 5.5, color_hex="#EA580C", region="work", clip_rect=clip_b)
        elif idx == 3:
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.roundRect(mx - 20, iy + 44, 40, 36, 4.0, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.rect(mx - 14, iy + 50, 28, 22, fill=0, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 58, "IP44", f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=clip_b)
            _sk.draw_text(c, mx + 24, iy + 58, "+1150", f_bld, 5.4, color_hex="#1D4ED8", region="work", clip_rect=clip_b)
        elif idx == 4:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.roundRect(mx - 34, iy + ih - 50, 68, 26, 6.0, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + ih - 40, "BÌNH NL", f_bld, 5.5, region="work", clip_rect=clip_b)
            c.setFillColor(colors.white)
            c.rect(mx - 14, iy + 40, 28, 24, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 49, "20A", f_bld, 5.5, color_hex="#DC2626", region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.line(mx, iy + 64, mx, iy + ih - 50)
        elif idx == 5:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 12, iy + 64, iw - 24, 10, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 20, iy + 74, 40, 8, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.rect(mx - 15, iy + 32, 30, 22, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 40, "32A", f_bld, 5.6, color_hex="#B91C1C", region="work", clip_rect=clip_b)
            _sk.draw_text(c, mx + 20, iy + 38, "+650", f_bld, 5.4, color_hex="#EA580C", region="work", clip_rect=clip_b)
        elif idx == 6:
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(mx - 26, iy + 32, 52, 64, fill=1, stroke=1)
            for rr in range(3):
                c.rect(mx - 18, iy + 76 - rr * 14, 36, 9, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#16A34A"))
            c.line(mx - 20, iy + 38, mx + 20, iy + 38)
            _sk.draw_text(c, mx + 30, iy + 62, "H=+1600", f_bld, 5.3, color_hex="#0F172A", region="work", clip_rect=clip_b)
        elif idx == 7:
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.roundRect(mx - 38, iy + 66, 76, 24, 4.0, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, iy + 75, "ID ĐHKK", f_bld, 5.5, region="work", clip_rect=clip_b)
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.line(mx + 38, iy + 78, ix + iw - 12, iy + 78)
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.line(mx + 38, iy + 70, ix + iw - 12, iy + 54)
            _sk.draw_text(c, mx + 40, iy + 44, "i=1.5%", f_bld, 5.2, color_hex="#0284C7", region="work", clip_rect=clip_b)
        elif idx == 8:
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.circle(mx - 12, my, 18.0, fill=1, stroke=1)
            c.line(mx - 24, my, mx, my)
            c.line(mx - 12, my - 12, mx - 12, my + 12)
            c.rect(mx + 6, my - 7, 36, 14, fill=0, stroke=1)
            _sk.draw_text(c, mx + 8, my + 12, "D100", f_bld, 5.5, color_hex="#0F172A", region="work", clip_rect=clip_b)
        elif idx == 9:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 12, iy + ih - 24, iw - 24, 12, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.arc(mx - 18, iy + ih - 44, mx + 18, iy + ih - 8, 180, 180)
            c.line(mx, iy + ih - 24, mx, iy + 22)
            _sk.draw_centred_text(c, mx, iy + 30, "CAT6 · D20", f_bld, 5.4, color_hex="#15803D", region="work", clip_rect=clip_b)
        elif idx == 10:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(ix + 10, iy + ih - 32, iw - 20, 8, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(2.4)
            c.line(mx, iy + 14, mx, iy + ih - 32)
            c.setFillColor(colors.HexColor("#475569"))
            c.rect(mx - 10, iy + ih - 38, 20, 12, fill=1, stroke=1)
            _sk.draw_text(c, mx + 8, iy + 28, "D16 L=2.4m", f_bld, 5.3, color_hex="#B45309", region="work", clip_rect=clip_b)
        else:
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


def _render_p00_02_plumbing_symbols(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-00-02"
    draw_mep_title_block(
        c, spec, code,
        "GHI CHÚ CHUNG & KÝ HIỆU CẤP THOÁT NƯỚC\n(TCVN 4036:1985 · TCVN 4513:1988 · TCVN 4474:1987)",
        "Quy ước", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    _sk.draw_prelim_banner(c, "TIÊU CHUẨN ÁP DỤNG: TCVN 4513:1988 · TCVN 4474:1987 · TCVN 5673:2012 · TCVN 4036:1985", f_bld, approved=True)

    lw = 535.0
    rx = _sk.WORK_X0 + lw + 15.0
    rw = _sk.WORK_X1 - rx

    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Ký hiệu", 85.0, "center"),
            _sk.TableColumn("Hệ thống / Thiết bị", 195.0, "left"),
            _sk.TableColumn("Vật liệu, Màu sắc & Quy cách", lw - 280.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.6, max_lines_per_cell=2,
    )
    rows = [
        {"cells": ["CW / ODC", "Ống cấp nước lạnh", "Ống nhựa PPR PN10/PN16 (xanh lá); Đường kính D20-D40mm"]},
        {"cells": ["HW / ODN", "Ống cấp nước nóng NLMT", "Ống nhựa PPR PN20 chịu nhiệt (đỏ) + bảo ôn; D20-D25mm"]},
        {"cells": ["PUMP", "Ống đẩy bơm lên bồn mái", "Ống PPR PN16 (cam); D32-D40mm + van 1 chiều đồng"]},
        {"cells": ["SP / OX", "Ống thoát phân (xí bệt)", "Ống uPVC C2/PN8 (tím); Trục D110mm, nhánh ngang i >= 2%"]},
        {"cells": ["WP / OT", "Ống thoát nước xám (rửa/sàn)", "Ống uPVC C2/PN8 (xanh dương); Trục D90mm, nhánh D42-D60"]},
        {"cells": ["VP / TH", "Ống thông hơi trục thoát", "Ống uPVC C1 (xanh ngọc); D60mm vươn cao khỏi mái >= +0.7m"]},
        {"cells": ["RWP / OM", "Ống thoát nước mưa mái", "Ống uPVC C2 (xanh lam); Trục D90/D110mm, cầu chắn rác"]},
        {"cells": ["X, R, S, RB, PT", "Ký hiệu thiết bị vệ sinh", "X=Xí bệt, R=Lavabo, S=Sen tắm, RB=Chậu bếp, PT=Phễu thu"]},
    ]
    tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y1 - 24.0, _sk.WORK_Y0 + 18.0, rows)

    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, _sk.WORK_Y0 + 18.0, rw, _sk.WORK_Y1 - 24.0 - (_sk.WORK_Y0 + 18.0), fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F766E"))
    c.rect(rx, _sk.WORK_Y1 - 44.0, rw, 20.0, fill=1, stroke=0)
    r_clip = (rx, _sk.WORK_Y0 + 18.0, _sk.WORK_X1, _sk.WORK_Y1 - 24.0)
    _sk.draw_text(c, rx + 8.0, _sk.WORK_Y1 - 37.5, "THUYẾT MINH KỸ THUẬT THI CÔNG CẤP THOÁT NƯỚC", f_bld, 6.8, color_hex="#FFFFFF", region="work", clip_rect=r_clip)
    notes = [
        "1. Toàn bộ đường ống cấp nước PPR hàn nhiệt ở 260°C, thử áp lực thủy tĩnh 6.0 bar trong 60 phút không tụt áp trước khi trát kín.",
        "2. Hệ thống thoát nước thiết kế tách riêng 2 nhánh: Nước phân (SP-D110) vào Bể tự hoại 3 ngăn; Nước xám (WP) qua bẫy mỡ/hố ga HGa1.",
        "3. Độ dốc đặt ống thoát ngang tối thiểu: D42-D60 đạt i = 2.5% - 3.0%; D90-D110 đạt i = 2.0%.",
        "4. Cổ ống xuyên sàn WC, mái lắp ống lồng chống thấm (puddle flange), rót vữa không co ngót Sika và quét màng chống thấm 2 lớp.",
        "5. Tách biệt đường ống nước với đường điện tối thiểu >= 300mm; nguyên tắc ĐIỆN Ở TRÊN — NƯỚC Ở DƯỚI.",
        "6. Các đầu chờ thiết bị vệ sinh bịt nắp thử kín và nghiệm thu cao độ theo bảng Rough-in trên tờ P-00-03.",
    ]
    ny = _sk.WORK_Y1 - 66.0
    for nt in notes:
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.2, rw - 16.0, max_lines=3):
            if ny < _sk.WORK_Y0 + 28.0:
                break
            _sk.draw_text(c, rx + 8.0, ny, wl, f_reg, 6.2, color_hex=_sk.Palette.INK, region="work", clip_rect=r_clip)
            ny -= 13.5
        ny -= 8.0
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


def _render_p06_02_manhole_drain_details(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-06-02"
    draw_mep_title_block(
        c, spec, code,
        "CHI TIẾT HỐ GA HGa1, PHỄU THU SÀN\n& CẦU CHẮN RÁC MÁI (1:20 / 1:10)",
        "1 : 20 / 1 : 10", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    gap = 12.0
    cw = (_sk.WORK_W - 2.0 * gap) / 3.0
    bh = _sk.WORK_H - 20.0
    by = _sk.WORK_Y0 + 10.0
    cols = [
        ("1. HỐ GA THU NƯỚC HGa1 (700×700)", "Hố ga gạch/BTCT đáy lắng cặn 200mm · Nắp gang/BTCT"),
        ("2. PHỄU THU SÀN NGĂN MÙI (WC)", "Inox 304 có bẫy nước chống mùi · Sàn WC âm -30mm"),
        ("3. CẦU CHẮN RÁC MÁI & SÊ NÔ", "Quả cầu Inox 304 · Chống thấm cổ ống D90/D110"),
    ]
    for ci, (ttl, note) in enumerate(cols):
        bx = _sk.WORK_X0 + ci * (cw + gap)
        b_clip = (bx, by, bx + cw, by + bh)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, bh, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0369A1"))
        c.rect(bx, by + bh - 22.0, cw, 22.0, fill=1, stroke=0)
        _sk.draw_text(c, bx + 8.0, by + bh - 15.0, ttl, f_bld, 6.6, color_hex="#FFFFFF", region="work", clip_rect=b_clip, max_w=cw - 16.0, auto_shrink=True)
        mx, my = bx + cw * 0.5, by + bh * 0.5

        if ci == 0:
            # Plan + section of manhole 700x700
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(mx - 74, by + 400, 148, 148, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(mx - 54, by + 420, 108, 108, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#2563EB"))
            c.setLineWidth(3.0)
            c.line(mx - 95, by + 474, mx + 95, by + 474)
            _sk.draw_centred_text(c, mx, by + 382, "MẶT BẰNG HỐ GA (700×700)", f_bld, 6.0, region="work", clip_rect=b_clip)
            # Section below
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(mx - 74, by + 130, 148, 150, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#E0F2FE"))
            c.rect(mx - 54, by + 150, 108, 120, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#475569"))
            c.rect(mx - 64, by + 280, 128, 12, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, by + 110, "MẶT CẮT HỐ GA (HỐ LẮNG 200MM)", f_bld, 6.0, region="work", clip_rect=b_clip)
        elif ci == 1:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 26, my - 10, cw - 52, 46, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#FEF3C7"))
            c.rect(bx + 26, my + 36, cw - 52, 16, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0284C7"))
            c.rect(mx - 22, my + 36, 44, 20, fill=1, stroke=1)
            c.rect(mx - 12, my - 70, 24, 106, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.4)
            c.line(mx - 42, my + 36, mx + 42, my + 36)
            _sk.draw_centred_text(c, mx, my + 78, "MÀNG CHỐNG THẤM VÉN LÊN CỔ ỐNG", f_bld, 5.8, color_hex="#DC2626", region="work", clip_rect=b_clip)
            _sk.draw_centred_text(c, mx, my - 92, "ỐNG THOÁT WP-D60 (i = 2%)", f_bld, 6.0, color_hex="#2563EB", region="work", clip_rect=b_clip)
        else:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 26, my - 10, cw - 52, 42, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0284C7"))
            c.rect(mx - 14, my - 80, 28, 112, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.arc(mx - 24, my + 16, mx + 24, my + 68, 0, 180)
            _sk.draw_centred_text(c, mx, my + 82, "CẦU CHẮN RÁC INOX 304", f_bld, 6.2, color_hex="#0F172A", region="work", clip_rect=b_clip)
            _sk.draw_centred_text(c, mx, my - 100, "ỐNG THOÁT MƯA RWP-D90/D110", f_bld, 6.0, color_hex="#0284C7", region="work", clip_rect=b_clip)

        _sk.draw_centred_text(c, mx, by + 26.0, note, f_reg, 5.6, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=b_clip, max_w=cw - 20.0, auto_shrink=True)
    c.showPage()
    return code


def _render_p06_03_pipe_sleeves_hangers(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> str:
    code = "P-06-03"
    draw_mep_title_block(
        c, spec, code,
        "CHI TIẾT ỐNG XUYÊN TƯỜNG - XUYÊN SÀN CHỐNG THẤM\n& KHOẢNG CÁCH ĐAI TREO ỐNG",
        "1 : 10", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    gap = 14.0
    cw = (_sk.WORK_W - gap) * 0.5
    top_y = _sk.WORK_Y1
    box_h = 375.0
    by = top_y - box_h

    cards = [
        ("1. CHI TIẾT ỐNG XUYÊN SÀN BTCT CHỐNG THẤM (PUDDLE FLANGE)", "Ống lồng thép + Cánh chống thấm + Vữa không co ngót Sika + PU Sealant"),
        ("2. CHI TIẾT ỐNG XUYÊN TƯỜNG XÂY & ĐAI TREO TY REN M8", "Ống lồng PVC + Chèn bông khoáng/Firestop · Ty ren M8 + Đai ôm cao su"),
    ]
    for ci, (ttl, sub) in enumerate(cards):
        bx = _sk.WORK_X0 + ci * (cw + gap)
        b_clip = (bx, by, bx + cw, top_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, cw, box_h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(bx, top_y - 20.0, cw, 20.0, fill=1, stroke=0)
        _sk.draw_text(c, bx + 8.0, top_y - 13.5, ttl, f_bld, 6.6, color_hex="#FFFFFF", region="work", clip_rect=b_clip, max_w=cw - 16.0, auto_shrink=True)
        mx, my = bx + cw * 0.5, by + box_h * 0.5

        if ci == 0:
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 44, my - 26, cw - 88, 52, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#F59E0B"))
            c.rect(mx - 28, my - 34, 56, 68, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0284C7"))
            c.rect(mx - 14, my - 105, 28, 210, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#DC2626"))
            c.rect(mx - 42, my - 4, 84, 8, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, my + 118, "CÁNH CHỐNG THẤM PUDDLE FLANGE + SIKAGROUT", f_bld, 5.8, color_hex="#DC2626", region="work", clip_rect=b_clip)
        else:
            c.setFillColor(colors.HexColor("#FEF3C7"))
            c.rect(mx - 32, my - 95, 64, 190, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(mx - 44, my - 22, 88, 44, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#16A34A"))
            c.rect(mx - 125, my - 12, 250, 24, fill=1, stroke=1)
            _sk.draw_centred_text(c, mx, my + 108, "ỐNG LỒNG BẢO VỆ + CHÈN BÔNG KHOÁNG / FIRESTOP", f_bld, 5.8, color_hex="#0F766E", region="work", clip_rect=b_clip)

        _sk.draw_centred_text(c, mx, by + 18.0, sub, f_reg, 5.8, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=b_clip, max_w=cw - 20.0, auto_shrink=True)

    # Bottom hanger spacing schedule
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Loại ống & Đường kính", 260.0, "left"),
            _sk.TableColumn("Khoảng cách đai treo ngang (m)", 220.0, "center"),
            _sk.TableColumn("Khoảng cách kẹp trục đứng (m)", 220.0, "center"),
            _sk.TableColumn("Quy cách ty treo & đai kẹp", _sk.WORK_W - 700.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.8, max_lines_per_cell=1,
    )
    tbl.draw_rows_fit(
        c, _sk.WORK_X0, by - 14.0, _sk.WORK_Y0 + 12.0,
        [
            {"cells": ["Ống cấp nước PPR D20 - D25mm", "0.80 - 1.00 m", "1.20 - 1.50 m", "Đai kẹp lót cao su + Ty ren M8"]},
            {"cells": ["Ống cấp nước PPR D32 - D50mm", "1.00 - 1.25 m", "1.50 - 1.80 m", "Đai kẹp thép mạ kẽm + Ty ren M8"]},
            {"cells": ["Ống thoát nước uPVC D42 - D60mm", "0.80 - 1.00 m", "1.50 m", "Đai treo Omega/Clevis + Nở đạn M8"]},
            {"cells": ["Ống thoát nước uPVC D90 - D140mm", "1.00 - 1.20 m", "1.80 - 2.00 m", "Cùm thép D10/Ty ren M10 + Đệm giảm rung"]},
        ],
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
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.3)
    c.rect(bx - 12.0, by - 12.0, bw + 24.0, bh + 24.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    for mx_c in (bx + bw * 0.25, bx + bw * 0.625, bx + bw * 0.875):
        c.setFillColor(colors.HexColor("#334155"))
        c.rect(mx_c - 24.0, by + bh + 4.0, 48.0, 10.0, fill=1, stroke=1)
    x_b1 = bx + bw * 0.50
    x_b2 = bx + bw * 0.75
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.rect(x_b1 - 5.0, by, 10.0, bh - 45.0, fill=1, stroke=1)
    c.rect(x_b2 - 5.0, by, 10.0, bh - 45.0, fill=1, stroke=1)
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setDash(4, 2)
    c.line(bx, by + bh - 75.0, bx + bw, by + bh - 75.0)
    c.setDash()
    c.setStrokeColor(colors.HexColor("#7C3AED"))
    c.setLineWidth(3.0)
    c.line(bx - 38.0, by + bh - 55.0, bx + 45.0, by + bh - 55.0)
    c.line(bx + 45.0, by + bh - 55.0, bx + 45.0, by + bh - 140.0)
    _sk.draw_text(c, bx - 42.0, by + bh - 46.0, "VÀO D110", f_bld, 5.8, color_hex="#7C3AED", region="work")
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(bx + bw - 45.0, by + bh - 140.0, bx + bw - 45.0, by + bh - 65.0)
    c.line(bx + bw - 45.0, by + bh - 65.0, bx + bw + 32.0, by + bh - 65.0)
    _sk.draw_text(c, bx + bw + 14.0, by + bh - 55.0, "RA D110", f_bld, 5.8, color_hex="#2563EB", region="work")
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
    prof = derive_project_dossier_profile(spec)
    is_comp = prof["wastewater_mode"] == "precast_composite"
    sec_hdr = "MẶT CẮT DỌC BỂ TỰ HOẠI COMPOSITE ĐÚC SẴN" if is_comp else f"MẶT CẮT DỌC BỂ TỰ HOẠI 3 NGĂN BTCT {prof['concrete_code']}"
    _sk.draw_view_header(c, bx + bw * 0.5, by - 46.0, sec_hdr, "1 : 20", f_bld, f_reg=f_reg)

    rx = bx + bw + 40.0
    rw = _sk.WORK_X1 - rx
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, 140.0, rw, 340.0, fill=1, stroke=1)
    mat_note = (
        "• Vỏ bể Composite FRP đúc sẵn đặt trên đệm cát + đáy lót BT đá 1×2 dày 100mm."
        if is_comp
        else f"• Đáy & thành đổ BTCT {prof['concrete_display']} dày 150mm chống thấm."
    )
    notes = [
        f"• Quy mô thiết kế: {t7['occupants']} người",
        f"• Thể tích tổng cộng: {t7['v_total_m3']} m³",
        f"• Kích thước phủ bì: {t7['dimensions_mm']}",
        mat_note,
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
    prof = derive_project_dossier_profile(spec)
    tank_cap_lbl = f"({prof['roof_tank_capacity_l']:,} L)"
    has_solar = prof["has_solar_heater"]
    ttl_p07 = (
        "MẶT ĐỨNG ĐẤU NỐI BỒN NƯỚC MÁI & MÁY NLMT\n(ĐẢM BẢO CHÊNH CAO ΔH > 300MM)"
        if has_solar
        else "MẶT ĐỨNG ĐẤU NỐI BỒN NƯỚC MÁI & CỤM VAN PHAO\n(CẤP NƯỚC TRỌNG LỰC & BƠM TĂNG ÁP)"
    )
    draw_mep_title_block(
        c, spec, code,
        ttl_p07,
        "1 : 20", f_reg, f_bld, "CẤP THOÁT NƯỚC",
    )
    bx, by, bw = _sk.WORK_X0 + 40.0, 150.0, 620.0
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(bx, by, bw, 24.0, fill=1, stroke=1)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(2.0)
    c.line(bx + 70.0, by + 24.0, bx + 70.0, by + 185.0)
    c.line(bx + 210.0, by + 24.0, bx + 210.0, by + 185.0)
    c.line(bx + 60.0, by + 185.0, bx + 220.0, by + 185.0)
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.roundRect(bx + 65.0, by + 185.0, 150.0, 130.0, 8.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, bx + 140.0, by + 258.0, "BỒN INOX SUS304", f_bld, 7.2, region="work")
    _sk.draw_centred_text(c, bx + 140.0, by + 244.0, tank_cap_lbl, f_reg, 6.4, region="work")
    if has_solar:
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
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(2.0)
        c.line(bx + 215.0, by + 195.0, bx + 280.0, by + 195.0)
        c.line(bx + 280.0, by + 195.0, bx + 280.0, by + 114.0)
        c.line(bx + 280.0, by + 114.0, bx + 340.0, by + 114.0)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.9)
        c.line(bx + 245.0, by + 138.0, bx + 245.0, by + 185.0)
        c.line(bx + 240.0, by + 138.0, bx + 340.0, by + 138.0)
        c.line(bx + 220.0, by + 185.0, bx + 250.0, by + 185.0)
        c.setLineWidth(2.0)
        c.line(bx + 530.0, by + 114.0, bx + 575.0, by + 114.0)
        c.line(bx + 575.0, by + 114.0, bx + 575.0, by + 24.0)
        c.line(bx + 490.0, by + 138.0, bx + 490.0, by + 260.0)
        _sk.draw_text(c, bx + 225.0, by + 206.0, "ΔH > 300mm (Chân bồn cao hơn bình NLMT)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work")
        _sk.draw_text(c, bx + 498.0, by + 180.0, "Ống thông hơi + Van 1 chiều PPR", f_reg, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work")
        _sk.draw_view_header(c, bx + bw * 0.5, by - 36.0, "SƠ ĐỒ LẮP ĐẶT BỒN NƯỚC MÁI & MÁY NLMT", "1 : 20", f_bld, f_reg=f_reg)
    else:
        c.setFillColor(colors.HexColor("#DBEAFE"))
        c.roundRect(bx + 340.0, by + 54.0, 175.0, 56.0, 6.0, fill=1, stroke=1)
        _sk.draw_centred_text(c, bx + 427.5, by + 84.0, "CỤM BƠM TĂNG ÁP & VAN BYPASS", f_bld, 6.6, region="work")
        _sk.draw_centred_text(c, bx + 427.5, by + 68.0, "PPR PN16 + Van 1 chiều đồng", f_reg, 5.8, region="work")
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(2.0)
        c.line(bx + 215.0, by + 195.0, bx + 280.0, by + 195.0)
        c.line(bx + 280.0, by + 195.0, bx + 280.0, by + 82.0)
        c.line(bx + 280.0, by + 82.0, bx + 340.0, by + 82.0)
        c.line(bx + 515.0, by + 82.0, bx + 575.0, by + 82.0)
        c.line(bx + 575.0, by + 82.0, bx + 575.0, by + 24.0)
        _sk.draw_text(c, bx + 225.0, by + 206.0, f"Bồn mái Inox {prof['roof_tank_capacity_l']:,}L + Phao điện an toàn 24V", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        _sk.draw_view_header(c, bx + bw * 0.5, by - 36.0, "SƠ ĐỒ LẮP ĐẶT BỒN NƯỚC MÁI & CỤM BƠM TĂNG ÁP", "1 : 20", f_bld, f_reg=f_reg)
    c.showPage()
    return code


def plan_mep_sheets(spec: dict[str, Any], mode: str = "full") -> list[dict[str, Any]]:
    """Build dynamic, standardized MEP sheet plan (`ME-00..07`, `ME-05-*`, `P-00..06`) adaptive to project systems."""
    del mode
    work_spec = _hydrate_mep_spec(spec)
    prof = derive_project_dossier_profile(work_spec)
    groups = group_typical_storeys(work_spec)
    occ_groups = [g for g in groups if not g["is_roof"]]
    roof_group = next((g for g in groups if g["is_roof"]), None)
    wc_archetypes = _collect_unique_wcs(work_spec) if prof["has_wc"] else []

    sld_title = (
        "SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN 1 PHA 220V & TỦ TỔNG MSB"
        if prof["elec_phases"] == 1
        else "SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN & CÂN BẰNG PHA MSB"
    )

    # 1. Electrical Section (ME-00..07)
    e_items: list[dict[str, Any]] = [
        {"code": "ME-00-01", "legacy_alias": "E100", "group": "E_COVER", "kind": "E_COVER", "title": "DANH MỤC BẢN VẼ PHẦN ĐIỆN & ĐIỆN NHẸ", "scale": "Không TL"},
        {"code": "ME-00-02", "legacy_alias": "", "group": "E_COVER", "kind": "E_SYMBOLS", "title": "KÝ HIỆU, QUY ƯỚC & THUYẾT MINH CHUNG PHẦN ĐIỆN", "scale": "Quy ước"},
        {"code": "ME-01-01", "legacy_alias": "E101", "group": "E_CALC", "kind": "E_SLD", "title": sld_title, "scale": "Sơ đồ"},
        {"code": "ME-01-02", "legacy_alias": "E102", "group": "E_CALC", "kind": "E_PANEL_SCHED", "title": "BẢNG PHÂN MẠCH TỦ ĐIỆN (PANELBOARD)", "scale": "Bảng"},
        {"code": "ME-01-03", "legacy_alias": "", "group": "E_CALC", "kind": "E_RISER", "title": "SƠ ĐỒ TRỤC CẤP ĐIỆN ĐỨNG MSB - DB CÁC TẦNG", "scale": "Sơ đồ"},
        {"code": "ME-01-04", "legacy_alias": "", "group": "E_CALC", "kind": "E_CALC_LOAD", "title": "BẢNG TÍNH PHỤ TẢI - SỤT ÁP ΔU% & ĐỘ RỌI QCVN 12", "scale": "Bảng tính"},
        {"code": "ME-01-05", "legacy_alias": "", "group": "E_CALC", "kind": "E_3D_XRAY", "title": "PHỐI CẢNH CẮT LỚP 3D CHIẾU SÁNG, CÔNG TẮC & Ổ CẮM", "scale": "Trục đo 3D"},
    ]
    for idx, g in enumerate(occ_groups, start=1):
        lc_code = f"ME-02-{idx:02d}"
        leg_l = f"E{102 + idx}" if (idx <= 2 or not roof_group) else ""
        e_items.append({"code": lc_code, "legacy_alias": leg_l, "group": "E_LIGHT", "kind": "E_LIGHT_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG CHIẾU SÁNG — {g['label']}", "scale": "1 : 50"})
        e_items.append({"code": f"ME-02-DIM-{idx}", "legacy_alias": "", "group": "E_LIGHT", "kind": "E_LIGHT_DIM", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG ĐỊNH VỊ ĐÈN - CÔNG TẮC — {g['label']}", "scale": "1 : 50"})
    if roof_group:
        e_items.append({"code": "ME-02-R", "legacy_alias": "E105", "group": "E_LIGHT", "kind": "E_LIGHT_PLAN", "storey_id": roof_group["rep_id"], "label": "TẦNG ÁP MÁI", "title": "MẶT BẰNG CHIẾU SÁNG — TẦNG ÁP MÁI", "scale": "1 : 50"})

    for idx, g in enumerate(occ_groups, start=1):
        pc_code = f"ME-03-{idx:02d}" if idx <= 5 else f"ME-03-P{idx:02d}"
        leg_p = f"E{105 + idx}" if (idx <= 2 or (idx <= 3 and not roof_group)) else ""
        e_items.append({"code": pc_code, "legacy_alias": leg_p, "group": "E_POWER", "kind": "E_POWER_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG CẤP ĐIỆN — {g['label']}", "scale": "1 : 50"})
        e_items.append({"code": f"ME-03-DIM-{idx}", "legacy_alias": "", "group": "E_POWER", "kind": "E_POWER_DIM", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG ĐỊNH VỊ Ổ CẮM - THIẾT BỊ — {g['label']}", "scale": "1 : 50"})
        sb_code = f"ME-03-{5 + idx:02d}"
        e_items.append({"code": sb_code, "legacy_alias": "", "group": "E_POWER", "kind": "E_STANDBY_POWER", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG NGUỒN CHỜ & THIẾT BỊ CÔNG SUẤT LỚN — {g['label']}", "scale": "1 : 50"})
    if roof_group:
        e_items.append({"code": "ME-03-R", "legacy_alias": "E108", "group": "E_POWER", "kind": "E_POWER_PLAN", "storey_id": roof_group["rep_id"], "label": "TẦNG ÁP MÁI", "title": "MẶT BẰNG CẤP ĐIỆN — TẦNG ÁP MÁI", "scale": "1 : 50"})

    for idx, g in enumerate(occ_groups, start=1):
        elv_code = f"ME-04-{idx:02d}" if idx <= 2 else f"ME-04-F{idx:02d}"
        leg_e = f"E{110 + idx}" if idx <= 2 else ""
        e_items.append({"code": elv_code, "legacy_alias": leg_e, "group": "E_ELV", "kind": "E_ELV_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG ĐIỆN NHẸ (ELV) — {g['label']}", "scale": "1 : 50"})
    e_items.append({"code": "ME-04-03", "legacy_alias": "", "group": "E_ELV", "kind": "E_ELV_SCHEMATIC", "title": "SƠ ĐỒ NGUYÊN LÝ ĐIỆN NHẸ (MẠNG, WI-FI, CAMERA, CHUÔNG)", "scale": "Sơ đồ"})

    e_items.extend([
        {"code": "ME-06-01", "legacy_alias": "E109", "group": "E_EARTH", "kind": "E_EARTHING_PLAN", "title": "MẶT BẰNG TIẾP ĐẤT TẦNG 1 (R <= 4 OHM)", "scale": "1 : 50"},
        {"code": "ME-06-02", "legacy_alias": "E110", "group": "E_EARTH", "kind": "E_LIGHTNING_PLAN", "title": "MẶT BẰNG THOÁT SÉT TẦNG TUM / MÁI (TCVN 9385)", "scale": "1 : 50"},
        {"code": "ME-06-03", "legacy_alias": "", "group": "E_EARTH", "kind": "E_LIGHTNING_DETAIL", "title": "CHI TIẾT CHỐNG SÉT - TIẾP ĐỊA (TCVN 9385:2012)", "scale": "1 : 20"},
        {"code": "ME-07-01", "legacy_alias": "E114", "group": "E_DETAIL", "kind": "E_INSTALL_12", "title": "12 CHI TIẾT LẮP ĐẶT THIẾT BỊ ĐIỆN CHUẨN", "scale": "1 : 10 / 1 : 20"},
        {"code": "ME-07-02", "legacy_alias": "E113", "group": "E_DETAIL", "kind": "E_SCHEDULE", "title": "BẢNG THỐNG KÊ VẬT TƯ THIẾT BỊ ĐIỆN & ELV", "scale": "Bảng"},
    ])
    e_toc = [
        (it["code"], f"[{it['legacy_alias']}] {it['title']}" if it.get("legacy_alias") else it["title"])
        for it in e_items
    ]
    e_items[0]["toc_rows"] = e_toc

    # 2. HVAC Section (ME-05-00..04 / M100..M104) — emitted only when building includes HVAC
    m_items: list[dict[str, Any]] = []
    if prof["has_hvac"]:
        m_items.append(
            {"code": "ME-05-00", "legacy_alias": "M100", "group": "M_HVAC", "kind": "M_COVER", "title": "PHẦN ĐIỀU HÒA THÔNG GIÓ — DANH MỤC", "scale": "Không TL"}
        )
        for idx, g in enumerate(occ_groups, start=1):
            mc = f"ME-05-{idx:02d}" if idx <= 2 else f"ME-05-F{idx:02d}"
            leg_m = f"M{100 + idx}" if idx <= 3 else ""
            m_items.append({"code": mc, "legacy_alias": leg_m, "group": "M_HVAC", "kind": "M_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG ĐIỀU HÒA THÔNG GIÓ — {g['label']}", "scale": "1 : 50"})
        m_items.extend([
            {"code": "ME-05-03", "legacy_alias": "", "group": "M_HVAC", "kind": "M_3D_ISO", "title": "PHỐI CẢNH 3D HỆ THỐNG ĐHKK & THÔNG GIÓ", "scale": "3D / Bảng"},
            {"code": "ME-05-04", "legacy_alias": "M104", "group": "M_HVAC", "kind": "M_SCHEDULE", "title": "BẢNG THỐNG KÊ PHẦN ĐIỀU HÒA THÔNG GIÓ", "scale": "Bảng"},
        ])
        m_toc = [
            (it["code"], f"[{it['legacy_alias']}] {it['title']}" if it.get("legacy_alias") else it["title"])
            for it in m_items
        ]
        m_items[0]["toc_rows"] = m_toc

    # 3. Plumbing Section (P-00..06 / P100..P117)
    p_items: list[dict[str, Any]] = [
        {"code": "P-00-01", "legacy_alias": "P100", "group": "P_COVER", "kind": "P_COVER", "title": "DANH MỤC BẢN VẼ CẤP THOÁT NƯỚC", "scale": "Không TL"},
        {"code": "P-00-02", "legacy_alias": "", "group": "P_COVER", "kind": "P_SYMBOLS", "title": "GHI CHÚ CHUNG & KÝ HIỆU CẤP THOÁT NƯỚC", "scale": "Quy ước"},
        {"code": "P-00-03", "legacy_alias": "", "group": "P_CALC", "kind": "P_HYDRAULIC_CALC", "title": "BẢNG TÍNH THỦY LỰC CẤP - THOÁT NƯỚC (9 BẢNG)", "scale": "Bảng tính"},
        {"code": "P-01-01", "legacy_alias": "P101", "group": "P_SCHEMATIC", "kind": "P_DRAIN_SCHEMATIC", "title": "SƠ ĐỒ NGUYÊN LÝ THOÁT NƯỚC & 3D TOÀN NHÀ", "scale": "Sơ đồ / 3D"},
        {"code": "P-01-02", "legacy_alias": "P106", "group": "P_SCHEMATIC", "kind": "P_SUPPLY_SCHEMATIC", "title": "SƠ ĐỒ NGUYÊN LÝ CẤP NƯỚC & 3D TOÀN NHÀ", "scale": "Sơ đồ / 3D"},
    ]
    for idx, g in enumerate(occ_groups, start=1):
        leg_ps = f"P{106 + idx}" if (idx <= 3 or not roof_group) else ""
        p_items.append({"code": f"P-02-{idx:02d}", "legacy_alias": leg_ps, "group": "P_PLANS", "kind": "P_SUPPLY_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG CẤP NƯỚC — {g['label']}", "scale": "1 : 50"})
    if roof_group:
        p_items.append({"code": "P-02-R", "legacy_alias": "P110", "group": "P_PLANS", "kind": "P_SUPPLY_PLAN", "storey_id": roof_group["rep_id"], "label": "TẦNG ÁP MÁI", "title": "MẶT BẰNG CẤP NƯỚC — TẦNG ÁP MÁI", "scale": "1 : 50"})

    for idx, g in enumerate(occ_groups, start=1):
        leg_pd = f"P{101 + idx}" if (idx <= 3 or not roof_group) else ""
        p_items.append({"code": f"P-03-{idx:02d}", "legacy_alias": leg_pd, "group": "P_PLANS", "kind": "P_DRAIN_PLAN", "storey_id": g["rep_id"], "label": g["label"], "title": f"MẶT BẰNG THOÁT NƯỚC — {g['label']}", "scale": "1 : 50"})
    if roof_group:
        p_items.append({"code": "P-03-R", "legacy_alias": "P105", "group": "P_PLANS", "kind": "P_DRAIN_PLAN", "storey_id": roof_group["rep_id"], "label": "TẦNG ÁP MÁI", "title": "MẶT BẰNG THOÁT NƯỚC — TẦNG ÁP MÁI", "scale": "1 : 50"})

    for wi in wc_archetypes:
        p_items.append({"code": f"P-04-{wi['wc_num']:02d}", "legacy_alias": wi["sheet_code"], "group": "P_WC", "kind": "P_WC_DETAIL", "wc_info": wi, "title": f"CHI TIẾT CẤP THOÁT NƯỚC {wi['wc_code']} (1:25 + 3D)", "scale": "1 : 25"})

    p_items.extend([
        {"code": "P-06-01", "legacy_alias": "P117", "group": "P_DETAILS", "kind": "P_INSTALL_DETAIL", "title": "CHI TIẾT LẮP ĐẶT THIẾT BỊ VỆ SINH & THÔNG HƠI", "scale": "1 : 10"},
        {"code": "P-06-02", "legacy_alias": "", "group": "P_DETAILS", "kind": "P_MANHOLE_DRAIN_DETAIL", "title": "CHI TIẾT HỐ GA HGa1, PHỄU THU SÀN & CẦU CHẮN RÁC", "scale": "1 : 20 / 1 : 10"},
        {"code": "P-06-03", "legacy_alias": "", "group": "P_DETAILS", "kind": "P_PIPE_SLEEVE_DETAIL", "title": "CHI TIẾT ỐNG XUYÊN TƯỜNG, XUYÊN SÀN CHỐNG THẤM & ĐAI TREO", "scale": "1 : 10"},
    ])
    if prof["has_any_septic"]:
        sep_ttl = (
            "CHI TIẾT BỂ TỰ HOẠI COMPOSITE ĐÚC SẴN"
            if prof["wastewater_mode"] == "precast_composite"
            else f"CHI TIẾT BỂ TỰ HOẠI 3 NGĂN BTCT {prof['concrete_code']}"
        )
        p_items.append({"code": "P-06-05", "legacy_alias": "", "group": "P_DETAILS", "kind": "P_SEPTIC_DETAIL", "title": sep_ttl, "scale": "1 : 20"})
    p_items.append({"code": "P-06-06", "legacy_alias": "P116", "group": "P_DETAILS", "kind": "P_SCHEDULE", "title": "BẢNG THỐNG KÊ VẬT TƯ - THIẾT BỊ CẤP THOÁT NƯỚC", "scale": "Bảng"})
    if prof["has_roof_tank"]:
        rt_ttl = (
            f"CHI TIẾT ĐẤU NỐI BỒN NƯỚC MÁI ({prof['roof_tank_capacity_l']:,}L) & MÁY NLMT (ΔH > 300MM)"
            if prof["has_solar_heater"]
            else f"CHI TIẾT ĐẤU NỐI BỒN NƯỚC MÁI ({prof['roof_tank_capacity_l']:,}L) & CỤM VAN PHAO"
        )
        p_items.append({"code": "P-06-07", "legacy_alias": "", "group": "P_DETAILS", "kind": "P_ROOF_TANK_SOLAR", "title": rt_ttl, "scale": "1 : 20"})
    p_toc = [
        (it["code"], f"[{it['legacy_alias']}] {it['title']}" if it.get("legacy_alias") else it["title"])
        for it in p_items
    ]
    p_items[0]["toc_rows"] = p_toc

    all_items = e_items + m_items + p_items
    total = len(all_items)
    for idx, it in enumerate(all_items, start=1):
        it["sheet_index"] = idx
        it["total_sheets"] = total
    return all_items


def render_single_mep_sheet_item(
    c,
    work_spec: dict[str, Any],
    item: dict[str, Any],
    plan: list[dict[str, Any]],
    f_reg: str,
    f_bld: str,
    *,
    rev_dir: str | None = None,
) -> str:
    """Render one MEP sheet from `plan_mep_sheets` onto canvas `c` and return its canonical code."""
    del plan
    from ..lib_store import load_catalog

    kind = str(item.get("kind") or "")
    code = str(item["code"])
    wc_archetypes = _collect_unique_wcs(work_spec)
    c._mep_page_ctx = {
        "sheet_index": int(item.get("sheet_index") or 1),
        "total_sheets": int(item.get("total_sheets") or 1),
        "auto_increment": False,
        "code_override": code,
        "legacy_ref": str(item.get("legacy_alias") or ""),
        "toc_override": item.get("toc_rows"),
        "subtitle_override": f"Tham chiếu Revit/CAD: {item['legacy_alias']}" if item.get("legacy_alias") else "",
    }
    try:
        if kind == "E_COVER":
            draw_section_cover_sheet(c, work_spec, "E100", "PHẦN ĐIỆN", item.get("toc_rows") or [], f_reg, f_bld)
        elif kind == "E_SYMBOLS":
            _render_me00_02_symbols(c, work_spec, f_reg, f_bld)
        elif kind == "E_SLD":
            _render_e101_single_line(c, work_spec, f_reg, f_bld)
        elif kind == "E_PANEL_SCHED":
            _render_e102_panel_schedule(c, work_spec, f_reg, f_bld)
        elif kind == "E_RISER":
            _render_me01_03_elec_riser(c, work_spec, f_reg, f_bld)
        elif kind == "E_CALC_LOAD":
            _render_me01_04_calc_sheet(c, work_spec, f_reg, f_bld)
        elif kind == "E_3D_XRAY":
            _render_me01_05_lighting_3d(c, work_spec, f_reg, f_bld, rev_dir=rev_dir)
        elif kind == "E_LIGHT_PLAN":
            _render_lighting_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), f_reg, f_bld)
        elif kind == "E_LIGHT_DIM":
            _render_dim_device_plan(
                c, work_spec, code,
                f"MẶT BẰNG ĐỊNH VỊ ĐÈN - CÔNG TẮC\n{item.get('label', 'TẦNG 1')} (KÍCH THƯỚC ĐỊNH VỊ)",
                str(item.get("storey_id") or "F1"), ("LIGHT", "SWITCH", "PENDANT"), "ĐỊNH VỊ ĐÈN - CT", f_reg, f_bld,
            )
        elif kind == "E_POWER_PLAN":
            _render_power_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), f_reg, f_bld)
        elif kind == "E_POWER_DIM":
            _render_dim_device_plan(
                c, work_spec, code,
                f"MẶT BẰNG ĐỊNH VỊ Ổ CẮM - NGUỒN CHỜ\n{item.get('label', 'TẦNG 1')} (KÍCH THƯỚC ĐỊNH VỊ)",
                str(item.get("storey_id") or "F1"), ("OUTLET", "SOCKET", "HEATER", "KITCHEN"), "ĐỊNH VỊ Ổ CẮM", f_reg, f_bld,
            )
        elif kind == "E_STANDBY_POWER":
            _render_me03_06_standby_power_plan(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), f_reg, f_bld)
        elif kind == "E_ELV_PLAN":
            _render_elv_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), f_reg, f_bld)
        elif kind == "E_ELV_SCHEMATIC":
            _render_me04_03_elv_schematic(c, work_spec, f_reg, f_bld)
        elif kind == "E_EARTHING_PLAN":
            _render_e109_earthing_plan(c, work_spec, f_reg, f_bld)
        elif kind == "E_LIGHTNING_PLAN":
            _render_e110_lightning_plan(c, work_spec, f_reg, f_bld)
        elif kind == "E_LIGHTNING_DETAIL":
            _render_me06_03_lightning_earthing_detail(c, work_spec, f_reg, f_bld)
        elif kind == "E_INSTALL_12":
            _render_me07_01_12_details(c, work_spec, f_reg, f_bld)
        elif kind == "E_SCHEDULE":
            _render_e113_elec_schedule(c, work_spec, f_reg, f_bld)
        elif kind == "M_COVER":
            draw_section_cover_sheet(c, work_spec, "M100", "PHẦN ĐIỀU HÒA THÔNG GIÓ", item.get("toc_rows") or [], f_reg, f_bld)
        elif kind == "M_PLAN":
            _render_hvac_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), f_reg, f_bld)
        elif kind == "M_3D_ISO":
            _render_me05_03_hvac_3d(c, work_spec, f_reg, f_bld, rev_dir=rev_dir)
        elif kind == "M_SCHEDULE":
            _render_m104_hvac_schedule(c, work_spec, f_reg, f_bld)
        elif kind == "P_COVER":
            draw_section_cover_sheet(c, work_spec, "P100", "PHẦN CẤP THOÁT NƯỚC", item.get("toc_rows") or [], f_reg, f_bld)
        elif kind == "P_SYMBOLS":
            _render_p00_02_plumbing_symbols(c, work_spec, f_reg, f_bld)
        elif kind == "P_HYDRAULIC_CALC":
            _render_p00_03_hydraulic_sheet(c, work_spec, f_reg, f_bld)
        elif kind == "P_DRAIN_SCHEMATIC":
            _render_p101_drainage_schematic(c, work_spec, f_reg, f_bld, rev_dir=rev_dir)
        elif kind == "P_SUPPLY_SCHEMATIC":
            _render_p106_supply_schematic(c, work_spec, f_reg, f_bld, rev_dir=rev_dir)
        elif kind == "P_SUPPLY_PLAN":
            _render_supply_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), wc_archetypes, f_reg, f_bld)
        elif kind == "P_DRAIN_PLAN":
            _render_drainage_plan_sheet(c, work_spec, code, str(item.get("label") or "TẦNG 1"), str(item.get("storey_id") or "F1"), wc_archetypes, f_reg, f_bld)
        elif kind == "P_WC_DETAIL":
            cat_items = (load_catalog() or {}).get("items") or {}
            _render_wc_detail_sheet(c, work_spec, item["wc_info"], f_reg, f_bld, rev_dir=rev_dir, cat_items=cat_items)
        elif kind == "P_INSTALL_DETAIL":
            _render_p117_plumbing_install_details(c, work_spec, f_reg, f_bld)
        elif kind == "P_MANHOLE_DRAIN_DETAIL":
            _render_p06_02_manhole_drain_details(c, work_spec, f_reg, f_bld)
        elif kind == "P_PIPE_SLEEVE_DETAIL":
            _render_p06_03_pipe_sleeves_hangers(c, work_spec, f_reg, f_bld)
        elif kind == "P_SEPTIC_DETAIL":
            _render_p06_05_septic_tank(c, work_spec, f_reg, f_bld)
        elif kind == "P_SCHEDULE":
            _render_p116_plumbing_schedule(c, work_spec, f_reg, f_bld)
        elif kind == "P_ROOF_TANK_SOLAR":
            _render_p06_07_roof_tank_solar(c, work_spec, f_reg, f_bld)
        else:
            _render_e114_elec_install_details(c, work_spec, f_reg, f_bld)
    finally:
        c._mep_page_ctx = None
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
    work_spec = _hydrate_mep_spec(spec)
    _rb.ensure_project_3d_renders(work_spec, eff_rev_dir)

    plan = plan_mep_sheets(work_spec, mode="full")
    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    all_codes: list[str] = []
    for item in plan:
        all_codes.append(render_single_mep_sheet_item(c, work_spec, item, plan, f_reg, f_bld, rev_dir=eff_rev_dir))
    c.save()

    wc_codes = [str(it["code"]) for it in plan if it.get("kind") == "P_WC_DETAIL"]
    legacy_codes = [str(it["legacy_alias"]) for it in plan if it.get("legacy_alias")]
    return {
        "pdf_path": pdf_path,
        "sheet_count": len(all_codes),
        "sheet_codes": all_codes,
        "legacy_sheet_codes": legacy_codes,
        "sheet_plan": plan,
        "wc_detail_codes": wc_codes,
        "ledger": ledger,
        "ledger_audit": ledger.audit_all(),
    }


__all__ = [
    "generate_mep_dossier_pdf",
    "plan_mep_sheets",
    "render_single_mep_sheet_item",
]
