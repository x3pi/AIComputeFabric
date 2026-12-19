"""Architectural Groups 4 & 5 Detail Sheets (`KT-..`: WC, Stairs, Railing, Waterproofing, Ceiling, Doors/Windows)."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..bim_families import get_family
from ..cad_symbols_2d import draw_door_swing_pdf, draw_family_svg_pdf, draw_fixture_symbol_pdf
from ..drawings_2d import opening_mark_map, opening_schedule_rows
from . import opening_details as _od
from . import render_bridge as _rb
from . import sheet_kit as _sk
from .dossier_standard import derive_project_dossier_profile


def _select_door_profile_key(row: dict[str, Any]) -> str:
    return _od.select_opening_system_key(row)


def _fixtures_in_rect(spec: dict[str, Any], sid: str, rect_mm: list[float]) -> list[dict[str, Any]]:
    rx, ry, rw, rd = [float(v) for v in rect_mm[:4]]
    out = []
    for fx in spec.get("fixtures") or []:
        if str(fx.get("storey_id") or "") != sid:
            continue
        pm = fx.get("pos_mm") or []
        if len(pm) < 2:
            continue
        if rx - 180.0 <= float(pm[0]) <= rx + rw + 180.0 and ry - 180.0 <= float(pm[1]) <= ry + rd + 180.0:
            out.append(fx)
    return out


def _wc_door_opening(spec: dict[str, Any], sid: str, rect_mm: list[float]) -> dict[str, Any] | None:
    rx, ry, rw, rd = [float(v) for v in rect_mm[:4]]
    walls = {w.get("id"): w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("storey_id") == sid}
    for op in spec.get("openings") or []:
        if op.get("storey_id") != sid or op.get("kind") != "door":
            continue
        hw = walls.get(op.get("host_wall_id"))
        if not hw or not hw.get("start_mm") or not hw.get("end_mm"):
            continue
        (x1, y1), (x2, y2) = hw["start_mm"][:2], hw["end_mm"][:2]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        off = float(op.get("offset_mm") or 0.0) + 0.5 * float(op.get("width_mm") or 800.0)
        px = float(x1) + (float(x2) - float(x1)) * (off / L)
        py = float(y1) + (float(y2) - float(y1)) * (off / L)
        if (rx - 280.0) <= px <= (rx + rw + 280.0) and (ry - 280.0) <= py <= (ry + rd + 280.0):
            return {**op, "_world_xy": (px, py)}
    return None


def cluster_unique_wcs(spec: dict[str, Any], *, allow_synthetic_fallback: bool = False) -> list[dict[str, Any]]:
    """Group 100% of real WC rooms into representative clusters `(WC1, WC2, ...)` without fabricating phantom WCs."""
    if spec.get("has_wc") is False:
        return []
    wcs = []
    for sp in spec.get("spaces") or []:
        if not isinstance(sp, dict) or not sp.get("rect_mm"):
            continue
        k = str(sp.get("kind") or "").lower()
        sid_s = str(sp.get("id") or "").lower()
        nm = str(sp.get("name") or "").lower()
        if any(tok in f"{k} {sid_s} {nm}" for tok in ("wc", "bath", "toilet", "restroom", "vệ sinh")):
            wcs.append(sp)
    if not wcs:
        # Check if any room contains sanitary toilet/shower fixtures even if room name was custom
        for sp in spec.get("spaces") or []:
            if not isinstance(sp, dict) or not sp.get("rect_mm"):
                continue
            sid = str(sp.get("storey_id") or "F1")
            fxs = _fixtures_in_rect(spec, sid, sp["rect_mm"])
            if any(any(t in f"{f.get('subtype', '')} {f.get('sku', '')}".lower() for t in ("toilet", "shower", "urinal")) for f in fxs):
                wcs.append(sp)
    if not wcs:
        if not allow_synthetic_fallback:
            return []
        return [{
            "cluster_id": "WC1",
            "wc_id": "SP-F1-WC1",
            "space": {"id": "SP-F1-WC1", "storey_id": "F1", "rect_mm": [200, 6950, 1950, 2300], "name": "WC1"},
            "storeys": ["F1"],
            "space_ids": ["SP-F1-WC1"],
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
                "space_ids": [str(sp.get("id") or cid)],
                "count": 1,
            }
        else:
            clusters[sig]["storeys"].append(sid)
            clusters[sig]["space_ids"].append(str(sp.get("id") or ""))
            clusters[sig]["count"] += 1
    out = list(clusters.values())
    for cl in out:
        sts = "-".join(dict.fromkeys(cl["storeys"]))
        cl["title_label"] = f"{cl['cluster_id']} ({sts})"
    return out


def cluster_unique_stairs(spec: dict[str, Any], *, allow_synthetic_fallback: bool = False) -> list[dict[str, Any]]:
    """Group 100% of real stairs into representative unique stair geometries (`TH1, TH2, ...`).

    Never fabricates phantom stairs for 1-storey buildings (`stairs=[]`).
    """
    if spec.get("has_stairs") is False:
        return []
    raw = [s for s in (spec.get("stairs") or []) if isinstance(s, dict) and s.get("rect_mm")]
    if not raw:
        if not allow_synthetic_fallback:
            return []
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

    # Group 4A: 100% unique WC clusters (2 sheets per unique WC cluster)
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

    # Group 4C: Balcony / Roof Railing & Entry Steps (adapts to ENTRY_STEPS_PORCH when building has no balcony)
    prof = derive_project_dossier_profile(spec)
    if prof["has_balcony"]:
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": "CHI TIẾT LAN CAN BAN CÔNG, TAY VỊN MÁI & BẬC TAM CẤP SẢNH",
            "group": "G4",
            "kind": "RAILING_STEPS",
            "scale": "1 : 20 / 1 : 10",
        })
    else:
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"CHI TIẾT BẬC TAM CẤP SẢNH ({prof['entry_step_count']:02d} BẬC · +{prof['plinth_height_mm']}MM) & HIÊN ĐÓN",
            "group": "G4",
            "kind": "ENTRY_STEPS_PORCH",
            "scale": "1 : 20 / 1 : 10",
        })
    seq += 1

    # Group 4D: Dynamic Waterproofing & Construction Assembly Sheets (only emit topics present in building!)
    wp_topics: list[tuple[str, str]] = []
    if prof["has_wc"]:
        wp_topics.append(("WP_WC", "CHI TIẾT CẤU TẠO CHỐNG THẤM SÀN WC & CỔ ỐNG XUYÊN SÀN"))
    if prof["is_steel_roof"]:
        wp_topics.append(("WP_ROOF", f"CHI TIẾT CẤU TẠO MÁI DỐC ({prof['roof_label'].upper()}), XỐI THU NƯỚC & DIỀM MÁI"))
    else:
        wp_topics.append(("WP_ROOF", "CHI TIẾT CẤU TẠO CHỐNG THẤM SÀN MÁI BTCT & SÊ NÔ THU NƯỚC"))
    if prof["has_balcony"]:
        wp_topics.append(("WP_BALCONY", "CHI TIẾT CẤU TẠO CHỐNG THẤM BAN CÔNG, BỒN HOA & TƯỜNG NGOÀI"))
    wp_topics.append(("WP_PLINTH", "CHI TIẾT CẤU TẠO NỀN TẦNG 1, BẬC THỀM & KHE TÁCH LÚN"))

    for wp_k, wp_ttl in wp_topics:
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": wp_ttl,
            "group": "G4",
            "kind": wp_k,
            "scale": "1 : 10",
        })
        seq += 1

    # Group 4E: Stepped Gypsum Ceiling + LED Cove
    plan.append({
        "code": f"KT-{seq:02d}",
        "title": "CHI TIẾT KHUNG XƯƠNG TRẦN THẠCH CAO GIẬT CẤP & KHE ĐÈN LED HẮT",
        "group": "G4",
        "kind": "CEIL_DETAIL",
        "scale": "1 : 10 / 1 : 5",
    })
    seq += 1

    # Group 5: 11-Col Opening Schedule + 1 Dedicated Detail Sheet per Unique Opening Mark
    op_rows = opening_schedule_rows(spec, cat_items)
    rows_per_sched = 7
    n_sched_pages = max(1, (len(op_rows) + rows_per_sched - 1) // rows_per_sched)
    for sp_i in range(n_sched_pages):
        sfx = "" if n_sched_pages == 1 else f" (TỜ {sp_i + 1}/{n_sched_pages})"
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"BẢNG THỐNG KÊ HỆ THỐNG CỬA ĐI & CỬA SỔ TOÀN NHÀ{sfx}",
            "group": "G5",
            "kind": "OPENING_SCHED",
            "page_idx": sp_i,
            "rows_per_page": rows_per_sched,
            "rows_slice": op_rows[sp_i * rows_per_sched : (sp_i + 1) * rows_per_sched],
            "all_rows": op_rows,
            "scale": "1 : 50",
        })
        seq += 1

    for row in op_rows:
        mk = row["mark"]
        sys_key = _od.select_opening_system_key(row)
        row_with_sys = {**row, "system_key": sys_key}
        plan.append({
            "code": f"KT-{seq:02d}",
            "title": f"CHI TIẾT CỬA {mk} ({int(row['width_mm'])}×{int(row['height_mm'])}mm) — CẤU TẠO & PHỤ KIỆN",
            "group": "G5",
            "kind": "OPENING_DETAIL",
            "row": row_with_sys,
            "scale": "1 : 15 / 1 : 2.5",
        })
        seq += 1

    return plan


def _resolve_wc_fixture_skus(fxs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map actual WC room fixtures to canonical `(toilet, basin, shower)` entries (falling back cleanly if omitted)."""
    found: dict[str, dict[str, Any]] = {}
    for fx in fxs:
        sku = str(fx.get("sku") or "")
        sub = str(fx.get("subtype") or "").lower()
        su = sku.upper()
        if "toilet" not in found and (sub == "toilet" or "TOILET" in su):
            found["toilet"] = fx
        elif "basin" not in found and (sub == "basin" or "BASIN" in su or "LAVABO" in su):
            found["basin"] = fx
        elif "shower" not in found and (sub == "shower" or "SHOWER" in su):
            found["shower"] = fx
    return found


def render_group4_single_item(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
    rev_dir: str | None,
    cat_db: dict[str, Any],
) -> None:
    """Render the work-area contents of a single Group 4 architectural detail sheet."""
    kind = item["kind"]

    if kind == "WC_PLAN_3D":
        wc = item["wc"]
        sp = wc["space"]
        sid = str(sp.get("storey_id") or "F1")
        rect = [float(v) for v in (sp.get("rect_mm") or [0, 0, 1950, 2300])[:4]]
        rx0, ry0, rw, rd = rect
        px, py, pw, ph = _sk.WORK_X0, _sk.WORK_Y0 + 28.0, 500.0, _sk.WORK_H - 36.0
        p_clip = (px, py, px + pw, py + ph)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(px, py, pw, ph, fill=1, stroke=1)
        sc = min((pw - 148.0) / max(900.0, rw), (ph - 165.0) / max(900.0, rd))
        ox = px + 68.0 + 0.5 * ((pw - 124.0) - rw * sc)
        oy = py + 76.0 + 0.5 * ((ph - 150.0) - rd * sc)
        w_thk_pt = max(8.0, 100.0 * sc)

        # Surrounding hatched masonry wall ring around WC room
        _sk.draw_material_hatch_box(c, ox - w_thk_pt, oy + rd * sc, rw * sc + 2.0 * w_thk_pt, w_thk_pt, "brick", border_w=0.65)
        _sk.draw_material_hatch_box(c, ox - w_thk_pt, oy - w_thk_pt, rw * sc + 2.0 * w_thk_pt, w_thk_pt, "brick", border_w=0.65)
        _sk.draw_material_hatch_box(c, ox - w_thk_pt, oy, w_thk_pt, rd * sc, "brick", border_w=0.65)
        _sk.draw_material_hatch_box(c, ox + rw * sc, oy, w_thk_pt, rd * sc, "brick", border_w=0.65)

        # 300x600 floor tile grid + start origin marker (⊕) + drain (⊗) & slope arrows
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.rect(ox, oy, rw * sc, rd * sc, fill=1, stroke=0)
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
        # Tile origin ⊕ at SW corner
        org_x, org_y = ox + 150.0 * sc, oy + 150.0 * sc
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.75)
        c.circle(org_x, org_y, 4.2, fill=0, stroke=1)
        c.line(org_x - 5.5, org_y, org_x + 5.5, org_y)
        c.line(org_x, org_y - 5.5, org_x, org_y + 5.5)
        # Floor drain ⊗ & slope arrows
        dx_pt, dy_pt = ox + (rw - 240.0) * sc, oy + 240.0 * sc
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(0.85)
        c.circle(dx_pt, dy_pt, 5.2, fill=1, stroke=1)
        c.line(dx_pt - 3.5, dy_pt - 3.5, dx_pt + 3.5, dy_pt + 3.5)
        c.line(dx_pt - 3.5, dy_pt + 3.5, dx_pt + 3.5, dy_pt - 3.5)
        c.line(ox + 0.30 * rw * sc, oy + 0.68 * rd * sc, dx_pt - 8.0, dy_pt + 8.0)
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.3)
        c.rect(ox, oy, rw * sc, rd * sc, fill=0, stroke=1)
        c.restoreState()

        # WC Door swing & mark bubble
        wc_op = _wc_door_opening(spec, sid, rect)
        mk_map = opening_mark_map(spec, cat_db)
        wc_mark = mk_map.get(str((wc_op or {}).get("id") or ""), "Đ3")
        dw_wc = float((wc_op or {}).get("width_mm") or 750.0) * sc
        draw_door_swing_pdf(c, ox + 12.0, oy, ox + 12.0 + min(dw_wc, rw * sc * 0.48), oy, 1.0, 0.0, min(dw_wc, rw * sc * 0.48), min(dw_wc * 0.9, rd * sc * 0.38), "in_pos", code_tag="", f_bld=f_bld)
        _sk.draw_opening_mark_bubble(c, ox + 12.0 + min(dw_wc, rw * sc * 0.48) * 0.5, oy - w_thk_pt - 9.0, wc_mark, f_bld, r=5.8, clip_rect=p_clip)

        # Draw actual fixtures inside WC + collect centerline coordinates for 2-tier dims
        fxs = _fixtures_in_rect(spec, sid, rect)
        fx_x_mm: list[float] = [0.0, rw]
        fx_y_mm: list[float] = [0.0, rd]
        for fx in fxs:
            pm = fx.get("pos_mm") or [rx0 + rw * 0.5, ry0 + rd * 0.5]
            rel_x = max(180.0, min(rw - 180.0, float(pm[0]) - rx0))
            rel_y = max(180.0, min(rd - 180.0, float(pm[1]) - ry0))
            fx_x_mm.append(rel_x)
            fx_y_mm.append(rel_y)
            fx_x = ox + rel_x * sc
            fx_y = oy + rel_y * sc
            sz = fx.get("size_mm") or (get_family(str(fx.get("sku") or ""), cat_db).get("bbox_mm") or [450, 650, 750])
            sku_s = str(fx.get("sku") or fx.get("subtype") or "toilet")
            draw_fixture_symbol_pdf(
                c, sku_s, cat_db.get(sku_s, {}), fx_x, fx_y,
                max(10.0, float(sz[0]) * sc), max(10.0, float(sz[1]) * sc),
                rot_deg=float(fx.get("rot_deg") or 0.0), f_reg=f_reg, f_bld=f_bld,
            )
            if "SHOWER" in sku_s.upper():
                from ..enclosure_solver import solve_shower_enclosure

                sol_2d = solve_shower_enclosure(fx, spec, sp)
                p2d = sol_2d.get("plan_2d") or {}
                c.saveState()
                # Fixed tempered-glass partition double-lines matching 3D solver 1:1
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setLineWidth(1.4)
                for (gx0, gy0), (gx1, gy1) in p2d.get("glass_segments_mm") or []:
                    c.line(ox + (gx0 - rx0) * sc, oy + (gy0 - ry0) * sc, ox + (gx1 - rx0) * sc, oy + (gy1 - ry0) * sc)
                # Hinged glass door leaf + dashed 90-degree swing arc
                dseg = p2d.get("door_segment_mm")
                dhinge = p2d.get("door_hinge_mm")
                dvec = p2d.get("door_open_vec") or (0.0, -1.0)
                if dseg and dhinge:
                    (dx0, dy0), (dx1, dy1) = dseg
                    hx_p, hy_p = ox + (dhinge[0] - rx0) * sc, oy + (dhinge[1] - ry0) * sc
                    # Pick leaf endpoint farthest from hinge
                    p_a = (ox + (dx0 - rx0) * sc, oy + (dy0 - ry0) * sc)
                    p_b = (ox + (dx1 - rx0) * sc, oy + (dy1 - ry0) * sc)
                    tip = p_a if math.hypot(p_a[0] - hx_p, p_a[1] - hy_p) >= math.hypot(p_b[0] - hx_p, p_b[1] - hy_p) else p_b
                    r_leaf = math.hypot(tip[0] - hx_p, tip[1] - hy_p)
                    if r_leaf >= 4.0:
                        ox_v, oy_v = dvec[0] * r_leaf, dvec[1] * r_leaf
                        # Draw slightly ajar door leaf (30°) + dashed 90° swing arc
                        ang0 = math.atan2(tip[1] - hy_p, tip[0] - hx_p)
                        ang1 = math.atan2(oy_v, ox_v)
                        diff = ang1 - ang0
                        while diff > math.pi:
                            diff -= 2.0 * math.pi
                        while diff < -math.pi:
                            diff += 2.0 * math.pi
                        c.setStrokeColor(colors.HexColor("#0369A1"))
                        c.setLineWidth(1.0)
                        c.line(hx_p, hy_p, hx_p + r_leaf * math.cos(ang0 + diff * 0.45), hy_p + r_leaf * math.sin(ang0 + diff * 0.45))
                        c.setLineWidth(0.55)
                        c.setDash(2.5, 2.0)
                        c.arc(hx_p - r_leaf, hy_p - r_leaf, hx_p + r_leaf, hy_p + r_leaf, startAng=math.degrees(ang0), extent=math.degrees(diff))
                        c.setDash()
                sh_pt = p2d.get("showerhead_mm")
                if sh_pt:
                    c.setFillColor(colors.HexColor("#E0F2FE"))
                    c.setStrokeColor(colors.HexColor("#0369A1"))
                    c.setLineWidth(0.7)
                    c.circle(ox + (sh_pt[0] - rx0) * sc, oy + (sh_pt[1] - ry0) * sc, max(3.5, 90.0 * sc), fill=1, stroke=1)
                c.restoreState()

        # Fixture centerline positioning dims + overall room dims
        xs_sorted = sorted({round(v) for v in fx_x_mm})
        for idx_x in range(len(xs_sorted) - 1):
            span_x = xs_sorted[idx_x + 1] - xs_sorted[idx_x]
            if span_x >= 180:
                _sk.draw_linear_dim_tcvn(
                    c, ox + xs_sorted[idx_x] * sc, oy - w_thk_pt,
                    ox + xs_sorted[idx_x + 1] * sc, oy - w_thk_pt,
                    -22.0, f"{int(span_x)}", f_reg, font_size=4.8, clip_rect=p_clip,
                )
        _sk.draw_linear_dim_tcvn(c, ox, oy - w_thk_pt, ox + rw * sc, oy - w_thk_pt, -36.0, f"{int(round(rw))}", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=p_clip)

        ys_sorted = sorted({round(v) for v in fx_y_mm})
        for idx_y in range(len(ys_sorted) - 1):
            span_y = ys_sorted[idx_y + 1] - ys_sorted[idx_y]
            if span_y >= 180:
                _sk.draw_linear_dim_tcvn(
                    c, ox - w_thk_pt, oy + ys_sorted[idx_y] * sc,
                    ox - w_thk_pt, oy + ys_sorted[idx_y + 1] * sc,
                    -16.0, f"{int(span_y)}", f_reg, font_size=4.8, clip_rect=p_clip,
                )
        _sk.draw_linear_dim_tcvn(c, ox - w_thk_pt, oy, ox - w_thk_pt, oy + rd * sc, -30.0, f"{int(round(rd))}", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=p_clip)

        _sk.draw_text(c, px + 12.0, py + ph - 18.0, f"KT THÔNG THỦY: {int(rw)} × {int(rd)} mm · DỐC THOÁT SÀN i = 1.5% VỀ PHỄU THU (x)", f_bld, 6.0, color_hex="#1E3A8A", region="work", clip_rect=p_clip, max_w=pw - 24.0, auto_shrink=True)
        _sk.draw_text(c, px + 12.0, py + ph - 30.0, "(+) Điểm bắt đầu lát gạch nguyên 300×600 · Hạ cốt sàn âm -20..-50mm + Ngạch đá cửa", f_reg, 5.4, color_hex=_sk.Palette.INK, region="work", clip_rect=p_clip, max_w=pw - 24.0, auto_shrink=True)
        _sk.draw_view_header(c, px + pw * 0.5, _sk.WORK_Y0 + 18.0, f"MẶT BẰNG ĐỊNH VỊ THIẾT BỊ {wc['cluster_id']}", "1 : 20", f_bld, f_reg=f_reg)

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
            {"cells": ["Gạch nền / tường", "300×600 nhám R10 chống trơn / 300×600 ốp cao kịch trần 2400mm"]},
            {"cells": ["Chống thấm sàn", "SikaTop Seal-107 2 lớp + lưới thủy tinh vén chân tường cao 300mm"]},
            {"cells": ["Số lượng điển hình", f"{wc['count']} phòng ({', '.join(dict.fromkeys(wc['storeys']))})"]},
            {"cells": ["Cấp nước nóng/lạnh", "Ống PPR PN16/PN20 D20-D25 đi âm tường +0.55m / +1.05m"]},
        ])

    elif kind == "WC_WALLS":
        wc = item["wc"]
        sp = wc["space"]
        sid = str(sp.get("storey_id") or "F1")
        rect = [float(v) for v in (sp.get("rect_mm") or [0, 0, 1950, 2300])[:4]]
        rx0, ry0, rw, rd = rect
        fxs = _fixtures_in_rect(spec, sid, rect)
        role_fxs = _resolve_wc_fixture_skus(fxs)
        wc_op = _wc_door_opening(spec, sid, rect)
        mk_map = opening_mark_map(spec, cat_db)
        wc_mark = mk_map.get(str((wc_op or {}).get("id") or ""), "Đ3")

        toilet_fx = role_fxs.get("toilet") or {}
        basin_fx = role_fxs.get("basin") or {}
        shower_fx = role_fxs.get("shower") or {}

        toilet_sku = str(toilet_fx.get("sku") or "SAN-TOILET-1PC-305")
        basin_sku = str(basin_fx.get("sku") or "SAN-LAVABO-CAB")
        shower_sku = str(shower_fx.get("sku") or "SAN-SHOWER-GLASS")
        door_sku = "DR-SINGLE-900"

        toilet_fam = get_family(toilet_sku, cat_db)
        basin_fam = get_family(basin_sku, cat_db)
        shower_fam = get_family(shower_sku, cat_db)

        t_bb = toilet_fam.get("bbox_mm") or [380, 700, 760]
        b_bb = basin_fam.get("bbox_mm") or [600, 480, 820]
        s_bb = shower_fam.get("bbox_mm") or [900, 900, 2150]
        d_w_mm = float((wc_op or {}).get("width_mm") or 750.0)
        d_h_mm = float((wc_op or {}).get("height_mm") or 2200.0)

        t_cx_mm = max(350.0, min(rw - 350.0, float((toilet_fx.get("pos_mm") or [rx0 + rw * 0.45])[0]) - rx0))
        b_cx_mm = max(420.0, min(rd - 420.0, float((basin_fx.get("pos_mm") or [0, ry0 + rd * 0.48])[1]) - ry0))
        s_cx_mm = max(480.0, min(rw - 480.0, rw - 480.0))
        d_cx_mm = max(450.0, min(rd - 450.0, 520.0))

        panels = [
            ("VÁCH A — MẶT ĐỨNG BỒN CẦU & VÒI XỊT", rw, "toilet", toilet_sku, t_cx_mm, 0.0, float(t_bb[0]), float(t_bb[2]), "Tâm cấp nước +200mm · Lô giấy +650mm · Két bệt +760mm"),
            ("VÁCH B — MẶT ĐỨNG TỦ CHẬU LAVABO & GƯƠNG", rd, "basin", basin_sku, b_cx_mm, 0.0, float(b_bb[0]), float(b_bb[2]), "Mặt bàn đá Lavabo +820mm · Gương soi +1050..1950mm"),
            ("VÁCH C — MẶT ĐỨNG VÁCH KÍNH & SEN TẮM ĐỨNG", rw, "shower", shower_sku, s_cx_mm, 0.0, min(rw * 0.58, float(s_bb[0])), 2150.0, "Củ sen nóng lạnh +1050mm · Bát sen mưa +2150mm · Kính 10mm"),
            ("VÁCH D — MẶT ĐỨNG CỬA ĐI WPC & QUẠT HÚT", rd, "door", door_sku, d_cx_mm, 30.0, min(rd * 0.52, d_w_mm), d_h_mm, f"Cửa {wc_mark} ({int(d_w_mm)}×{int(d_h_mm)}) · Ngạch đá +30mm · Quạt hút +2250mm"),
        ]
        cw = (_sk.WORK_W - 14.0) * 0.5
        ch = (_sk.WORK_H - 18.0) * 0.5
        wall_h_mm = 2400.0

        for pi, (ptitle, pw_mm, p_role, p_sku, cx_mm, z0_mm, fw_mm, fh_mm, pnote) in enumerate(panels):
            col_i, row_i = pi % 2, 1 - (pi // 2)
            bx = _sk.WORK_X0 + col_i * (cw + 14.0)
            by = _sk.WORK_Y0 + row_i * (ch + 14.0)
            b_clip = (bx, by, bx + cw, by + ch)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(bx, by, cw, ch, fill=1, stroke=1)
            sc = min((cw - 110.0) / max(1200.0, pw_mm), (ch - 112.0) / (wall_h_mm + 180.0))
            wx0 = bx + 38.0 + 0.5 * ((cw - 92.0) - pw_mm * sc)
            wy0 = by + 60.0

            # Floor slab strip below wall + 300x600 ceramic wall tile grid
            _sk.draw_material_hatch_box(c, wx0 - 6.0, wy0 - 8.0, pw_mm * sc + 12.0, 8.0, "rc", border_w=0.55)
            c.saveState()
            c.setFillColor(colors.HexColor("#FAFBFD"))
            c.rect(wx0, wy0, pw_mm * sc, wall_h_mm * sc, fill=1, stroke=0)
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.42)
            tx = 300.0
            while tx < pw_mm:
                c.line(wx0 + tx * sc, wy0, wx0 + tx * sc, wy0 + wall_h_mm * sc)
                tx += 300.0
            ty = 600.0
            while ty < wall_h_mm:
                c.line(wx0, wy0 + ty * sc, wx0 + pw_mm * sc, wy0 + ty * sc)
                ty += 600.0
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.2)
            c.rect(wx0, wy0, pw_mm * sc, wall_h_mm * sc, fill=0, stroke=1)
            c.restoreState()

            # Single-Source LOD-350 Family SVG Front Projection (`draw_family_svg_pdf`)
            fx_cx_pt = wx0 + cx_mm * sc
            fx_yb_pt = wy0 + z0_mm * sc
            draw_family_svg_pdf(c, p_sku, "front", fx_cx_pt, fx_yb_pt, fw_mm * sc, fh_mm * sc)

            # Role-specific architectural accessories & height dimensions
            if p_role == "basin":
                # Framed vanity mirror above Lavabo (+1050 .. +1950mm)
                mw_pt = fw_mm * sc * 0.92
                mh_pt = 880.0 * sc
                my0 = wy0 + 1050.0 * sc
                _sk.draw_material_hatch_box(c, fx_cx_pt - mw_pt * 0.5, my0, mw_pt, mh_pt, "glass", border_w=0.8)
                _sk.draw_linear_dim_tcvn(c, wx0, wy0, wx0, wy0 + fh_mm * sc, -13.0, f"{int(fh_mm)}", f_reg, font_size=4.6, clip_rect=b_clip)
            elif p_role == "toilet":
                # Bidet spray holder & paper roll holder beside WC
                c.saveState()
                c.setFillColor(colors.HexColor("#CBD5E1"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(0.6)
                c.rect(fx_cx_pt + fw_mm * sc * 0.72, wy0 + 620.0 * sc, 7.0, 5.5, fill=1, stroke=1)
                c.circle(fx_cx_pt - fw_mm * sc * 0.72, wy0 + 550.0 * sc, 2.5, fill=1, stroke=1)
                c.restoreState()
                _sk.draw_linear_dim_tcvn(c, wx0, wy0, wx0, wy0 + fh_mm * sc, -13.0, f"{int(fh_mm)}", f_reg, font_size=4.6, clip_rect=b_clip)
            elif p_role == "shower":
                _sk.draw_linear_dim_tcvn(c, wx0, wy0, wx0, wy0 + 1050.0 * sc, -13.0, "1050", f_reg, font_size=4.6, clip_rect=b_clip)
                _sk.draw_linear_dim_tcvn(c, wx0, wy0 + 1050.0 * sc, wx0, wy0 + 2150.0 * sc, -13.0, "1100", f_reg, font_size=4.6, clip_rect=b_clip)
            elif p_role == "door":
                # Granite threshold stone (30mm) + wall exhaust fan (+2150mm) + door mark bubble
                _sk.draw_material_hatch_box(c, fx_cx_pt - fw_mm * sc * 0.5, wy0, fw_mm * sc, 30.0 * sc, "stone_tile", bg_hex="#CBD5E1", border_w=0.65)
                fan_x = wx0 + pw_mm * sc - 26.0
                fan_y = wy0 + 2050.0 * sc
                c.saveState()
                c.setFillColor(colors.HexColor("#F1F5F9"))
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(0.6)
                c.rect(fan_x, fan_y, 16.0, 16.0, fill=1, stroke=1)
                c.circle(fan_x + 8.0, fan_y + 8.0, 5.5, fill=0, stroke=1)
                c.restoreState()
                _sk.draw_opening_mark_bubble(c, fx_cx_pt, wy0 + fh_mm * sc * 0.62, wc_mark, f_bld, r=5.6, clip_rect=b_clip)
                _sk.draw_linear_dim_tcvn(c, wx0, wy0, wx0, wy0 + fh_mm * sc, -13.0, f"{int(fh_mm)}", f_reg, font_size=4.6, clip_rect=b_clip)

            # Horizontal centerline + overall wall width dims
            _sk.draw_linear_dim_tcvn(c, wx0, wy0, fx_cx_pt, wy0, -14.0, f"{int(round(cx_mm))}", f_reg, font_size=4.6, clip_rect=b_clip)
            _sk.draw_linear_dim_tcvn(c, fx_cx_pt, wy0, wx0 + pw_mm * sc, wy0, -14.0, f"{int(round(pw_mm - cx_mm))}", f_reg, font_size=4.6, clip_rect=b_clip)

            # Right-hand elevation markers
            c.saveState()
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.55)
            for h_mm in (820.0, 1050.0, 2200.0, 2400.0):
                yy = wy0 + h_mm * sc
                c.line(wx0 + pw_mm * sc + 2.0, yy, wx0 + pw_mm * sc + 20.0, yy)
                _sk.draw_text(c, wx0 + pw_mm * sc + 4.0, yy + 1.6, f"+{h_mm/1000:.2f}m", f_reg, 4.9, color_hex="#DC2626", region="work", clip_rect=b_clip)
            c.restoreState()
            _sk.draw_text(c, bx + 10.0, by + 31.5, pnote, f_reg, 5.4, color_hex=_sk.Palette.INK, region="work", clip_rect=b_clip, max_w=cw - 20.0, auto_shrink=True)
            _sk.draw_view_header(c, bx + cw * 0.5, by + 18.5, ptitle, "1 : 25", f_bld, f_reg=f_reg, clip_rect=b_clip)

    elif kind in ("STAIR_PLAN", "STAIR_SEC", "STAIR_STEP", "STAIR_3D"):
        prof = derive_project_dossier_profile(spec)
        stc = item["stair_cluster"]
        st = stc["stair"]
        r = [float(v) for v in (st.get("rect_mm") or [0, 0, 2600, 3800])[:4]]
        sw, sd = max(1800.0, r[2]), max(2400.0, r[3])
        st_sid = str(st.get("storey_id") or "F1")
        st_h_mm = next(
            (float(s.get("height_mm") or 3400.0) for s in (spec.get("storeys") or []) if isinstance(s, dict) and str(s.get("id")) == st_sid),
            3400.0,
        )
        tot_risers = int(st.get("risers") or max(15, int(round(st_h_mm / 168.0))))
        if tot_risers % 2 == 0 and not st.get("risers"):
            tot_risers += 1
        n_flight1 = max(7, tot_risers // 2)
        rh = round(st_h_mm / max(1, tot_risers), 1)
        rt = float(st.get("tread_mm") or max(240, min(300, int(round((sd * 0.72) / max(1, n_flight1))))))
        waist_mm = int(st.get("waist_thickness_mm") or min(150, max(120, prof["typical_slab_thk_mm"])))
        if kind == "STAIR_PLAN":
            lx, ly, lw, lh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 500.0, _sk.WORK_H - 32.0
            l_clip = (lx, ly, lx + lw, ly + lh)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(lx, ly, lw, lh, fill=1, stroke=1)
            sc = min((lw - 96.0) / sw, (lh - 110.0) / sd)
            ox, oy = lx + 0.5 * (lw - sw * sc), ly + 0.5 * (lh - sd * sc)
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.3)
            c.rect(ox, oy, sw * sc, sd * sc, fill=0, stroke=1)
            n_treads = n_flight1
            flight_len = sd * 0.72
            tread_d = flight_len / n_treads
            fw = (sw - 120.0) * 0.5 * sc
            for ti in range(n_treads + 1):
                yy = oy + ti * tread_d * sc
                c.line(ox, yy, ox + fw, yy)
                c.line(ox + sw * sc - fw, yy, ox + sw * sc, yy)
                if ti < n_treads:
                    _sk.draw_centred_text(c, ox + fw * 0.5, yy + 3.0, f"{ti+1}", f_bld, 5.5, region="work", clip_rect=l_clip)
                    _sk.draw_centred_text(c, ox + sw * sc - fw * 0.5, yy + 3.0, f"{tot_risers - ti}", f_bld, 5.5, region="work", clip_rect=l_clip)
            _sk.draw_linear_dim_tcvn(c, ox, oy, ox + sw * sc, oy, -16.0, f"{int(round(sw))}", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=l_clip)
            _sk.draw_linear_dim_tcvn(c, ox, oy, ox, oy + sd * sc, -16.0, f"{int(round(sd))}", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=l_clip)
            _sk.draw_text(
                c, ox + 10.0, oy + sd * sc - 16.0,
                f"CHIẾU NGHỈ · SÀN BTCT {prof['concrete_code']} DÀY {waist_mm}mm ({tot_risers} BẬC)",
                f_bld, 5.6, color_hex="#1E3A8A", region="work", clip_rect=l_clip, max_w=sw * sc - 20.0, auto_shrink=True,
            )
            _sk.draw_view_header(c, lx + lw * 0.5, _sk.WORK_Y0 + 16.0, f"MẶT BẰNG CẦU THANG {stc['cluster_id']}", "1 : 25", f_bld, f_reg=f_reg)
            rx_b = _sk.WORK_X0 + lw + 14.0
            _rb.draw_view_in_box(c, spec, f"stair_3d_{stc['stair_id']}_cam1", rx_b, _sk.WORK_Y0 + 26.0, _sk.WORK_X1 - rx_b, _sk.WORK_H - 32.0, f_reg, f_bld, rev_dir=rev_dir, stair_it=st)
            _sk.draw_view_header(c, rx_b + (_sk.WORK_X1 - rx_b) * 0.5, _sk.WORK_Y0 + 16.0, f"PHỐI CẢNH 3D GÓC 1 — {stc['cluster_id']}", "Trục đo 3D", f_bld, f_reg=f_reg)

        elif kind == "STAIR_SEC":
            bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, _sk.WORK_W, _sk.WORK_H - 32.0
            b_clip = (bx, by, bx + bw, by + bh)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(bx, by, bw, bh, fill=1, stroke=1)
            n_r = n_flight1
            sc = min((bw - 180.0) / max(3600.0, n_r * rt + 1300.0), (bh - 160.0) / max(3400.0, n_r * rh + 2250.0))
            ox, oy = bx + 95.0, by + 72.0
            # RC waist slab + landing hatched polygon
            waist_thk = waist_mm * sc
            c.saveState()
            pth_rc = c.beginPath()
            pth_rc.moveTo(ox, oy)
            for si in range(n_r):
                pth_rc.lineTo(ox + si * rt * sc, oy + (si + 1) * rh * sc)
                pth_rc.lineTo(ox + (si + 1) * rt * sc, oy + (si + 1) * rh * sc)
            pth_rc.lineTo(ox + (n_r * rt + 1100.0) * sc, oy + n_r * rh * sc)
            pth_rc.lineTo(ox + (n_r * rt + 1100.0) * sc, oy + n_r * rh * sc - waist_thk)
            pth_rc.lineTo(ox + n_r * rt * sc, oy + n_r * rh * sc - waist_thk)
            pth_rc.lineTo(ox + rt * sc * 0.4, oy - waist_thk * 0.4)
            pth_rc.lineTo(ox, oy - waist_thk * 0.4)
            pth_rc.close()
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.3)
            c.drawPath(pth_rc, fill=1, stroke=1)
            _sk.draw_material_hatch_box(c, ox + n_r * rt * sc, oy + n_r * rh * sc - waist_thk, 1100.0 * sc, waist_thk, "rc", border_w=0.7)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setDash([5, 3], 0)
            c.line(ox + 3 * rt * sc, oy + 3 * rh * sc, ox + 3 * rt * sc, oy + (3 * rh + 2150.0) * sc)
            c.setDash()
            c.restoreState()
            _sk.draw_linear_dim_tcvn(c, ox, oy, ox + n_r * rt * sc, oy, -20.0, f"{int(round(n_r * rt))}", f_reg, font_size=5.1, clip_rect=b_clip)
            _sk.draw_linear_dim_tcvn(c, ox + (n_r * rt + 1100.0) * sc, oy, ox + (n_r * rt + 1100.0) * sc, oy + n_r * rh * sc, 20.0, f"{int(round(n_r * rh))}", f_reg, font_size=5.1, clip_rect=b_clip)
            _sk.draw_text(c, ox + 3 * rt * sc + 8.0, oy + (3 * rh + 1100.0) * sc, "THÔNG THỦY >= 2150mm (ĐẠT TCVN)", f_bld, 6.4, color_hex="#DC2626", region="work", clip_rect=b_clip)
            _sk.draw_text(c, ox, oy + n_r * rh * sc + 28.0, f"H TẦNG = {int(round(st_h_mm))}mm ({tot_risers} BẬC) · CỔ BẬC h = {rh:.0f}mm · MẶT BẬC b = {int(round(rt))}mm · 2h + b = {int(round(2*rh+rt))}mm", f_bld, 6.2, color_hex="#1E3A8A", region="work", clip_rect=b_clip, max_w=bw - 120.0, auto_shrink=True)
            _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, f"MẶT CẮT DỌC CẦU THANG {stc['cluster_id']}", "1 : 25", f_bld, f_reg=f_reg)

        elif kind == "STAIR_STEP":
            w2 = (_sk.WORK_W - 14.0) * 0.5
            panels_st = [
                ("CHI TIẾT MŨI BẬC ĐÁ GRANITE & BẢN THANG BTCT", [
                    "1. Đá Granite mặt bậc dày 20mm, mũi bậc vươn 20mm bo R5",
                    "2. Đá cổ bậc dày 18mm + Lớp vữa xi măng M75 lót dày 20mm",
                    "3. 02 rãnh soi chỉ chống trượt 4×2mm cách mũi bậc 25mm",
                    f"4. Gạch thẻ xây tạo bậc trên bản thang nghiêng BTCT {prof['concrete_display']} dày {waist_mm}mm",
                ]),
                ("CHI TIẾT TAY VỊN, LAN CAN CẦU THANG & TRỤ NEO", [
                    "1. Tay vịn Ø60mm cao 900mm tính từ mũi bậc theo QCVN 04:2021",
                    "2. Lan can kính cường lực 12mm / con tiện kẹp trụ Inox 304 đặc dày 10mm",
                    "3. Bản mã thép 120×120×8mm bắt 04 bulông nở hóa chất M10",
                    "4. Khe hở an toàn <= 100mm đảm bảo an toàn chống lọt trẻ em",
                ]),
            ]
            for pi, (ttl_p, lines_p) in enumerate(panels_st):
                bx = _sk.WORK_X0 + pi * (w2 + 14.0)
                by, bh = _sk.WORK_Y0 + 26.0, _sk.WORK_H - 32.0
                b_clip = (bx, by, bx + w2, by + bh)
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#334155"))
                c.rect(bx, by, w2, bh, fill=1, stroke=1)
                if pi == 0:
                    # Multi-layer hatched stair step section: RC slab + brick step + mortar bed + Granite tread & riser + anti-slip grooves + dims
                    sx0, sy0 = bx + 95.0, by + 265.0
                    _sk.draw_material_hatch_box(c, sx0, sy0, 270.0, 48.0, "rc", border_w=0.75)
                    _sk.draw_material_hatch_box(c, sx0 + 24.0, sy0 + 48.0, 224.0, 102.0, "brick", border_w=0.75)
                    _sk.draw_material_hatch_box(c, sx0 + 12.0, sy0 + 150.0, 240.0, 16.0, "concrete_mortar", border_w=0.55)
                    _sk.draw_material_hatch_box(c, sx0 + 8.0, sy0 + 48.0, 16.0, 118.0, "stone_tile", bg_hex="#CBD5E1", border_w=0.8)
                    _sk.draw_material_hatch_box(c, sx0 - 12.0, sy0 + 166.0, 268.0, 18.0, "stone_tile", bg_hex="#94A3B8", border_w=0.9)
                    # Anti-slip nosing grooves
                    c.setFillColor(colors.HexColor("#0F172A"))
                    c.rect(sx0 + 6.0, sy0 + 181.0, 4.0, 3.0, fill=1, stroke=0)
                    c.rect(sx0 + 14.0, sy0 + 181.0, 4.0, 3.0, fill=1, stroke=0)
                    _sk.draw_linear_dim_tcvn(c, sx0 - 12.0, sy0 + 184.0, sx0 + 256.0, sy0 + 184.0, 16.0, f"{int(round(rt + 20))} (Mặt bậc + mũi 20)", f_reg, font_size=5.0, clip_rect=b_clip)
                    _sk.draw_linear_dim_tcvn(c, sx0 + 256.0, sy0 + 48.0, sx0 + 256.0, sy0 + 184.0, 18.0, f"{int(round(rh))}", f_reg, font_size=5.0, clip_rect=b_clip)
                    _sk.draw_linear_dim_tcvn(c, sx0 - 12.0, sy0 + 166.0, sx0 - 12.0, sy0 + 184.0, -18.0, "20", f_reg, font_size=4.9, clip_rect=b_clip)
                else:
                    # Multi-layer hatched stair railing section: RC curb + steel baseplate + stainless post + 12mm glass + Ø60 wood handrail + dims
                    sx0, sy0 = bx + 115.0, by + 250.0
                    _sk.draw_material_hatch_box(c, sx0, sy0, 220.0, 52.0, "rc", border_w=0.75)
                    _sk.draw_material_hatch_box(c, sx0 + 44.0, sy0 + 52.0, 52.0, 8.0, "steel", border_w=0.75)
                    _sk.draw_material_hatch_box(c, sx0 + 64.0, sy0 + 60.0, 12.0, 150.0, "steel", border_w=0.7)
                    _sk.draw_material_hatch_box(c, sx0 + 92.0, sy0 + 74.0, 96.0, 132.0, "glass", border_w=0.75)
                    _sk.draw_material_hatch_box(c, sx0 + 48.0, sy0 + 210.0, 152.0, 22.0, "wood", bg_hex="#FDE68A", border_w=0.85)
                    _sk.draw_linear_dim_tcvn(c, sx0 + 48.0, sy0 + 52.0, sx0 + 48.0, sy0 + 232.0, -24.0, "900 (Cao tay vịn)", f_reg, font_size=5.0, clip_rect=b_clip)
                    _sk.draw_linear_dim_tcvn(c, sx0 + 92.0, sy0 + 206.0, sx0 + 188.0, sy0 + 206.0, 36.0, "Kính CL 12mm", f_reg, font_size=4.9, clip_rect=b_clip)

                for li, lt in enumerate(lines_p):
                    _sk.draw_text(c, bx + 20.0, by + 178.0 - li * 21.0, lt, f_reg, 6.0, region="work", clip_rect=b_clip, max_w=w2 - 40.0, auto_shrink=True)
                _sk.draw_view_header(c, bx + w2 * 0.5, _sk.WORK_Y0 + 16.0, ttl_p, "1 : 5", f_bld, f_reg=f_reg)

        elif kind == "STAIR_3D":
            rx_a, rx_b = _sk.WORK_X0, _sk.WORK_X0 + 510.0
            _rb.draw_view_in_box(c, spec, f"stair_3d_{stc['stair_id']}_cam2", rx_a, _sk.WORK_Y0 + 26.0, 496.0, _sk.WORK_H - 32.0, f_reg, f_bld, rev_dir=rev_dir, stair_it=st)
            _sk.draw_view_header(c, rx_a + 248.0, _sk.WORK_Y0 + 16.0, f"PHỐI CẢNH 3D ĐỐI XỨNG — {stc['cluster_id']}", "Trục đo 3D", f_bld, f_reg=f_reg)
            bw_r = _sk.WORK_X1 - rx_b
            r_clip = (rx_b, _sk.WORK_Y0 + 26.0, _sk.WORK_X1, _sk.WORK_Y1 - 6.0)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(rx_b, _sk.WORK_Y0 + 26.0, bw_r, _sk.WORK_H - 32.0, fill=1, stroke=1)
            # Enlarged baseplate vector detail
            px0, py0 = rx_b + 115.0, _sk.WORK_Y0 + 280.0
            _sk.draw_material_hatch_box(c, px0 - 30.0, py0, 240.0, 74.0, "rc", border_w=0.75)
            _sk.draw_material_hatch_box(c, px0 + 30.0, py0 + 74.0, 120.0, 12.0, "steel", border_w=0.8)
            _sk.draw_material_hatch_box(c, px0 + 76.0, py0 + 86.0, 28.0, 130.0, "steel", border_w=0.8)
            for b_off in (46.0, 134.0):
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(1.2)
                c.line(px0 + b_off, py0 + 22.0, px0 + b_off, py0 + 92.0)
            _sk.draw_linear_dim_tcvn(c, px0 + 30.0, py0 + 86.0, px0 + 150.0, py0 + 86.0, 140.0, "120", f_reg, font_size=5.0, clip_rect=r_clip)
            _sk.draw_text(c, rx_b + 14.0, _sk.WORK_Y1 - 30.0, "CHI TIẾT BẢN MÃ NEO TAY VỊN & ĐỈNH CẦU THANG", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip)
            specs_s = [
                "• Thép bản mã đáy 120×120×8mm sơn tĩnh điện chống rỉ",
                "• 04 bulông nở rút Inox 304 M10×100mm khoan cấy bản thang",
                "• Pát kẹp tay vịn ren M8 liên kết khớp xoay đa góc",
                "• Nẹp chuyển cốt sàn tầng trên bằng nhôm Anod chống xước",
            ]
            for li, stxt in enumerate(specs_s):
                _sk.draw_text(c, rx_b + 14.0, _sk.WORK_Y0 + 195.0 - li * 24.0, stxt, f_reg, 6.1, region="work", clip_rect=r_clip, max_w=bw_r - 28.0, auto_shrink=True)
            _sk.draw_view_header(c, rx_b + bw_r * 0.5, _sk.WORK_Y0 + 16.0, "CHI TIẾT LIÊN KẾT BẢN MÃ & PHỤ KIỆN", "1 : 5", f_bld, f_reg=f_reg)

    elif kind in ("RAILING_STEPS", "ENTRY_STEPS_PORCH"):
        prof = derive_project_dossier_profile(spec)
        ext = spec.get("exterior") or {}
        rail_style = str(ext.get("railingType") or "glass").lower()
        rail_desc = (
            "Thép hộp mạ kẽm sơn tĩnh điện 40×80 + song đứng @100mm"
            if "iron" in rail_style or "steel" in rail_style
            else "Kính dán cường lực 10.38mm + Tay vịn Inox 304 hộp 40×80"
        )
        n_st_e = max(1, int(prof["entry_step_count"]))
        riser_e = int(prof["entry_step_riser_mm"])
        plinth_e = int(prof["plinth_height_mm"])
        sl_thk_e = int(prof["typical_slab_thk_mm"])
        w2 = (_sk.WORK_W - 14.0) * 0.5
        if kind == "RAILING_STEPS":
            panel_defs = [
                ("LAN CAN BAN CÔNG AN TOÀN (H >= 1100mm)", [
                    "• Chiều cao lan can an toàn H = 1100mm từ mặt gạch hoàn thiện",
                    "• Gờ gạch/BTCT chắn nước cao 120mm + vén chống thấm >= 250mm",
                    f"• Hệ lan can: {rail_desc}",
                    f"• Bản sàn BTCT {prof['concrete_display']} dày {sl_thk_e}mm + chỉ nhỏ giọt 15×10mm",
                ]),
                (f"CHI TIẾT BẬC TAM CẤP SẢNH CHÍNH ({n_st_e:02d} BẬC · +{plinth_e}mm)", [
                    f"• {n_st_e:02d} bậc tam cấp (+{plinth_e}mm): Cao cổ bậc {riser_e}mm × Rộng mặt bậc 300mm",
                    "• Ốp đá Granite tự nhiên dày 20mm soi chỉ chống trơn trượt",
                    "• Xây gạch thẻ đặc M75 trên lớp BT lót B10 dày 100mm & cát đầm K95",
                    "• Tạo độ dốc thoát nước mặt sảnh ra sân i = 1.0%",
                ]),
            ]
        else:
            panel_defs = [
                (f"CHI TIẾT BẬC TAM CẤP SẢNH CHÍNH ({n_st_e:02d} BẬC · +{plinth_e}mm)", [
                    f"• {n_st_e:02d} bậc tam cấp (+{plinth_e}mm): Cao cổ bậc {riser_e}mm × Rộng mặt bậc 300mm",
                    "• Ốp đá Granite tự nhiên dày 20mm soi chỉ chống trơn trượt",
                    "• Xây gạch thẻ đặc M75 trên lớp BT lót B10 dày 100mm & cát đầm K95",
                    "• Khe tách lún chèn Mastic đàn hồi 15mm giữa bậc sảnh và đà kiềng",
                ]),
                ("CHI TIẾT THỀM HIÊN ĐÓN, BÓ VỈA & RÃNH THOÁT NƯỚC SÂN", [
                    f"• Thềm sảnh cốt ±0.000 đổ BT lót dày {prof['ground_slab_thk_mm']}mm lát đá/gạch chống trượt",
                    "• Bó vỉa hiên đá Granite vát mép + Rãnh thu nước mưa sân có song chắn",
                    "• Độ dốc mặt hiên i = 1.0–1.5% thoát nước triệt để ra ngoài sân",
                    "• Tường chân móng quét chống thấm ngược cao 300mm chống ẩm mao dẫn",
                ]),
            ]
        for pi, (ttl_p, specs_p) in enumerate(panel_defs):
            bx = _sk.WORK_X0 + pi * (w2 + 14.0)
            by, bh = _sk.WORK_Y0 + 26.0, _sk.WORK_H - 32.0
            b_clip = (bx, by, bx + w2, by + bh)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(bx, by, w2, bh, fill=1, stroke=1)
            if kind == "RAILING_STEPS" and pi == 0:
                sx0, sy0 = bx + 95.0, by + 265.0
                _sk.draw_material_hatch_box(c, sx0, sy0, 260.0, 34.0, "rc", border_w=0.75)
                _sk.draw_material_hatch_box(c, sx0 + 36.0, sy0 + 34.0, 224.0, 10.0, "stone_tile", border_w=0.6)
                _sk.draw_material_hatch_box(c, sx0, sy0 + 34.0, 36.0, 32.0, "brick", border_w=0.7)
                _sk.draw_material_hatch_box(c, sx0 + 10.0, sy0 + 66.0, 16.0, 152.0, "steel" if "iron" in rail_style else "glass", border_w=0.75)
                _sk.draw_material_hatch_box(c, sx0 + 4.0, sy0 + 218.0, 28.0, 14.0, "steel", border_w=0.8)
                _sk.draw_linear_dim_tcvn(c, sx0, sy0 + 44.0, sx0, sy0 + 232.0, -20.0, "1100", f_bld, font_size=5.1, color_hex=_sk.Palette.ACCENT_RED, clip_rect=b_clip)
                _sk.draw_linear_dim_tcvn(c, sx0 + 260.0, sy0, sx0 + 260.0, sy0 + 34.0, 16.0, str(sl_thk_e), f_reg, font_size=4.9, clip_rect=b_clip)
            elif (kind == "RAILING_STEPS" and pi == 1) or (kind == "ENTRY_STEPS_PORCH" and pi == 0):
                sx0, sy0 = bx + 76.0, by + 250.0
                _sk.draw_material_hatch_box(c, sx0 - 10.0, sy0, 310.0, 22.0, "earth", border_w=0.55)
                _sk.draw_material_hatch_box(c, sx0 - 10.0, sy0 + 22.0, 310.0, 16.0, "sand", border_w=0.55)
                _sk.draw_material_hatch_box(c, sx0 - 10.0, sy0 + 38.0, 310.0, 20.0, "concrete_mortar", border_w=0.65)
                draw_n = min(5, max(1, n_st_e))
                sw_step = min(78.0, 234.0 / draw_n)
                sh_step = min(38.0, 114.0 / draw_n)
                for b_i in range(draw_n):
                    bx_s = sx0 + 20.0 + b_i * sw_step
                    by_s = sy0 + 58.0 + b_i * sh_step
                    _sk.draw_material_hatch_box(c, bx_s, sy0 + 58.0, sw_step, (b_i + 1) * sh_step - 6.0, "brick", border_w=0.7)
                    _sk.draw_material_hatch_box(c, bx_s - 4.0, by_s + sh_step - 6.0, sw_step + 4.0, 6.5, "stone_tile", bg_hex="#94A3B8", border_w=0.8)
                    _sk.draw_linear_dim_tcvn(c, bx_s, sy0 + 58.0 + draw_n * sh_step + 8.0, bx_s + sw_step, sy0 + 58.0 + draw_n * sh_step + 8.0, 12.0, "300", f_reg, font_size=4.8, clip_rect=b_clip, draw_ext=False)
                _sk.draw_linear_dim_tcvn(c, sx0 + 20.0 + draw_n * sw_step, sy0 + 58.0, sx0 + 20.0 + draw_n * sw_step, sy0 + 58.0 + draw_n * sh_step, 18.0, f"{plinth_e} ({n_st_e}×{riser_e})", f_bld, font_size=5.0, color_hex=_sk.Palette.ACCENT_RED, clip_rect=b_clip)
            else:
                # Porch apron + perimeter drain trench + wall plinth waterproofing
                sx0, sy0 = bx + 76.0, by + 260.0
                _sk.draw_material_hatch_box(c, sx0, sy0, 300.0, 26.0, "earth", border_w=0.55)
                _sk.draw_material_hatch_box(c, sx0, sy0 + 26.0, 300.0, 18.0, "sand", border_w=0.55)
                _sk.draw_material_hatch_box(c, sx0 + 80.0, sy0 + 44.0, 220.0, 28.0, "rc", border_w=0.75)
                _sk.draw_material_hatch_box(c, sx0 + 80.0, sy0 + 72.0, 220.0, 10.0, "stone_tile", bg_hex="#CBD5E1", border_w=0.7)
                _sk.draw_material_hatch_box(c, sx0 + 260.0, sy0 + 82.0, 40.0, 130.0, "brick", border_w=0.8)
                # Perimeter U-drain channel at porch edge
                _sk.draw_material_hatch_box(c, sx0 + 24.0, sy0 + 32.0, 48.0, 40.0, "concrete_mortar", border_w=0.75)
                c.setFillColor(colors.white)
                c.rect(sx0 + 32.0, sy0 + 42.0, 32.0, 26.0, fill=1, stroke=1)
                _sk.draw_material_hatch_box(c, sx0 + 30.0, sy0 + 68.0, 36.0, 4.0, "steel", border_w=0.65)
                _sk.draw_linear_dim_tcvn(c, sx0 + 80.0, sy0 + 44.0, sx0 + 80.0, sy0 + 72.0, -18.0, f"{prof['ground_slab_thk_mm']}", f_reg, font_size=4.9, clip_rect=b_clip)
            for li, lt in enumerate(specs_p):
                _sk.draw_text(c, bx + 20.0, by + 178.0 - li * 22.0, lt, f_reg, 6.0, region="work", clip_rect=b_clip, max_w=w2 - 40.0, auto_shrink=True)
            _sk.draw_view_header(c, bx + w2 * 0.5, _sk.WORK_Y0 + 16.0, ttl_p, "1 : 20", f_bld, f_reg=f_reg)

    elif kind.startswith("WP_"):
        prof = derive_project_dossier_profile(spec)
        c_disp = prof["concrete_display"]
        sl_thk_s = f"{prof['typical_slab_thk_mm']}mm"
        gnd_thk_s = f"{prof['ground_slab_thk_mm']}mm"
        if prof["is_steel_roof"]:
            roof_wp_layers = [
                (f"Lớp lợp mái dốc ({prof['roof_label']}) + Vít chống dột EPDM", "steel", "Lớp lợp", 22.0),
                ("Hệ xà gồ / cầu phong thép hộp mạ kẽm chống rỉ", "steel", "40×40mm", 18.0),
                ("Màng cách nhiệt chống bức xạ & tấm lót chống thấm dột", "insulation", "50mm", 28.0),
                ("Máng xối / Sê-nô Inox 304 thu nước mưa + Chống thấm cổ ống", "water", "Inox 1.2mm", 20.0),
                (f"Dầm giằng đỉnh tường / Thu hồi BTCT {c_disp}", "rc", "200mm", 52.0),
            ]
        else:
            roof_wp_layers = [
                ("Gạch lá nem / Gạch chống nóng sân mái", "stone_tile", "25mm", 22.0),
                ("Lớp vữa bảo vệ + Màng chống thấm đàn hồi PU/Acrylic", "water", "2 lớp", 16.0),
                ("Lớp vữa nhẹ tạo dốc i=2.0% về sê-nô phễu thu", "concrete_mortar", "45mm", 32.0),
                ("Lớp cách nhiệt XPS / Bông khoáng chống bức xạ nhiệt", "insulation", "50mm", 30.0),
                (f"Bản sàn mái BTCT {c_disp} đổ liền khối chống thấm B6", "rc", sl_thk_s, 56.0),
            ]
        layers_map = {
            "WP_WC": [
                ("Gạch Porcelain nhám chống trơn 300×600mm", "stone_tile", "10mm", 22.0),
                ("Keo dán gạch C2TE gốc xi măng polyme", "concrete_mortar", "5mm", 14.0),
                ("Lớp vữa xi măng M75 tạo dốc i=1.5% về phễu thu", "sand", "30mm", 28.0),
                ("Màng chống thấm 2 thành phần SikaTop + Lưới góc", "water", "2 lớp", 16.0),
                (f"Bản sàn / Nền BTCT {c_disp} hạ cốt âm + Cổ ống chống thấm", "rc", sl_thk_s, 56.0),
            ],
            "WP_ROOF": roof_wp_layers,
            "WP_BALCONY": [
                ("Gạch lát ngoại thất nhám R11 chống trượt", "stone_tile", "10mm", 22.0),
                ("Vữa xi măng M75 tạo dốc về ống thoát tràn i=1.5%", "concrete_mortar", "25mm", 28.0),
                ("Lớp chống thấm gốc xi măng-polyme vén chân tường 250mm", "water", "2 lớp", 18.0),
                (f"Bản sàn BTCT {c_disp} ban công hạ cốt -30mm + Chỉ móc nước", "rc", sl_thk_s, 58.0),
            ],
            "WP_PLINTH": [
                ("Gạch Granite / Sàn hoàn thiện nền tầng 1 (±0.000)", "stone_tile", "12mm", 20.0),
                ("Lớp vữa xi măng M75 cán phẳng đầm kỹ", "concrete_mortar", "30mm", 24.0),
                ("Bê tông lót nền B10 (M150) lưới thép Ø6a200", "rc", gnd_thk_s, 46.0),
                ("Lớp cát vàng / đá dăm 4×6 tưới nước đầm chặt K>=0.95", "sand", "100mm", 38.0),
                ("Đất nền tự nhiên san phẳng đầm chặt theo thiết kế", "earth", "Đầm K95", 44.0),
            ],
        }
        layers = layers_map[kind]
        bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 520.0, _sk.WORK_H - 32.0
        b_clip = (bx, by, bx + bw, by + bh)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)

        # True contiguous multi-layer construction cross-section stack + vertical masonry wall upturn + dims
        sx0 = bx + 78.0
        sw_stack = 270.0
        cur_top = by + bh - 120.0
        stack_top = cur_top
        # Right perimeter brick wall rising above stack (for upturn waterproofing visual)
        _sk.draw_material_hatch_box(c, sx0 + sw_stack, cur_top - 96.0, 44.0, 170.0, "brick", border_w=0.8)

        for idx_l, (lname, mat_key, lthk, h_pt) in enumerate(layers):
            y_bot = cur_top - h_pt
            _sk.draw_material_hatch_box(c, sx0, y_bot, sw_stack, h_pt, mat_key, border_w=0.75)
            # Leader callout line to left/below or dim on left
            _sk.draw_linear_dim_tcvn(c, sx0, y_bot, sx0, cur_top, -18.0, lthk, f_reg, font_size=4.7, clip_rect=b_clip)
            # Numbered tag pill on right of wall
            ty_lbl = by + 188.0 - idx_l * 24.0
            _sk.draw_text(
                c, bx + 26.0, ty_lbl, f"Lớp {idx_l + 1} ({lthk}): {lname}",
                f_bld if idx_l == 0 else f_reg, 5.8,
                color_hex="#1E3A8A" if idx_l == 0 else _sk.Palette.INK,
                region="work", clip_rect=b_clip, max_w=bw - 52.0, auto_shrink=True,
            )
            cur_top = y_bot

        _sk.draw_linear_dim_tcvn(c, sx0 + sw_stack + 44.0, cur_top, sx0 + sw_stack + 44.0, stack_top, 18.0, "Tổng dày cấu tạo", f_bld, font_size=5.0, color_hex=_sk.Palette.ACCENT_RED, clip_rect=b_clip)
        _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, "MẶT CẮT CẤU TẠO CÁC LỚP VẬT LIỆU (HATCH TCVN)", "1 : 10", f_bld, f_reg=f_reg)

        rx_b = _sk.WORK_X0 + bw + 14.0
        rw_b = _sk.WORK_X1 - rx_b
        tbl = _sk.VectorTable(
            [_sk.TableColumn("TT", 30.0, "center"), _sk.TableColumn("Lớp vật liệu cấu tạo", rw_b - 105.0, "left"), _sk.TableColumn("Chiều dày", 75.0, "right")],
            font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.6, max_lines_per_cell=1,
        )
        tbl.draw_rows_fit(c, rx_b, _sk.WORK_Y1 - 24.0, _sk.WORK_Y0 + 28.0, [
            {"cells": [str(i + 1), ln, lt]} for i, (ln, _, lt, _) in enumerate(layers)
        ])

    elif kind == "CEIL_DETAIL":
        bx, by, bw, bh = _sk.WORK_X0, _sk.WORK_Y0 + 26.0, 560.0, _sk.WORK_H - 32.0
        b_clip = (bx, by, bx + bw, by + bh)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        cx0, cy0 = bx + 84.0, by + 290.0
        # Multi-layer hatched RC Slab + Perimeter Brick Wall + M6 Hanger Rods + Steel Channels + Gypsum Boards + LED Cove + Dims
        _sk.draw_material_hatch_box(c, cx0 - 28.0, cy0 - 30.0, 28.0, 240.0, "brick", border_w=0.75)
        _sk.draw_material_hatch_box(c, cx0 - 28.0, cy0 + 184.0, 412.0, 32.0, "rc", border_w=0.8)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.95)
        c.line(cx0 + 48.0, cy0 + 184.0, cx0 + 48.0, cy0 + 64.0)
        c.line(cx0 + 275.0, cy0 + 184.0, cx0 + 275.0, cy0 + 14.0)
        _sk.draw_material_hatch_box(c, cx0 + 40.0, cy0 + 64.0, 16.0, 10.0, "steel", border_w=0.6)
        _sk.draw_material_hatch_box(c, cx0 + 267.0, cy0 + 14.0, 16.0, 10.0, "steel", border_w=0.6)
        _sk.draw_material_hatch_box(c, cx0, cy0 + 50.0, 176.0, 14.0, "gypsum", border_w=0.75)
        _sk.draw_material_hatch_box(c, cx0 + 132.0, cy0, 252.0, 14.0, "gypsum", border_w=0.75)
        _sk.draw_material_hatch_box(c, cx0 + 132.0, cy0 + 14.0, 14.0, 36.0, "gypsum", border_w=0.75)
        c.setFillColor(colors.HexColor("#F59E0B"))
        c.rect(cx0 + 150.0, cy0 + 16.0, 16.0, 10.0, fill=1, stroke=1)
        _sk.draw_linear_dim_tcvn(c, cx0 + 384.0, cy0 + 14.0, cx0 + 384.0, cy0 + 184.0, 18.0, "250 (Hạ trần)", f_bld, font_size=5.0, color_hex=_sk.Palette.ACCENT_RED, clip_rect=b_clip)
        _sk.draw_linear_dim_tcvn(c, cx0 + 132.0, cy0, cx0 + 176.0, cy0, -18.0, "120 (Hắt LED)", f_reg, font_size=4.9, clip_rect=b_clip)
        _sk.draw_linear_dim_tcvn(c, cx0 + 132.0, cy0, cx0 + 132.0, cy0 + 50.0, -18.0, "150", f_reg, font_size=4.9, clip_rect=b_clip)
        _sk.draw_text(c, cx0 + 172.0, cy0 + 21.0, "DÂY ĐÈN LED HẮT 3000K + MÁNG NHÔM TẢN NHIỆT", f_bld, 5.8, color_hex="#B45309", region="work", clip_rect=b_clip)
        _sk.draw_text(c, cx0 + 58.0, cy0 + 132.0, "TY REN M6 @900mm · XƯƠNG CHÍNH C450 · XƯƠNG PHỤ U27 @406mm", f_reg, 5.6, region="work", clip_rect=b_clip)
        _sk.draw_view_header(c, bx + bw * 0.5, _sk.WORK_Y0 + 16.0, "MẶT CẮT KHE ĐÈN LED HẮT GIẬT CẤP & KHUNG XƯƠNG (1:5)", "1 : 5", f_bld, f_reg=f_reg)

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
            {"cells": ["Tấm thạch cao tiêu chuẩn dày 9mm", f"{ceil_area * 0.85:.1f} m²"]},
            {"cells": ["Tấm thạch cao chống ẩm (khu WC/Bếp)", f"{ceil_area * 0.20:.1f} m²"]},
            {"cells": ["Hệ khung xương thép mạ kẽm đồng bộ", f"{ceil_area * 1.05:.1f} m²"]},
            {"cells": ["Đèn LED dây hắt khe trần 3000K 12W/m", f"{max(24.0, ceil_area * 0.6):.0f} md"]},
        ])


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
    idx_map = {p["code"]: int(p.get("sheet_index") or (i + 1)) for i, p in enumerate(plan)}
    for item in plan:
        if item.get("group") != "G4":
            continue
        code = item["code"]
        s_idx = idx_map.get(code, 1)
        tb_fn(c, spec, code, item["title"], item.get("scale", "1 : 20"), f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir)
        render_group4_single_item(c, spec, item, f_reg, f_bld, rev_dir, cat_db)
        c.showPage()
        codes.append(code)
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
    """Delegate Group 5 Opening Schedule & Detail Sheets to parametric `opening_details.py`."""
    return _od.render_group5_openings_v2(c, spec, plan, cat_items, tb_fn, total_sheets, f_reg, f_bld, company_dir)


__all__ = [
    "_select_door_profile_key",
    "cluster_unique_stairs",
    "cluster_unique_wcs",
    "plan_group4_and_5_sheets",
    "render_group4_details",
    "render_group4_single_item",
    "render_group5_openings",
]
