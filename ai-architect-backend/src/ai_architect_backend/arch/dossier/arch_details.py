"""Architectural Groups 4 & 5 Detail Sheets (`KT-..`: WC, Stairs, Railing, Waterproofing, Ceiling, Doors/Windows)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from reportlab.lib import colors

from ..cad_symbols_2d import draw_door_swing_pdf, draw_fixture_symbol_pdf
from ..drawings_2d import opening_schedule_rows
from . import render_bridge as _rb
from . import sheet_kit as _sk

_PROFILE_PATH = Path(__file__).resolve().parents[2] / "arch_libraries" / "catalog" / "door_profiles.json"
_DOOR_PROFILES_CACHE: dict[str, Any] | None = None


def _load_door_profiles() -> dict[str, Any]:
    global _DOOR_PROFILES_CACHE
    if _DOOR_PROFILES_CACHE is None:
        try:
            with open(_PROFILE_PATH, "r", encoding="utf-8") as fh:
                _DOOR_PROFILES_CACHE = json.load(fh)
        except Exception:
            _DOOR_PROFILES_CACHE = {}
    return _DOOR_PROFILES_CACHE


def _select_door_profile_key(row: dict[str, Any]) -> str:
    kind = str(row.get("kind") or "door").lower()
    sku = str(row.get("sku") or "").upper()
    name = str(row.get("name") or "").lower()
    mark = str(row.get("mark") or "").upper()
    w = float(row.get("width_mm") or 900.0)
    if kind == "window" or mark.startswith("S"):
        return "xingfa_55_window"
    if "WPC" in sku or "WC" in sku or "VỆ SINH" in name or w <= 820.0:
        return "wpc_waterproof_wc_door"
    if "WOOD" in sku or "GỖ" in name or "TIMBER" in sku or (not row.get("interior_glazing") and w <= 950.0 and "KÍNH" not in name):
        return "wood_engineered_door"
    return "xingfa_55_door"


def _fixtures_in_rect(spec: dict[str, Any], sid: str, rect_mm: list[float]) -> list[dict[str, Any]]:
    rx, ry, rw, rd = [float(v) for v in rect_mm[:4]]
    out = []
    for fx in spec.get("fixtures") or []:
        if str(fx.get("storey_id") or "") != sid:
            continue
        pm = fx.get("pos_mm") or []
        if len(pm) < 2:
            continue
        if rx - 150.0 <= float(pm[0]) <= rx + rw + 150.0 and ry - 150.0 <= float(pm[1]) <= ry + rd + 150.0:
            out.append(fx)
    return out


def cluster_unique_wcs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Group 100% of WC rooms into representative clusters `(WC1, WC2, ...)` while preserving all instances."""
    wcs = []
    for sp in spec.get("spaces") or []:
        if not isinstance(sp, dict) or not sp.get("rect_mm"):
            continue
        k = str(sp.get("kind") or "").lower()
        sid_s = str(sp.get("id") or "").lower()
        nm = str(sp.get("name") or "").lower()
        if "wc" in k or "bath" in k or "toilet" in k or "wc" in sid_s or "vệ sinh" in nm:
            wcs.append(sp)
    if not wcs:
        return [{
            "cluster_id": "WC1",
            "wc_id": "SP-F1-WC1",
            "space": {"id": "SP-F1-WC1", "storey_id": "F1", "rect_mm": [200, 6950, 1950, 2300], "name": "WC1"},
            "storeys": ["F1"],
            "count": 1,
            "title_label": "WC ĐIỂN HÌNH 1 (WC1)",
        }]
    clusters: dict[tuple, dict[str, Any]] = {}
    for sp in wcs:
        rect = [float(v) for v in sp["rect_mm"][:4]]
        sid = str(sp.get("storey_id") or "F1")
        fxs = _fixtures_in_rect(spec, sid, rect)
        sig = (
            round(rect[2] / 50.0),
            round(rect[3] / 50.0),
            tuple(sorted(str(f.get("subtype") or f.get("sku") or "") for f in fxs)),
        )
        if sig not in clusters:
            cid = f"WC{len(clusters) + 1}"
            clusters[sig] = {
                "cluster_id": cid,
                "wc_id": str(sp.get("id") or cid),
                "space": sp,
                "storeys": [sid],
                "count": 1,
            }
        else:
            clusters[sig]["storeys"].append(sid)
            clusters[sig]["count"] += 1
    out = list(clusters.values())
    for cl in out:
        sts = "-".join(dict.fromkeys(cl["storeys"]))
        cl["title_label"] = f"{cl['cluster_id']} ({sts})"
    return out


def cluster_unique_stairs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Group 100% of stairs into representative unique stair geometries (`TH1, TH2, ...`)."""
    raw = [s for s in (spec.get("stairs") or []) if isinstance(s, dict) and s.get("rect_mm")]
    if not raw:
        raw = [{"id": "STAIR-F1-F2", "storey_id": "F1", "rect_mm": [3800, 7000, 2600, 3800], "kind": "u_stair"}]
    clusters: dict[tuple, dict[str, Any]] = {}
    for st in raw:
        r = [float(v) for v in st["rect_mm"][:4]]
        sig = (round(r[2] / 100.0), round(r[3] / 100.0), str(st.get("kind") or "u"))
        if sig not in clusters:
            tc = f"TH{len(clusters) + 1}"
            clusters[sig] = {
                "cluster_id": tc,
                "stair_id": str(st.get("id") or tc),
                "stair": st,
                "storeys": [str(st.get("storey_id") or "F1")],
                "count": 1,
            }
        else:
            clusters[sig]["storeys"].append(str(st.get("storey_id") or "F1"))
            clusters[sig]["count"] += 1
    return list(clusters.values())


def plan_group4_and_5_sheets(
    spec: dict[str, Any],
    cat_items: dict[str, Any],
    start_seq: int,
    mode: str = "full",
) -> list[dict[str, Any]]:
    """Plan Groups 4 (WC, Stairs, Railing, Waterproofing, Ceiling) and 5 (Openings Schedule + Details)."""
    if mode == "permit":
        return []
    seq = start_seq
    plan: list[dict[str, Any]] = []

    # Group 4A: 100% unique WC clusters (>= 2 sheets per unique WC cluster)
    for wc in cluster_unique_wcs(spec):
        lbl = wc["title_label"]
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"CHI TIẾT MẶT BẰNG & PHỐI CẢNH CẮT LỚP 3D — {lbl}",
            "group": "G4",
            "kind": "WC_PLAN_3D",
            "wc": wc,
            "scale": "1 : 20",
        })
        seq += 1
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"KHAI TRIỂN 4 MẶT ĐỨNG VÁCH ỐP LÁT — {lbl}",
            "group": "G4",
            "kind": "WC_WALLS",
            "wc": wc,
            "scale": "1 : 25",
        })
        seq += 1

    # Group 4B: 100% unique stairs (4-sheet detail set per unique stair)
    for stc in cluster_unique_stairs(spec):
        tc = stc["cluster_id"]
        sts = "-".join(dict.fromkeys(stc["storeys"]))
        for sub_k, ttl_s, sc_s in (
            ("STAIR_PLAN", f"MẶT BẰNG & ĐÁNH SỐ BẬC CẦU THANG {tc} ({sts})", "1 : 25"),
            ("STAIR_SEC", f"MẶT CẮT CẦU THANG {tc} — THÔNG THỦY & ĐỘ DỐC", "1 : 25"),
            ("STAIR_STEP", f"CHI TIẾT MẶT BẬC, MŨI BẬC & TAY VỊN CẦU THANG {tc}", "1 : 10"),
            ("STAIR_3D", f"PHỐI CẢNH 3D CẦU THANG {tc} & BẢN MÃ TAY VỊN", "Trục đo / 1:5"),
        ):
            plan.append({
                "code": f"KT-{seq:02d}",
                "title": ttl_s,
                "group": "G4",
                "kind": sub_k,
                "stair_cluster": stc,
                "scale": sc_s,
            })
            seq += 1

    # Group 4C: Balcony / Roof Railing & Entry Steps
    plan.append({
        "code": f"KT-{seq:02d}",
        "title": "CHI TIẾT LAN CAN BAN CÔNG, TAY VỊN MÁI & BẬC TAM CẤP SẢNH",
        "group": "G4",
        "kind": "RAILING_STEPS",
        "scale": "1 : 20 / 1 : 10",
    })
    seq += 1

    # Group 4D: 4 Waterproofing & Construction Assembly Sheets
    wp_topics = [
        ("WP_WC", "CHI TIẾT CẤU TẠO CHỐNG THẤM SÀN WC & CỔ ỐNG XUYÊN SÀN"),
        ("WP_ROOF", "CHI TIẾT CẤU TẠO CHỐNG THẤM SÀN MÁI BTCT & SÊ NÔ THU NƯỚC"),
        ("WP_BALCONY", "CHI TIẾT CẤU TẠO CHỐNG THẤM BAN CÔNG, BỒN HOA & TƯỜNG NGOÀI"),
        ("WP_PLINTH", "CHI TIẾT CẤU TẠO NỀN TẦNG 1, BẬC THỀM & KHE TÁCH LÚN"),
    ]
    for wp_k, wp_ttl in wp_topics:
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": wp_ttl,
            "group": "G4",
            "kind": wp_k,
            "scale": "1 : 10",
        })
        seq += 1

    # Group 4E: Stepped Gypsum Ceiling + LED Cove 1:5 + A-A / B-B 1:10 + Takeoff
    plan.append({
        "code": f"KT-{seq:02d}",
        "title": "CHI TIẾT KHUNG XƯƠNG TRẦN THẠCH CAO GIẬT CẤP & KHE ĐÈN LED HẮT",
        "group": "G4",
        "kind": "CEIL_DETAIL",
        "scale": "1 : 10 / 1 : 5",
    })
    seq += 1

    # Group 5: Opening Schedule + 1 Dedicated Detail Sheet per Unique Opening Mark
    op_rows = opening_schedule_rows(spec, cat_items)
    rows_per_sched = 6
    n_sched_pages = max(1, (len(op_rows) + rows_per_sched - 1) // rows_per_sched)
    for sp_i in range(n_sched_pages):
        sfx = "" if n_sched_pages == 1 else f" (TỜ {sp_i + 1}/{n_sched_pages})"
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"BẢNG THỐNG KÊ HỆ THỐNG CỬA ĐI & CỬA SỔ TOÀN NHÀ{sfx}",
            "group": "G5",
            "kind": "OPENING_SCHED",
            "page_idx": sp_i,
            "rows_slice": op_rows[sp_i * rows_per_sched : (sp_i + 1) * rows_per_sched],
            "all_rows": op_rows,
            "scale": "1 : 50",
        })
        seq += 1

    for row in op_rows:
        mk = row["mark"]
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"CHI TIẾT CỬA {mk} ({int(row['width_mm'])}×{int(row['height_mm'])}mm) — CẮT NHÔM / PHỤ KIỆN",
            "group": "G5",
            "kind": "OPENING_DETAIL",
            "row": row,
            "scale": "1 : 15 / 1 : 2.5",
        })
        seq += 1

    return plan


def _draw_door_elevation_mini(
    c,
    x: float,
    y: float,
    w: float,
    h: float,
    row: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    show_dims: bool = True,
) -> None:
    """Crisp vector front elevation for any door/window mark inside `(x, y, w, h)`."""
    ow = max(400.0, float(row.get("width_mm") or 900.0))
    oh = max(400.0, float(row.get("height_mm") or 2200.0))
    pad_l = 18.0 if show_dims else 4.0
    pad_r = 36.0 if show_dims else 4.0
    pad_v = 22.0 if show_dims else 4.0
    sc = min((w - pad_l - pad_r) / ow, (h - 2.0 * pad_v) / oh)
    dw, dh = ow * sc, oh * sc
    dx = x + pad_l + 0.5 * ((w - pad_l - pad_r) - dw)
    dy = y + (pad_v + 2.0 if show_dims else 0.5 * (h - dh))
    is_win = str(row.get("kind") or "door").lower() == "window" or str(row.get("mark") or "").upper().startswith("S")
    n_panels = 4 if ow >= 2600.0 else (2 if ow >= 1350.0 else 1)

    c.saveState()
    c.setFillColor(colors.HexColor("#E0F2FE") if ("KÍNH" in str(row.get("name") or "").upper() or is_win) else colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.rect(dx, dy, dw, dh, fill=1, stroke=1)
    # Outer frame 4pt inset
    ins = max(2.5, min(5.0, dw * 0.05))
    if dw > 2 * ins and dh > 2 * ins:
        c.rect(dx + ins, dy + ins, dw - 2 * ins, dh - 2 * ins, fill=0, stroke=1)
    pw = (dw - 2 * ins) / n_panels
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.setLineWidth(0.75)
    for pi in range(n_panels):
        px0 = dx + ins + pi * pw
        if pi > 0:
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.line(px0, dy + ins, px0, dy + dh - ins)
            c.setStrokeColor(colors.HexColor("#2563EB"))
        # Dashed opening direction triangle
        c.setDash([4, 2], 0)
        py0, py1 = dy + ins + 2.0, dy + dh - ins - 2.0
        if pi % 2 == 0:
            c.line(px0 + 1.5, py0, px0 + pw - 1.5, 0.5 * (py0 + py1))
            c.line(px0 + 1.5, py1, px0 + pw - 1.5, 0.5 * (py0 + py1))
        else:
            c.line(px0 + pw - 1.5, py0, px0 + 1.5, 0.5 * (py0 + py1))
            c.line(px0 + pw - 1.5, py1, px0 + 1.5, 0.5 * (py0 + py1))
        c.setDash()

    if show_dims:
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.6)
        # Bottom width dim
        c.line(dx, dy - 9.0, dx + dw, dy - 9.0)
        c.line(dx, dy - 12.0, dx, dy - 6.0)
        c.line(dx + dw, dy - 12.0, dx + dw, dy - 6.0)
        _sk.draw_centred_text(c, dx + dw * 0.5, dy - 7.5, f"{int(round(ow))}", f_bld, 5.8, color_hex="#DC2626", region="work", clip_rect=(x, y, x + w, y + h))
        # Right height dim
        c.line(dx + dw + 6.0, dy, dx + dw + 6.0, dy + dh)
        c.line(dx + dw + 3.0, dy, dx + dw + 9.0, dy)
        c.line(dx + dw + 3.0, dy + dh, dx + dw + 9.0, dy + dh)
        _sk.draw_text(
            c, dx + dw + 10.0, dy + dh * 0.5 - 3.0, f"{int(round(oh))}", f_bld, 5.8,
            color_hex="#DC2626", region="work", clip_rect=(x, y, x + w, y + h),
            max_w=max(10.0, (x + w) - (dx + dw + 12.0)), auto_shrink=True,
        )
    c.restoreState()


def render_group4_details(
    c,
    spec: dict[str, Any],
    plan: list[dict[str, Any]],
    tb_fn,
    total_sheets: int,
    f_reg: str,
    f_bld: str,
    company_dir: str | None,
    rev_dir: str | None,
    cat_items: dict[str, Any] | None = None,
) -> list[str]:
    """Render all Group 4 architectural detail sheets."""
    cat_db = cat_items or {}
    codes: list[str] = []
    idx_map = {p["code"]: i + 1 for i, p in enumerate(plan)}
    placer = _sk.SmartTagPlacer()

    for item in plan:
        if item.get("group") != "G4":
            continue
        code = item["code"]
        s_idx = idx_map[code]
        kind = item["kind"]
        tb_fn(c, spec, code, item["title"], item.get("scale", "1 : 20"), f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)

        if kind == "WC_PLAN_3D":
            wc = item["wc"]
            sp = wc["space"]
            rect = [float(v) for v in (sp.get("rect_mm") or [0, 0, 1950, 2300])[:4]]
            rx0, ry0, rw, rd = rect
            # Left box: 1:20 plan with 300x600 tile grid + slope + fixture CAD blocks
            px, py, pw, ph = _sk.WORK_X0, _sk.WORK_Y0 + 28.0, 500.0, _sk.WORK_H - 36.0
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(px, py, pw, ph, fill=1, stroke=1)
            sc = min((pw - 110.0) / max(800.0, rw), (ph - 110.0) / max(800.0, rd))
            ox = px + 0.5 * (pw - rw * sc)
            oy = py + 0.5 * (ph - rd * sc)
            # 300x600 tile grid
            c.saveState()
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.4)
            tx = 300.0
            while tx < rw:
                c.line(ox + tx * sc, oy, ox + tx * sc, oy + rd * sc)
                tx += 300.0
            ty = 600.0
            while ty < rd:
                c.line(ox, oy + ty * sc, ox + rw * sc, oy + ty * sc)
                ty += 600.0
            # Floor drain & slope arrows
            dx_pt, dy_pt = ox + (rw - 250.0) * sc, oy + 250.0 * sc
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(0.9)
            c.circle(dx_pt, dy_pt, 5.5, fill=0, stroke=1)
            c.line(ox + 0.25 * rw * sc, oy + 0.65 * rd * sc, dx_pt - 8.0, dy_pt + 8.0)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.6)
            c.rect(ox, oy, rw * sc, rd * sc, fill=0, stroke=1)
            c.restoreState()
            # Draw actual fixtures inside WC
            fxs = _fixtures_in_rect(spec, str(sp.get("storey_id") or "F1"), rect)
            for fx in fxs:
                pm = fx.get("pos_mm") or [rx0 + rw * 0.5, ry0 + rd * 0.5]
                fx_x = ox + (float(pm[0]) - rx0) * sc
                fx_y = oy + (float(pm[1]) - ry0) * sc
                sz = fx.get("size_mm") or [450.0, 650.0]
                sku_s = str(fx.get("sku") or fx.get("subtype") or "toilet")
                draw_fixture_symbol_pdf(
                    c,
                    sku_s,
                    cat_db.get(sku_s, {}),
                    fx_x,
                    fx_y,
                    max(10.0, float(sz[0]) * sc),
                    max(10.0, float(sz[1]) * sc),
                    rot_deg=float(fx.get("rot_deg") or 0.0),
                    f_reg=f_reg,
                    f_bld=f_bld,
                )
            _sk.draw_text(c, ox, oy + rd * sc + 16.0, f"KT THÔNG THỦY: {int(rw)} × {int(rd)} mm · DỐC THOÁT SÀN i = 1.5% VỀ PHỄU THU", f_bld, 6.2, color_hex="#1E3A8A", region="work")
            _sk.draw_text(c, ox, oy - 16.0, "GẠCH LÁT NHÁM ST4 300×600mm · HẠ CỐT -50mm SO VỚI SÀN PHÒNG", f_reg, 5.8, color_hex=_sk.Palette.INK, region="work")
            _sk.draw_view_header(c, px + pw * 0.5, _sk.WORK_Y0 + 18.0, f"MẶT BẰNG BỐ TRÍ THIẾT BỊ {wc['cluster_id']}", "1 : 20", f_bld, f_reg=f_reg)

            # Right box: 3D WC Cutaway via render_bridge + Spec notes table
            rx_b = _sk.WORK_X0 + pw + 14.0
            rw_b = _sk.WORK_X1 - rx_b
            _rb.draw_view_in_box(c, spec, f"wc_3d_{wc['wc_id']}", rx_b, _sk.WORK_Y0 + 210.0, rw_b, _sk.WORK_H - 218.0, f_reg, f_bld, rev_dir=rev_dir, wc_space=sp)
            _sk.draw_view_header(c, rx_b + rw_b * 0.5, _sk.WORK_Y0 + 198.0, f"PHỐI CẢNH CẮT LỚP 3D {wc['cluster_id']}", "Trục đo 3D", f_bld, f_reg=f_reg)
            tbl = _sk.VectorTable(
                [_sk.TableColumn("Hạng mục WC", 145.0, "left"), _sk.TableColumn("Quy cách hoàn thiện", rw_b - 145.0, "left")],
                font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
            )
            tbl.draw_rows_fit(c, rx_b, _sk.WORK_Y0 + 175.0, _sk.WORK_Y0 + 12.0, [
                {"cells": ["Gạch nền / tường", "300×600 chống trơn / 300×600 men bóng cao 2400mm"]},
                {"cells": ["Chống thấm sàn", "SikaTop Seal 107 2 lớp + vén chân tường cao 300mm"]},
                {"cells": ["Số lượng điển hình", f"{wc['count']} phòng ({', '.join(dict.fromkeys(wc['storeys']))})"]},
                {"cells": ["Cấp nước nóng/lạnh", "Ống PPR PN16/PN20 D20-D25 đi âm tường ±0.55m / ±1.10m"]},
            ])

        elif kind == "WC_WALLS":
            wc = item["wc"]
            sp = wc["space"]
            rect = [float(v) for v in (sp.get("rect_mm") or [0, 0, 1950, 2300])[:4]]
            rw, rd = rect[2], rect[3]
            panels = [
                ("VÁCH A (MẶT XÍ BỆT & VÒI XỊT)", rw, "Bệ xí +400mm · Lô giấy +650mm · Gạch 300×600"),
                ("VÁCH B (MẶT CHẬU RỬA LAVABO)", rd, "Lavabo +820mm · Gương soi +1200..2000mm · Đèn gương +2100mm"),
                ("VÁCH C (MẶT SEN TẮM ĐỨNG)", rw, "Van trộn nóng lạnh +1050mm · Bát sen cây +2150mm · Vách kính 10mm"),
                ("VÁCH D (CỬA ĐI WPC & QUẠT HÚT)", rd, "Lanh tô cửa +2200mm · Gờ đá Granite chặn nước +15mm · Quạt âm trần"),
            ]
            cw = (_sk.WORK_W - 14.0) * 0.5
            ch = (_sk.WORK_H - 18.0) * 0.5
            for pi, (ptitle, pw_mm, pnote) in enumerate(panels):
                col_i, row_i = pi % 2, 1 - (pi // 2)
                bx = _sk.WORK_X0 + col_i * (cw + 14.0)
                by = _sk.WORK_Y0 + row_i * (ch + 14.0)
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(bx, by, cw, ch, fill=1, stroke=1)
                sc = min((cw - 60.0) / max(1200.0, pw_mm), (ch - 105.0) / 2600.0)
                wx0 = bx + 0.5 * (cw - pw_mm * sc)
                wy0 = by + 52.0
                # Tile courses 300x600 on 2400 wall height
                c.saveState()
                c.setStrokeColor(colors.HexColor("#CBD5E1"))
                c.setLineWidth(0.45)
                tx = 300.0
                while tx < pw_mm:
                    c.line(wx0 + tx * sc, wy0, wx0 + tx * sc, wy0 + 2400.0 * sc)
                    tx += 300.0
                ty = 600.0
                while ty < 2400.0:
                    c.line(wx0, wy0 + ty * sc, wx0 + pw_mm * sc, wy0 + ty * sc)
                    ty += 600.0
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(1.4)
                c.rect(wx0, wy0, pw_mm * sc, 2400.0 * sc, fill=0, stroke=1)
                # Elevation markers on right
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(0.6)
                for h_mm in (820.0, 1050.0, 2200.0, 2400.0):
                    yy = wy0 + h_mm * sc
                    c.line(wx0 + pw_mm * sc + 3.0, yy, wx0 + pw_mm * sc + 24.0, yy)
                    _sk.draw_text(c, wx0 + pw_mm * sc + 6.0, yy + 2.0, f"+{h_mm/1000:.2f}m", f_reg, 5.2, color_hex="#DC2626", region="work", clip_rect=(bx, by, bx + cw, by + ch))
                c.restoreState()
                _sk.draw_text(c, bx + 10.0, by + 32.0, pnote, f_reg, 5.6, color_hex=_sk.Palette.INK, region="work", clip_rect=(bx, by, bx + cw, by + ch), max_w=cw - 20.0, auto_shrink=True)
                _sk.draw_view_header(c, bx + cw * 0.5, by + 17.0, ptitle, "1 : 25", f_bld, f_reg=f_reg)

        elif kind in ("STAIR_PLAN", "STAIR_SEC", "STAIR_STEP", "STAIR_3D"):
            stc = item["stair_cluster"]
            st = stc["stair"]
            r = [float(v) for v in (st.get("rect_mm") or [0, 0, 2600, 3800])[:4]]
            sw, sd = max(1800.0, r[2]), max(2400.0, r[3])
            if kind == "STAIR_PLAN":
                lx, ly, lw, lh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 500.0, _sk.WORK_H - 32.0
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(lx, ly, lw, lh, fill=1, stroke=1)
                sc = min((lw - 80.0) / sw, (lh - 90.0) / sd)
                ox, oy = lx + 0.5 * (lw - sw * sc), ly + 0.5 * (lh - sd * sc)
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(1.3)
                c.rect(ox, oy, sw * sc, sd * sc, fill=0, stroke=1)
                n_treads = 10
                flight_len = sd * 0.72
                tread_d = flight_len / n_treads
                fw = (sw - 120.0) * 0.5 * sc
                for ti in range(n_treads + 1):
                    yy = oy + ti * tread_d * sc
                    c.line(ox, yy, ox + fw, yy)
                    c.line(ox + sw * sc - fw, yy, ox + sw * sc, yy)
                    if ti < n_treads:
                        _sk.draw_centred_text(c, ox + fw * 0.5, yy + 3.0, f"{ti+1}", f_bld, 5.5, region="work")
                        _sk.draw_centred_text(c, ox + sw * sc - fw * 0.5, yy + 3.0, f"{21-ti}", f_bld, 5.5, region="work")
                _sk.draw_text(c, ox + 10.0, oy + sd * sc - 16.0, "CHIẾU NGHỈ · SÀN BTCT DÀY 120mm", f_bld, 5.8, color_hex="#1E3A8A", region="work")
                _sk.draw_view_header(c, lx + lw * 0.5, _sk.WORK_Y0 + 16.0, f"MẶT BẰNG CẦU THANG {stc['cluster_id']}", "1 : 25", f_bld, f_reg=f_reg)
                rx_b = _sk.WORK_X0 + lw + 14.0
                _rb.draw_view_in_box(c, spec, f"stair_3d_{stc['stair_id']}_cam1", rx_b, _sk.WORK_Y0 + 26.0, _sk.WORK_X1 - rx_b, _sk.WORK_H - 32.0, f_reg, f_bld, rev_dir=rev_dir, stair_it=st)
                _sk.draw_view_header(c, rx_b + (_sk.WORK_X1 - rx_b) * 0.5, _sk.WORK_Y0 + 16.0, f"PHỐI CẢNH 3D GÓC 1 — {stc['cluster_id']}", "Trục đo 3D", f_bld, f_reg=f_reg)

            elif kind == "STAIR_SEC":
                bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, _sk.WORK_W, _sk.WORK_H - 32.0
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(bx, by, bw, bh, fill=1, stroke=1)
                sc = min((bw - 160.0) / 4200.0, (bh - 140.0) / 3600.0)
                ox, oy = bx + 90.0, by + 65.0
                n_r = 10
                rh, rt = 170.0, 260.0
                c.saveState()
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(1.5)
                p = c.beginPath()
                p.moveTo(ox, oy)
                for si in range(n_r):
                    p.lineTo(ox + si * rt * sc, oy + (si + 1) * rh * sc)
                    p.lineTo(ox + (si + 1) * rt * sc, oy + (si + 1) * rh * sc)
                p.lineTo(ox + (n_r * rt + 1100.0) * sc, oy + n_r * rh * sc)
                c.drawPath(p, stroke=1, fill=0)
                # Headroom check line
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setDash([5, 3], 0)
                c.line(ox + 3 * rt * sc, oy + 3 * rh * sc, ox + 3 * rt * sc, oy + (3 * rh + 2150.0) * sc)
                c.setDash()
                c.restoreState()
                _sk.draw_text(c, ox + 3 * rt * sc + 8.0, oy + (3 * rh + 1100.0) * sc, "THÔNG THỦY >= 2150mm (ĐẠT TCVN)", f_bld, 6.4, color_hex="#DC2626", region="work")
                _sk.draw_text(c, ox, oy + n_r * rh * sc + 28.0, f"CHIỀU CAO CỔ BẬC h = {int(rh)}mm · MẶT BẬC b = {int(rt)}mm · 2h + b = {int(2*rh+rt)}mm", f_bld, 6.4, color_hex="#1E3A8A", region="work")
                _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, f"MẶT CẮT DỌC CẦU THANG {stc['cluster_id']}", "1 : 25", f_bld, f_reg=f_reg)

            elif kind == "STAIR_STEP":
                # 2 panels: left Step & Granite Nosing 1:5, right Railing Baluster & Handrail 1:5
                w2 = (_sk.WORK_W - 14.0) * 0.5
                for pi, (ttl_p, lines_p) in enumerate([
                    ("CHI TIẾT MŨI BẬC ĐÁ GRANITE & NẸP CHỐNG TRƠN", [
                        "1. Đá Granite mặt bậc dày 20mm vươn mũi 20mm bo tròn R5",
                        "2. Đá cổ bậc dày 18mm gắn keo epoxy + vữa M75 dày 20mm",
                        "3. 02 rãnh soi chống trượt 4×2mm cách mép mũi bậc 25mm",
                        "4. Đèn LED âm mũi bậc 12V IP65 (tùy chọn chiếu sáng dẫn hướng)",
                    ]),
                    ("CHI TIẾT TAY VỊN GỖ LIM / KÍNH CƯỜNG LỰC 12MM", [
                        "1. Tay vịn gỗ Lim Nam Phi Ø60mm cao 900mm tính từ mũi bậc",
                        "2. Kính cường lực 12mm bắt trụ lửng Inox 304 đặc dày 10mm",
                        "3. Bản mã neo thép 120×120×8mm bắt 4 nở hóa chất M10 vào dầm thang",
                        "4. Khe hở an toàn giữa các thanh song đứng <= 100mm (QCVN 04)",
                    ]),
                ]):
                    bx = _sk.WORK_X0 + pi * (w2 + 14.0)
                    by, bh = _sk.WORK_Y0 + 26.0, _sk.WORK_H - 32.0
                    c.setFillColor(colors.white)
                    c.setStrokeColor(colors.HexColor("#334155"))
                    c.rect(bx, by, w2, bh, fill=1, stroke=1)
                    # Schematic granite step / handrail
                    c.setFillColor(colors.HexColor("#CBD5E1"))
                    c.rect(bx + 70.0, by + 260.0, 260.0, 120.0, fill=1, stroke=1)
                    c.setFillColor(colors.HexColor("#1E293B") if pi == 0 else colors.HexColor("#92400E"))
                    c.rect(bx + 55.0, by + 380.0, 285.0, 24.0, fill=1, stroke=1)
                    for li, lt in enumerate(lines_p):
                        _sk.draw_text(c, bx + 20.0, by + 190.0 - li * 22.0, lt, f_reg, 6.2, region="work", clip_rect=(bx, by, bx + w2, by + bh), max_w=w2 - 40.0, auto_shrink=True)
                    _sk.draw_view_header(c, bx + w2 * 0.5, _sk.WORK_Y0 + 16.0, ttl_p, "1 : 5", f_bld, f_reg=f_reg)

            elif kind == "STAIR_3D":
                rx_a, rx_b = _sk.WORK_X0, _sk.WORK_X0 + 510.0
                _rb.draw_view_in_box(c, spec, f"stair_3d_{stc['stair_id']}_cam2", rx_a, _sk.WORK_Y0 + 26.0, 496.0, _sk.WORK_H - 32.0, f_reg, f_bld, rev_dir=rev_dir, stair_it=st)
                _sk.draw_view_header(c, rx_a + 248.0, _sk.WORK_Y0 + 16.0, f"PHỐI CẢNH 3D ĐỐI XỨNG — {stc['cluster_id']}", "Trục đo 3D", f_bld, f_reg=f_reg)
                bw_r = _sk.WORK_X1 - rx_b
                c.setFillColor(colors.HexColor("#F8FAFC"))
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(rx_b, _sk.WORK_Y0 + 26.0, bw_r, _sk.WORK_H - 32.0, fill=1, stroke=1)
                _sk.draw_text(c, rx_b + 14.0, _sk.WORK_Y1 - 30.0, "CHI TIẾT BẢN MÃ NEO TAY VỊN & ĐỈNH CẦU THANG", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=(rx_b, _sk.WORK_Y0 + 26.0, _sk.WORK_X1, _sk.WORK_Y1))
                specs_s = [
                    "• Thép bản mã đáy 120×120×8mm sơn tĩnh điện chống rỉ",
                    "• 04 bulông nở rút Inox 304 M10×100mm khoan cấy bản thang",
                    "• Pát kẹp tay vịn ren M8 liên kết khớp xoay đa góc",
                    "• Nẹp chuyển cốt sàn tầng trên bằng nhôm Anod chống xước",
                ]
                for li, stxt in enumerate(specs_s):
                    _sk.draw_text(c, rx_b + 14.0, _sk.WORK_Y1 - 65.0 - li * 26.0, stxt, f_reg, 6.2, region="work", clip_rect=(rx_b, _sk.WORK_Y0 + 26.0, _sk.WORK_X1, _sk.WORK_Y1), max_w=bw_r - 28.0, auto_shrink=True)
                _sk.draw_view_header(c, rx_b + bw_r * 0.5, _sk.WORK_Y0 + 16.0, "CHI TIẾT LIÊN KẾT BẢN MÃ & PHỤ KIỆN", "1 : 5", f_bld, f_reg=f_reg)

        elif kind == "RAILING_STEPS":
            w2 = (_sk.WORK_W - 14.0) * 0.5
            for pi, (ttl_p, specs_p) in enumerate([
                ("LAN CAN BAN CÔNG KÍNH / SẮT HỘP (H >= 1100mm)", [
                    "• Chiều cao bảo vệ H >= 1100mm từ mặt sàn hoàn thiện ban công",
                    "• Gờ bê tông xây chắn nước cao 120mm chống tràn nước ra mặt tiền",
                    "• Kính dán an toàn 10.38mm hoặc thép hộp mạ kẽm 40×80×1.8mm",
                    "• Bịt lỗ thoát tràn chữ nhật 60×100mm qua gờ ban công",
                ]),
                ("CHI TIẾT BẬC TAM CẤP SẢNH CHÍNH (3 BẬC · 450mm)", [
                    "• 03 bậc (450mm): Chiều cao bậc 150mm × Mặt bậc rộng 300mm",
                    "• Đá Granite đen Kim Sa cổ bậc + mặt bậc dày 20mm chống trơn",
                    "• Kết cấu gạch thẻ đặc xây M75 trên bê tông lót đá 4×6 dày 100mm",
                    "• Tạo dốc nhẹ ra sân trước i = 1.0% tránh đọng nước mưa cửa chính",
                ]),
            ]):
                bx = _sk.WORK_X0 + pi * (w2 + 14.0)
                by, bh = _sk.WORK_Y0 + 26.0, _sk.WORK_H - 32.0
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(bx, by, w2, bh, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#E2E8F0"))
                c.rect(bx + 60.0, by + 260.0, 320.0, 36.0, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#BAE6FD") if pi == 0 else colors.HexColor("#94A3B8"))
                if pi == 0:
                    c.rect(bx + 80.0, by + 296.0, 280.0, 170.0, fill=1, stroke=1)
                else:
                    for b_i in range(3):
                        c.rect(bx + 80.0 + b_i * 75.0, by + 296.0 + b_i * 42.0, 75.0, 42.0, fill=1, stroke=1)
                for li, lt in enumerate(specs_p):
                    _sk.draw_text(c, bx + 20.0, by + 185.0 - li * 24.0, lt, f_reg, 6.2, region="work", clip_rect=(bx, by, bx + w2, by + bh), max_w=w2 - 40.0, auto_shrink=True)
                _sk.draw_view_header(c, bx + w2 * 0.5, _sk.WORK_Y0 + 16.0, ttl_p, "1 : 20", f_bld, f_reg=f_reg)

        elif kind.startswith("WP_"):
            layers_map = {
                "WP_WC": [
                    ("Gạch men chống trơn 300×600mm", "#FEF3C7", "8mm"),
                    ("Keo dán gạch C2TE gốc xi măng", "#E2E8F0", "5mm"),
                    ("Lớp vữa tạo dốc i=1.5% về phễu thu", "#CBD5E1", "25..45mm"),
                    ("Chống thấm 2 thành phần + Lưới thủy tinh góc", "#0284C7", "2 lớp"),
                    ("Bản sàn BTCT cốt âm (-50mm) + Collar Sika cổ ống", "#94A3B8", "120mm"),
                ],
                "WP_ROOF": [
                    ("Gạch lá nem / Gạch chữ U chống nóng", "#FCA5A5", "25mm"),
                    ("Vữa lót + Lớp chống thấm đàn hồi gốc PU/Acrylic", "#0284C7", "2 lớp"),
                    ("Vữa xốp / Xỉ than tạo dốc về sê nô i=2.0%", "#CBD5E1", "30..80mm"),
                    ("Bo vát góc vữa M75 (45×45mm) + Lưới gia cường chân tường", "#64748B", "45mm"),
                    ("Bản sàn BTCT mái đổ liền khối + Phụ gia B6", "#94A3B8", "120mm"),
                ],
                "WP_BALCONY": [
                    ("Gạch lát ngoại thất nhám chống trượt R11", "#FDE68A", "10mm"),
                    ("Vữa tạo dốc về lỗ thu tràn i=1.5%", "#CBD5E1", "25mm"),
                    ("Màng chống thấm quét vén lên gờ tường >= 250mm", "#0284C7", "2 lớp"),
                    ("Sàn BTCT ban công hạ cốt -30mm so với nền phòng", "#94A3B8", "120mm"),
                ],
                "WP_PLINTH": [
                    ("Gạch Granite / Đá tự nhiên nền tầng 1 (±0.000)", "#F1F5F9", "10mm"),
                    ("Lớp vữa xi măng M75 lát nền phẳng", "#E2E8F0", "30mm"),
                    ("Bê tông lót B10 mác 100 cốt thép Ø6a200 (nền đầm chặt)", "#94A3B8", "100mm"),
                    ("Màng nilon chống ẩm + Đá dăm 4×6 đầm chặt", "#64748B", "100mm"),
                ],
            }
            layers = layers_map[kind]
            bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 520.0, _sk.WORK_H - 32.0
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(bx, by, bw, bh, fill=1, stroke=1)
            ly0 = by + bh - 120.0
            for idx_l, (lname, lhex, lthk) in enumerate(layers):
                y_row = ly0 - idx_l * 62.0
                c.setFillColor(colors.HexColor(lhex))
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.rect(bx + 60.0, y_row, 340.0, 44.0, fill=1, stroke=1)
                _sk.draw_text(c, bx + 70.0, y_row + 18.0, f"{idx_l + 1}. {lname}", f_bld, 6.2, region="work", clip_rect=(bx + 60.0, y_row, bx + 400.0, y_row + 44.0), max_w=270.0, auto_shrink=True)
                _sk.draw_text(c, bx + 412.0, y_row + 18.0, lthk, f_bld, 6.4, color_hex="#DC2626", region="work")
            _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, "MẶT CẮT CẤU TẠO CÁC LỚP CHI TIẾT", "1 : 10", f_bld, f_reg=f_reg)

            rx_b = _sk.WORK_X0 + bw + 14.0
            rw_b = _sk.WORK_X1 - rx_b
            tbl = _sk.VectorTable(
                [_sk.TableColumn("TT", 30.0, "center"), _sk.TableColumn("Lớp vật liệu cấu tạo", rw_b - 105.0, "left"), _sk.TableColumn("Chiều dày", 75.0, "right")],
                font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.6, max_lines_per_cell=1,
            )
            tbl.draw_rows_fit(c, rx_b, _sk.WORK_Y1 - 24.0, _sk.WORK_Y0 + 28.0, [
                {"cells": [str(i + 1), ln, lt]} for i, (ln, _, lt) in enumerate(layers)
            ])

        elif kind == "CEIL_DETAIL":
            bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 560.0, _sk.WORK_H - 32.0
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(bx, by, bw, bh, fill=1, stroke=1)
            # Draw 1:5 LED cove section schematic
            cx0, cy0 = bx + 90.0, by + 310.0
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(cx0, cy0 + 180.0, 380.0, 26.0, fill=1, stroke=1)  # BTCT slab
            c.setStrokeColor(colors.HexColor("#475569"))
            c.line(cx0 + 40.0, cy0 + 180.0, cx0 + 40.0, cy0 + 60.0)  # ty ren M6
            c.line(cx0 + 260.0, cy0 + 180.0, cx0 + 260.0, cy0)      # ty ren M6 lower step
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(cx0, cy0 + 50.0, 170.0, 12.0, fill=1, stroke=1)  # Upper gypsum
            c.rect(cx0 + 130.0, cy0, 250.0, 12.0, fill=1, stroke=1) # Lower step gypsum
            c.rect(cx0 + 130.0, cy0 + 12.0, 12.0, 38.0, fill=1, stroke=1)  # Vertical fascia
            c.setFillColor(colors.HexColor("#F59E0B"))
            c.rect(cx0 + 145.0, cy0 + 14.0, 14.0, 10.0, fill=1, stroke=1)  # LED strip in cove
            _sk.draw_text(c, cx0 + 165.0, cy0 + 17.0, "DÂY ĐÈN LED HẮT 3000K + THANH NHÔM TẢN NHIỆT", f_bld, 6.0, color_hex="#B45309", region="work")
            _sk.draw_text(c, cx0 + 50.0, cy0 + 130.0, "TY TREO M6 @900mm · THANH CHÍNH C450 · THANH PHỤ U27/U18 @406mm", f_reg, 5.8, region="work")
            _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, "MẶT CẮT KHE ĐÈN LED HẮT GIẬT CẤP (1:5 / 1:10)", "1 : 5", f_bld, f_reg=f_reg)

            rx_b = _sk.WORK_X0 + bw + 14.0
            rw_b = _sk.WORK_X1 - rx_b
            ceil_area = sum(
                (float(sp["rect_mm"][2]) * float(sp["rect_mm"][3])) / 1_000_000.0
                for sp in (spec.get("spaces") or [])
                if isinstance(sp, dict) and sp.get("rect_mm") and not ("wc" in str(sp.get("kind", "")).lower())
            ) or 65.0
            tbl = _sk.VectorTable(
                [_sk.TableColumn("Vật tư trần thạch cao", rw_b - 90.0, "left"), _sk.TableColumn("Khối lượng", 90.0, "right")],
                font_reg=f_reg, font_bld=f_bld, font_size=5.9, row_pad_y=2.4, max_lines_per_cell=1,
            )
            tbl.draw_rows_fit(c, rx_b, _sk.WORK_Y1 - 24.0, _sk.WORK_Y0 + 28.0, [
                {"cells": ["Tấm thạch cao Gyproc 9mm tiêu chuẩn", f"{ceil_area * 0.85:.1f} m²"]},
                {"cells": ["Tấm thạch cao chống ẩm (khu WC/Bếp)", f"{ceil_area * 0.20:.1f} m²"]},
                {"cells": ["Hệ khung xương Vĩnh Tường Basi/Alpha", f"{ceil_area * 1.05:.1f} m²"]},
                {"cells": ["Đèn LED dây hắt khe trần 3000K 12W/m", f"{max(24.0, ceil_area * 0.6):.0f} md"]},
            ])

        c.showPage()
        codes.append(code)
    del placer
    return codes


def render_group5_openings(
    c,
    spec: dict[str, Any],
    plan: list[dict[str, Any]],
    cat_items: dict[str, Any],
    tb_fn,
    total_sheets: int,
    f_reg: str,
    f_bld: str,
    company_dir: str | None,
) -> list[str]:
    """Render Group 5 Opening Schedule summary sheets + 1 dedicated detail sheet per unique mark."""
    del cat_items
    codes: list[str] = []
    idx_map = {p["code"]: i + 1 for i, p in enumerate(plan)}
    profiles_db = _load_door_profiles()

    for item in plan:
        if item.get("group") != "G5":
            continue
        code = item["code"]
        s_idx = idx_map[code]
        kind = item["kind"]
        tb_fn(c, spec, code, item["title"], item.get("scale", "1 : 15"), f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)

        if kind == "OPENING_SCHED":
            rows_slice = item.get("rows_slice") or []
            n_cols = min(3, max(1, len(rows_slice)))
            n_rows = (len(rows_slice) + n_cols - 1) // n_cols
            cw = (_sk.WORK_W - (n_cols - 1) * 12.0) / n_cols
            ch = (_sk.WORK_H - 195.0 - max(0, n_rows - 1) * 10.0) / max(1, n_rows)
            for ri, row in enumerate(rows_slice):
                ci, rj = ri % n_cols, ri // n_cols
                bx = _sk.WORK_X0 + ci * (cw + 12.0)
                by = _sk.WORK_Y1 - 16.0 - (rj + 1) * ch - rj * 10.0
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#475569"))
                c.rect(bx, by, cw, ch, fill=1, stroke=1)
                _draw_door_elevation_mini(c, bx + 8.0, by + 34.0, cw - 16.0, ch - 52.0, row, f_reg, f_bld, show_dims=True)
                lbl = f"{row['mark']} · {int(row['width_mm'])}×{int(row['height_mm'])}mm · SL: {row['count']} bộ"
                _sk.draw_centred_text(c, bx + cw * 0.5, by + 12.0, lbl, f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=(bx, by, bx + cw, by + ch), max_w=cw - 12.0, auto_shrink=True)

            # Bottom compact summary table of this slice
            tbl = _sk.VectorTable(
                [
                    _sk.TableColumn("Ký hiệu", 56.0, "center"),
                    _sk.TableColumn("Kích thước (R×C mm)", 110.0, "center"),
                    _sk.TableColumn("Tầng", 90.0, "center"),
                    _sk.TableColumn("SL", 40.0, "center"),
                    _sk.TableColumn("Mô tả chủng loại vật liệu cửa", _sk.WORK_W - 296.0, "left"),
                ],
                font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=1.8, max_lines_per_cell=1,
            )
            tbl_rows = [
                {
                    "cells": [
                        r["mark"],
                        f"{int(r['width_mm'])} × {int(r['height_mm'])}",
                        ", ".join(r.get("storeys") or []),
                        str(r["count"]),
                        str(r.get("name") or r.get("sku") or ""),
                    ]
                }
                for r in rows_slice
            ]
            tbl.draw_rows_fit(c, _sk.WORK_X0, _sk.WORK_Y0 + 178.0, _sk.WORK_Y0 + 12.0, tbl_rows)

        elif kind == "OPENING_DETAIL":
            row = item["row"]
            pkey = _select_door_profile_key(row)
            prof = profiles_db.get(pkey) or next(iter(profiles_db.values()), {})
            # Left box: 1:15 Door Elevation + Swing Plan + Vertical A-A / Horizontal B-B
            lx, ly, lw, lh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 500.0, _sk.WORK_H - 32.0
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(lx, ly, lw, lh, fill=1, stroke=1)
            _draw_door_elevation_mini(c, lx + 20.0, ly + 220.0, 310.0, lh - 245.0, row, f_reg, f_bld, show_dims=True)
            _sk.draw_view_header(c, lx + 175.0, ly + 202.0, f"MẶT ĐỨNG CỬA {row['mark']}", "1 : 15", f_bld, f_reg=f_reg)

            # Vertical Section A-A strip beside elevation
            ax0 = lx + 365.0
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.rect(ax0, ly + 250.0, 14.0, lh - 290.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#BAE6FD"))
            c.rect(ax0 + 4.0, ly + 262.0, 6.0, lh - 314.0, fill=1, stroke=1)
            _sk.draw_view_header(c, ax0 + 7.0, ly + 202.0, "MẶT CẮT A-A", "1 : 15", f_bld, f_reg=f_reg)

            # Bottom left: Swing plan + Horizontal section B-B
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(lx + 20.0, ly + 24.0, lw - 40.0, 155.0, fill=1, stroke=1)
            ow_pt = min(105.0, max(45.0, float(row["width_mm"]) * 0.065))
            ox1, oy1 = lx + 185.0, ly + 105.0
            if float(row["width_mm"]) >= 1350.0:
                mid_x = ox1 + ow_pt * 0.5
                draw_door_swing_pdf(c, ox1, oy1, mid_x, oy1, 1.0, 0.0, ow_pt * 0.5, ow_pt * 0.5, "in", code_tag=row["mark"], f_bld=f_bld)
                draw_door_swing_pdf(c, mid_x, oy1, ox1 + ow_pt, oy1, 1.0, 0.0, ow_pt * 0.5, ow_pt * 0.5, "in", code_tag="", f_bld=f_bld)
            else:
                draw_door_swing_pdf(c, ox1, oy1, ox1 + ow_pt, oy1, 1.0, 0.0, ow_pt, ow_pt, "in", code_tag=row["mark"], f_bld=f_bld)
            _sk.draw_text(c, lx + 34.0, ly + 32.0, f"MẶT BẰNG MỞ CỬA & MẶT CẮT NGANG B-B · CAO BẬU CỬA: {int(row.get('sill_mm') or 0)}mm", f_bld, 6.0, color_hex="#1E3A8A", region="work", clip_rect=(lx, ly, lx + lw, ly + lh))

            # Right column: Profile system info, Bar table, Hardware/Steps, 3 enlarged profile sections (1:2.5)
            rx_b = _sk.WORK_X0 + lw + 14.0
            rw_b = _sk.WORK_X1 - rx_b
            _sk.draw_text(c, rx_b, _sk.WORK_Y1 - 22.0, str(prof.get("system_name") or "Hệ cửa tiêu chuẩn"), f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=(rx_b, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1), max_w=rw_b, auto_shrink=True)
            _sk.draw_text(c, rx_b, _sk.WORK_Y1 - 38.0, f"Vật liệu: {prof.get('alloy', '')} · Kính: {prof.get('glass_spec', '')}", f_reg, 5.8, region="work", clip_rect=(rx_b, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1), max_w=rw_b, auto_shrink=True)

            bars = prof.get("profiles") or []
            btbl = _sk.VectorTable(
                [
                    _sk.TableColumn("Mã thanh", 64.0, "center"),
                    _sk.TableColumn("Tên thanh profile", rw_b - 194.0, "left"),
                    _sk.TableColumn("KT (mm)", 68.0, "center"),
                    _sk.TableColumn("KL (kg/m)", 62.0, "right"),
                ],
                font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.8, max_lines_per_cell=1,
            )
            btbl.draw_rows_fit(
                c, rx_b, _sk.WORK_Y1 - 52.0, _sk.WORK_Y0 + 340.0,
                [{"cells": [b["code"], b["name"], b["dim_mm"], f"{b['weight_kg_m']}"]} for b in bars],
            )

            # Hardware & Installation Steps
            hy = _sk.WORK_Y0 + 318.0
            _sk.draw_text(c, rx_b, hy, "PHỤ KIỆN ĐỒNG BỘ & QUY TRÌNH LẮP ĐẶT:", f_bld, 6.2, color_hex="#1E3A8A", region="work")
            lines_hw = [f"• {h}" for h in (prof.get("hardware") or [])[:3]] + list((prof.get("install_steps") or [])[:3])
            for hi, htxt in enumerate(lines_hw):
                _sk.draw_text(c, rx_b + 4.0, hy - 15.0 - hi * 14.0, htxt, f_reg, 5.6, region="work", clip_rect=(rx_b, _sk.WORK_Y0 + 185.0, _sk.WORK_X1, _sk.WORK_Y1), max_w=rw_b - 8.0, auto_shrink=True)

            # 3 Enlarged Profile Cross-Sections (1:2.5 / 1:5)
            box3_w = (rw_b - 16.0) / 3.0
            sec_labels = ["KHUNG BAO (1:2.5)", "KHUNG CÁNH (1:2.5)", "NẸP KÍNH / NGƯỠNG (1:2.5)"]
            for bi, sl in enumerate(sec_labels):
                sx0 = rx_b + bi * (box3_w + 8.0)
                sy0 = _sk.WORK_Y0 + 26.0
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#475569"))
                c.rect(sx0, sy0, box3_w, 145.0, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#475569"))
                c.rect(sx0 + box3_w * 0.25, sy0 + 42.0, box3_w * 0.5, 68.0, fill=0, stroke=1)
                c.setFillColor(colors.HexColor("#BAE6FD"))
                c.rect(sx0 + box3_w * 0.44, sy0 + 54.0, box3_w * 0.12, 44.0, fill=1, stroke=1)
                _sk.draw_centred_text(c, sx0 + box3_w * 0.5, sy0 + 12.0, sl, f_bld, 5.4, color_hex="#1E3A8A", region="work", clip_rect=(sx0, sy0, sx0 + box3_w, sy0 + 145.0), max_w=box3_w - 8.0, auto_shrink=True)

        c.showPage()
        codes.append(code)
    return codes


__all__ = [
    "cluster_unique_stairs",
    "cluster_unique_wcs",
    "plan_group4_and_5_sheets",
    "render_group4_details",
    "render_group5_openings",
]
