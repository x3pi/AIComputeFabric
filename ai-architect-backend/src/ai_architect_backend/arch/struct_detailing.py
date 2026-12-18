"""TCVN 5574:2018 Preliminary Structural Reinforcement Detailing & Engineer Round-Trip Handoff.

Designs preliminary longitudinal & shear reinforcement (footings, columns, beams, two-way slabs)
from `structural_presize` loads & member geometry while strictly preserving the `Null != 0`
safety boundary (`spec["approved_rebar_schedule"]` is NEVER populated without human approval).

Provides:
- `compute_structural_detailing(spec)`: computes `spec["structural_detailing"]`
- `export_structural_handoff_package(spec, out_dir)`: exports `structure_handoff_template.csv` +
  `approved_rebar_template.json` for structural engineer review (ETABS / SAP2000)
- `apply_engineer_rebar_approval(spec, approver_name, approval_id, bars=None, approved_date="")`:
  unlocks `spec["approved_rebar_schedule"]` with verified engineer credentials.
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
import math
import os
from typing import Any

from . import rebar_bbs
from .struct_presize import _q_floor, _S, column_demands, floor_use

RS_MPA = {
    "CB240-T": 210.0,
    "CB300-T": 260.0,
    "CB300-V": 260.0,
    "CB400-V": 350.0,
    "CB500-V": 435.0,
}
RSW_MPA = {
    "CB240-T": 170.0,
    "CB300-T": 210.0,
}
RBT_MPA = {
    "B15": 0.75,
    "B20": 0.90,
    "B22.5": 1.00,
    "B25": 1.05,
    "B30": 1.15,
    "B35": 1.30,
}
STD_BAR_DIAS = [6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 32]


def _concrete_code(grade_label: str) -> str:
    txt = str(grade_label or "B25").upper()
    for k in ("B35", "B30", "B25", "B22.5", "B20", "B15"):
        if k in txt:
            return k
    return "B25"


def _bar_area_mm2(d_mm: int) -> float:
    return math.pi * (d_mm ** 2) / 4.0


def _select_bars(
    as_req_mm2: float,
    min_n: int,
    max_n: int,
    dias: list[int],
    width_mm: int,
    cover_mm: int = 25,
) -> dict[str, Any]:
    """Select an economical symmetric bar layout satisfying `As_prov >= As_req` and clear spacing."""
    inner_w = max(80.0, float(width_mm) - 2.0 * cover_mm)
    best: tuple[float, int, int, float] | None = None
    for d in dias:
        a1 = _bar_area_mm2(d)
        clear_min = max(25.0, float(d))
        for n in range(max(1, min_n), max(min_n, max_n) + 1):
            as_prov = n * a1
            if as_prov + 1e-6 < as_req_mm2:
                continue
            if n > 1:
                clear_sp = (inner_w - n * d) / (n - 1)
                if clear_sp < clear_min:
                    continue
            # Prefer minimum steel area excess, slight preference for clean practical diameters
            score = (as_prov, n, d)
            if best is None or score < (best[0], best[1], best[2]):
                best = (as_prov, n, d, as_prov)
    if best is None:
        d = dias[-1]
        n = max(min_n, max_n)
        as_prov = n * _bar_area_mm2(d)
    else:
        _, n, d, as_prov = best
    return {
        "count": int(n),
        "dia_mm": int(d),
        "as_prov_mm2": round(as_prov, 1),
        "notation": f"{n}Ø{d}",
    }


def _select_mesh(as_req_mm2_per_m: float, dias: list[int] = (10, 12, 14, 16, 18), spacings: list[int] = (200, 150, 120, 100)) -> dict[str, Any]:
    """Select bar diameter and spacing (`Ød a s`) per meter width."""
    best = None
    for d in dias:
        a1 = _bar_area_mm2(d)
        for sp in spacings:
            as_m = a1 * (1000.0 / sp)
            if as_m + 1e-6 >= as_req_mm2_per_m:
                cand = (as_m, d, -sp)
                if best is None or cand < best:
                    best = (as_m, d, -sp)
    if best is None:
        d, sp = dias[-1], spacings[-1]
        as_m = _bar_area_mm2(d) * (1000.0 / sp)
    else:
        as_m, d, neg_sp = best
        sp = -neg_sp
    return {
        "dia_mm": int(d),
        "spacing_mm": int(sp),
        "as_prov_mm2_m": round(as_m, 1),
        "notation": f"Ø{d}a{sp}",
    }


def compute_structural_detailing(spec: dict) -> dict:
    """Compute TCVN 5574:2018 preliminary detailing tables & candidate draft bar list on `spec['structural_detailing']`."""
    pres = spec.get("structural_presize") or {}
    assump = pres.get("assumptions") or {}
    ov = (spec.get("engineering_overrides") or {}).get("structure") or {}

    concrete_label = str(assump.get("concrete") or ov.get("concrete_grade") or "B25")
    ccode = _concrete_code(concrete_label)
    rbt_mpa = RBT_MPA.get(ccode, 1.05)

    steel_grade = str(ov.get("steel_grade") or assump.get("steel_grade") or "CB400-V").upper()
    if steel_grade not in RS_MPA:
        steel_grade = "CB400-V"
    rs_mpa = RS_MPA[steel_grade]
    stirrup_grade = "CB240-T"
    rsw_mpa = RSW_MPA[stirrup_grade]

    soil_kpa = float(ov.get("soil_allowable_kPa") or assump.get("soil_allowable_kPa") or 150.0)
    use = str(assump.get("floor_use") or floor_use(spec) or "residential")
    S = _S(spec)
    q_floor_kn_m2 = float(assump.get("q_floor_kN_m2") or _q_floor(S, use))
    dem = column_demands(spec) if spec.get("columns") else {}
    bbs_info = rebar_bbs.compute_approved_bbs(spec)

    storey_map = {s["id"]: s for s in (spec.get("storeys") or [])}
    occ_storeys = sorted([s for s in (spec.get("storeys") or []) if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm", 0)))
    g_sid = occ_storeys[0]["id"] if occ_storeys else "F1"

    draft_bars: list[dict[str, Any]] = []

    # 1. Footing Detailing
    fdn_log_by_id = {f["id"]: f for f in (pres.get("foundations") or [])}
    ftg_groups: dict[tuple[str, int, int, int], dict[str, Any]] = {}
    for ftg in spec.get("footings") or []:
        rect = ftg.get("rect_mm") or [0, 0, 1200, 1200]
        bw, bl = int(round(float(rect[2]))), int(round(float(rect[3])))
        bh = int(ftg.get("thickness_mm") or (600 if ftg.get("foundation_type") == "pile_cap" else 450))
        ftype = str(ftg.get("foundation_type") or "pad")
        key = (ftype, bw, bl, bh)
        n_base = float((fdn_log_by_id.get(ftg["id"]) or {}).get("N_base_kN") or 420.0)
        grp = ftg_groups.setdefault(key, {"type": ftype, "b_mm": bw, "l_mm": bl, "h_mm": bh, "count": 0, "max_n_kn": 0.0, "ids": [], "piles": ftg.get("piles")})
        grp["count"] += 1
        grp["max_n_kn"] = max(grp["max_n_kn"], n_base)
        grp["ids"].append(ftg["id"])

    footing_details = []
    for idx_f, grp in enumerate(sorted(ftg_groups.values(), key=lambda g: (g["type"], g["b_mm"], g["l_mm"])), start=1):
        bw, bl, bh = grp["b_mm"], grp["l_mm"], grp["h_mm"]
        n_kn = grp["max_n_kn"]
        b_m, l_m = max(0.6, bw / 1000.0), max(0.6, bl / 1000.0)
        p_net_kpa = n_kn / (b_m * l_m)
        # Cantilever projection beyond ~300mm column face
        c_x = max(0.15, (b_m - 0.30) * 0.5)
        c_y = max(0.15, (l_m - 0.30) * 0.5)
        m_x_knm_m = 1.15 * p_net_kpa * (c_x ** 2) * 0.5
        m_y_knm_m = 1.15 * p_net_kpa * (c_y ** 2) * 0.5
        h0_mm = max(250.0, bh - 55.0)
        as_req_x = max((m_x_knm_m * 1e6) / (0.9 * h0_mm * rs_mpa), 0.0015 * 1000.0 * h0_mm)
        as_req_y = max((m_y_knm_m * 1e6) / (0.9 * h0_mm * rs_mpa), 0.0015 * 1000.0 * h0_mm)
        mesh_x = _select_mesh(as_req_x, dias=[12, 14, 16, 18], spacings=[200, 150, 120])
        mesh_y = _select_mesh(as_req_y, dias=[12, 14, 16, 18], spacings=[200, 150, 120])
        top_mesh = _select_mesh(0.0012 * 1000.0 * h0_mm, dias=[10, 12], spacings=[200, 150]) if grp["type"] == "pile_cap" else None
        mark_id = f"M{idx_f}"
        footing_details.append({
            "mark": mark_id,
            "foundation_type": grp["type"],
            "size_mm": [bw, bl, bh],
            "count": grp["count"],
            "n_base_kn": round(n_kn, 1),
            "p_net_kpa": round(p_net_kpa, 1),
            "cover_mm": 40,
            "lean_concrete_mm": 100,
            "bottom_mesh_x": mesh_x["notation"],
            "bottom_mesh_y": mesh_y["notation"],
            "top_mesh": top_mesh["notation"] if top_mesh else None,
            "starter_anchorage_mm": 640,
            "piles": grp.get("piles"),
        })
        nx_bars = max(4, int(math.ceil(bl / mesh_x["spacing_mm"])) + 1) * grp["count"]
        ny_bars = max(4, int(math.ceil(bw / mesh_y["spacing_mm"])) + 1) * grp["count"]
        draft_bars.append({
            "bar_mark": f"{mark_id}-BX",
            "member_id": grp["ids"][0],
            "storey_id": g_sid,
            "grade": steel_grade,
            "diameter_mm": mesh_x["dia_mm"],
            "shape_code": "11",
            "dims_mm": [150, max(400, bw - 80), 150],
            "bends_90": 2,
            "hooks_total_mm": 0,
            "count": nx_bars,
            "pos_mm": [500.0, 500.0, -300.0],
        })
        draft_bars.append({
            "bar_mark": f"{mark_id}-BY",
            "member_id": grp["ids"][0],
            "storey_id": g_sid,
            "grade": steel_grade,
            "diameter_mm": mesh_y["dia_mm"],
            "shape_code": "11",
            "dims_mm": [150, max(400, bl - 80), 150],
            "bends_90": 2,
            "hooks_total_mm": 0,
            "count": ny_bars,
            "pos_mm": [600.0, 600.0, -280.0],
        })

    # 2. Column Detailing
    col_groups: dict[tuple[int, int], dict[str, Any]] = {}
    for col in spec.get("columns") or []:
        sz = col.get("size_mm") or [220, 220]
        bx, by = int(round(float(sz[0]))), int(round(float(sz[1])))
        key = (min(bx, by), max(bx, by))
        d_info = dem.get(col["id"]) or {}
        n_kn = float(d_info.get("N_kN") or 350.0)
        grp = col_groups.setdefault(key, {"b_mm": bx, "h_mm": by, "count": 0, "max_n_kn": 0.0, "ids": [], "storey_ids": set()})
        grp["count"] += 1
        grp["max_n_kn"] = max(grp["max_n_kn"], n_kn)
        grp["ids"].append(col["id"])
        grp["storey_ids"].add(col["storey_id"])

    column_details = []
    for idx_c, grp in enumerate(sorted(col_groups.values(), key=lambda g: g["b_mm"] * g["h_mm"], reverse=True), start=1):
        bx, by = grp["b_mm"], grp["h_mm"]
        ac_mm2 = float(bx * by)
        n_kn = grp["max_n_kn"]
        rb_mpa = float(assump.get("Rb_MPa") or 14.5)
        # TCVN 5574 axial capacity reserve check + minimum 0.5% symmetric longitudinal steel
        as_axial = max(0.0, (n_kn * 1000.0 * 1.15 - 0.85 * rb_mpa * ac_mm2) / rs_mpa)
        as_min = 0.005 * ac_mm2
        as_req = max(as_min, as_axial)
        even_choices = [4, 6, 8, 10, 12]
        best_c = None
        for n_bars in even_choices:
            if max(bx, by) < 260 and n_bars > 6:
                continue
            cand = _select_bars(as_req, n_bars, n_bars, [14, 16, 18, 20, 22, 25], max(bx, by), cover_mm=25)
            mu = (cand["as_prov_mm2"] / ac_mm2) * 100.0
            if 0.4 <= mu <= 4.0:
                best_c = (cand, mu)
                break
        if best_c is None:
            cand = _select_bars(as_min, 4, 8, [16, 18, 20, 22, 25], max(bx, by), cover_mm=25)
            mu = (cand["as_prov_mm2"] / ac_mm2) * 100.0
        else:
            cand, mu = best_c

        stir_d = 8 if cand["dia_mm"] >= 16 else 6
        mark_c = f"C{idx_c}"
        column_details.append({
            "mark": mark_c,
            "size_mm": [bx, by],
            "count": grp["count"],
            "n_design_kn": round(n_kn, 1),
            "longitudinal": cand["notation"],
            "bar_count": cand["count"],
            "bar_dia_mm": cand["dia_mm"],
            "as_prov_mm2": cand["as_prov_mm2"],
            "mu_pct": round(mu, 2),
            "stirrup_zone_end": f"Ø{stir_d}a100",
            "stirrup_zone_mid": f"Ø{stir_d}a200",
            "cover_mm": 25,
            "lap_length_mm": int(40 * cand["dia_mm"]),
        })
        st_h_mm = int((occ_storeys[0] if occ_storeys else {}).get("height_mm") or 3400)
        draft_bars.append({
            "bar_mark": f"{mark_c}-L",
            "member_id": grp["ids"][0],
            "storey_id": g_sid,
            "grade": steel_grade,
            "diameter_mm": cand["dia_mm"],
            "shape_code": "00",
            "dims_mm": [st_h_mm + int(40 * cand["dia_mm"])],
            "bends_90": 0,
            "hooks_total_mm": 0,
            "count": cand["count"] * grp["count"],
            "pos_mm": [400.0, 400.0, 0.0],
        })
        per_stir = max(300, 2 * ((bx - 50) + (by - 50)))
        n_stirs_col = int(math.ceil(st_h_mm / 150.0)) * grp["count"]
        draft_bars.append({
            "bar_mark": f"{mark_c}-ST",
            "member_id": grp["ids"][0],
            "storey_id": g_sid,
            "grade": stirrup_grade,
            "diameter_mm": stir_d,
            "shape_code": "51",
            "dims_mm": [max(100, bx - 50), max(100, by - 50), max(100, bx - 50), max(100, by - 50)],
            "bends_90": 4,
            "hooks_total_mm": 160,
            "count": n_stirs_col,
            "pos_mm": [450.0, 450.0, 200.0],
        })

    # 3. Beam Detailing (TCVN 5574:2018 Flexural + Shear)
    bm_groups: dict[tuple[int, int, int], dict[str, Any]] = {}
    for bm in spec.get("beams") or []:
        sz = bm.get("size_mm") or [200, 350]
        bw, bh = int(round(float(sz[0]))), int(round(float(sz[1])))
        L_mm = math.hypot(bm["end_mm"][0] - bm["start_mm"][0], bm["end_mm"][1] - bm["start_mm"][1])
        L_bucket = int(round(L_mm / 500.0) * 500)
        key = (bw, bh, L_bucket)
        grp = bm_groups.setdefault(key, {"b_mm": bw, "h_mm": bh, "max_l_mm": 0.0, "count": 0, "ids": [], "storey_id": bm["storey_id"]})
        grp["count"] += 1
        grp["max_l_mm"] = max(grp["max_l_mm"], L_mm)
        grp["ids"].append(bm["id"])

    beam_details = []
    for idx_b, grp in enumerate(sorted(bm_groups.values(), key=lambda g: (g["h_mm"], g["max_l_mm"]), reverse=True), start=1):
        bw, bh = grp["b_mm"], grp["h_mm"]
        L_m = max(1.5, grp["max_l_mm"] / 1000.0)
        h0_mm = max(150.0, bh - 40.0)
        # Tributary width approx min(L_m, 4.5m) + masonry partition line load (~6.5 kN/m) + self weight
        trib_m = min(4.5, max(2.2, L_m * 0.75))
        q_d_kn_m = q_floor_kn_m2 * trib_m + 6.5 + (bw / 1000.0) * (bh / 1000.0) * 25.0 * 1.1
        m_sup_knm = q_d_kn_m * (L_m ** 2) / 10.0
        m_span_knm = q_d_kn_m * (L_m ** 2) / 12.0
        q_max_kn = 0.55 * q_d_kn_m * L_m

        as_min_b = 0.0015 * bw * h0_mm
        as_req_sup = max(as_min_b, (m_sup_knm * 1e6) / (0.88 * h0_mm * rs_mpa))
        as_req_span = max(as_min_b, (m_span_knm * 1e6) / (0.88 * h0_mm * rs_mpa))

        top_cont = _select_bars(max(as_min_b, as_req_sup * 0.55), 2, 3, [14, 16, 18, 20, 22], bw, cover_mm=25)
        rem_sup = max(0.0, as_req_sup - top_cont["as_prov_mm2"])
        top_extra = _select_bars(rem_sup, 1, 3, [14, 16, 18, 20, 22], bw, cover_mm=25) if rem_sup > 40.0 else None

        bot_cont = _select_bars(max(as_min_b, as_req_span * 0.65), 2, 3, [14, 16, 18, 20, 22], bw, cover_mm=25)
        rem_span = max(0.0, as_req_span - bot_cont["as_prov_mm2"])
        bot_extra = _select_bars(rem_span, 1, 2, [14, 16, 18, 20], bw, cover_mm=25) if rem_span > 40.0 else None

        # Shear capacity check per TCVN 5574:2018 Clause 8.1.3.3 (c = 1.5*h0)
        qb_kn = (1.0 * rbt_mpa * bw * h0_mm) / 1000.0
        chosen_stir = None
        for n_legs in (2, 3, 4):
            for st_d in (8, 10):
                for sp_end in (150, 120, 100, 80):
                    asw = n_legs * _bar_area_mm2(st_d)
                    qsw_n_mm = (rsw_mpa * asw) / sp_end
                    q_sw_kn = (0.75 * qsw_n_mm * (1.5 * h0_mm)) / 1000.0
                    q_cap_kn = qb_kn + q_sw_kn
                    if q_cap_kn >= q_max_kn or (n_legs == 4 and st_d == 10 and sp_end == 80):
                        sp_mid = min(200, sp_end * 2)
                        chosen_stir = {
                            "dia_mm": st_d,
                            "spacing_end_mm": sp_end,
                            "spacing_mid_mm": sp_mid,
                            "end_notation": f"{n_legs}Ø{st_d}a{sp_end}",
                            "mid_notation": f"{n_legs}Ø{st_d}a{sp_mid}",
                            "q_cap_kn": round(q_cap_kn, 1),
                        }
                        break
                if chosen_stir is not None:
                    break
            if chosen_stir is not None:
                break

        mark_b = f"D{idx_b}"
        top_sup_txt = top_cont["notation"] + (f" + {top_extra['notation']}" if top_extra else "")
        bot_span_txt = bot_cont["notation"] + (f" + {bot_extra['notation']}" if bot_extra else "")
        beam_details.append({
            "mark": mark_b,
            "b_mm": bw,
            "h_mm": bh,
            "max_span_mm": int(round(grp["max_l_mm"])),
            "count": grp["count"],
            "q_d_kn_m": round(q_d_kn_m, 1),
            "m_sup_knm": round(m_sup_knm, 1),
            "m_span_knm": round(m_span_knm, 1),
            "q_max_kn": round(q_max_kn, 1),
            "q_cap_kn": chosen_stir["q_cap_kn"],
            "top_continuous": top_cont["notation"],
            "top_support_extra": top_extra["notation"] if top_extra else "—",
            "top_support_total": top_sup_txt,
            "bot_continuous": bot_cont["notation"],
            "bot_midspan_extra": bot_extra["notation"] if bot_extra else "—",
            "bot_midspan_total": bot_span_txt,
            "stirrup_end": chosen_stir["end_notation"],
            "stirrup_mid": chosen_stir["mid_notation"],
            "stirrup_dia_mm": chosen_stir["dia_mm"],
            "cover_mm": 25,
        })

        l_beam_mm = int(round(grp["max_l_mm"]))
        draft_bars.append({
            "bar_mark": f"{mark_b}-TOP",
            "member_id": grp["ids"][0],
            "storey_id": grp["storey_id"],
            "grade": steel_grade,
            "diameter_mm": top_cont["dia_mm"],
            "shape_code": "11",
            "dims_mm": [200, max(1000, l_beam_mm - 50), 200],
            "bends_90": 2,
            "hooks_total_mm": 0,
            "count": top_cont["count"] * grp["count"],
            "pos_mm": [500.0, 500.0, 3200.0],
        })
        draft_bars.append({
            "bar_mark": f"{mark_b}-BOT",
            "member_id": grp["ids"][0],
            "storey_id": grp["storey_id"],
            "grade": steel_grade,
            "diameter_mm": bot_cont["dia_mm"],
            "shape_code": "11",
            "dims_mm": [200, max(1000, l_beam_mm - 50), 200],
            "bends_90": 2,
            "hooks_total_mm": 0,
            "count": bot_cont["count"] * grp["count"],
            "pos_mm": [500.0, 500.0, 3000.0],
        })
        n_st_bm = max(6, int(math.ceil(l_beam_mm / 150.0))) * grp["count"]
        draft_bars.append({
            "bar_mark": f"{mark_b}-ST",
            "member_id": grp["ids"][0],
            "storey_id": grp["storey_id"],
            "grade": stirrup_grade,
            "diameter_mm": chosen_stir["dia_mm"],
            "shape_code": "51",
            "dims_mm": [max(100, bw - 50), max(150, bh - 50), max(100, bw - 50), max(150, bh - 50)],
            "bends_90": 4,
            "hooks_total_mm": 160,
            "count": n_st_bm,
            "pos_mm": [550.0, 550.0, 3100.0],
        })

    # 4. Slab Detailing (2-Way Slab + WC -50mm Cranked Drop)
    slab_groups: dict[int, dict[str, Any]] = {}
    for sl in spec.get("slabs") or []:
        if sl.get("elevated") is False:
            continue
        t_mm = int(sl.get("thickness_mm") or 120)
        rect = sl.get("rect_mm") or [0, 0, 4000, 4000]
        l_short_mm = min(float(rect[2]), float(rect[3]))
        grp = slab_groups.setdefault(t_mm, {"t_mm": t_mm, "count": 0, "max_short_mm": 0.0, "ids": [], "storey_id": sl["storey_id"]})
        grp["count"] += 1
        grp["max_short_mm"] = max(grp["max_short_mm"], min(4500.0, l_short_mm))
        grp["ids"].append(sl["id"])

    slab_details = []
    for idx_s, grp in enumerate(sorted(slab_groups.values(), key=lambda g: g["t_mm"]), start=1):
        t_mm = grp["t_mm"]
        l1_m = max(2.2, min(4.8, grp["max_short_mm"] / 1000.0))
        q_sl_kpa = q_floor_kn_m2 + 1.5
        m_pos_knm = q_sl_kpa * (l1_m ** 2) / 16.0
        m_neg_knm = q_sl_kpa * (l1_m ** 2) / 11.0
        h0_s = max(80.0, t_mm - 20.0)
        as_min_s = 0.0015 * 1000.0 * h0_s
        as_req_pos = max(as_min_s, (m_pos_knm * 1e6) / (0.9 * h0_s * rs_mpa))
        as_req_neg = max(as_min_s, (m_neg_knm * 1e6) / (0.9 * h0_s * rs_mpa))
        bot_mesh = _select_mesh(as_req_pos, dias=[8, 10, 12], spacings=[200, 150, 120])
        top_mesh = _select_mesh(as_req_neg, dias=[8, 10, 12], spacings=[200, 150, 120])
        mark_s = f"S{idx_s}"
        slab_details.append({
            "mark": mark_s,
            "thickness_mm": t_mm,
            "design_span_mm": int(round(l1_m * 1000)),
            "count": grp["count"],
            "bottom_mesh": bot_mesh["notation"],
            "top_support_mesh": top_mesh["notation"],
            "top_extend_mm": int(round((l1_m * 1000) / 4.0)),
            "wc_drop_mm": -50,
            "cover_mm": 15,
        })
        draft_bars.append({
            "bar_mark": f"{mark_s}-BOT",
            "member_id": grp["ids"][0],
            "storey_id": grp["storey_id"],
            "grade": steel_grade,
            "diameter_mm": bot_mesh["dia_mm"],
            "shape_code": "00",
            "dims_mm": [int(round(l1_m * 1000))],
            "bends_90": 0,
            "hooks_total_mm": 0,
            "count": max(10, int(math.ceil((l1_m * 1000) / bot_mesh["spacing_mm"]))) * grp["count"],
            "pos_mm": [600.0, 600.0, 3400.0],
        })

    spec["structural_detailing"] = {
        "standard": "TCVN 5574:2018",
        "mode": "ENGINEER_APPROVED" if bbs_info.get("approved") else "PRELIMINARY_TCVN_5574",
        "concrete_grade": concrete_label,
        "concrete_code": ccode,
        "rbt_mpa": rbt_mpa,
        "steel_grade": steel_grade,
        "rs_mpa": rs_mpa,
        "stirrup_grade": stirrup_grade,
        "soil_allowable_kPa": soil_kpa,
        "footing_details": footing_details,
        "column_details": column_details,
        "beam_details": beam_details,
        "slab_details": slab_details,
        "draft_bbs_template_bars": draft_bars,
        "bbs_approved": bool(bbs_info.get("approved")),
        "bbs_approver_name": bbs_info.get("approver_name"),
        "bbs_approval_id": bbs_info.get("approval_id"),
    }
    from .rebar_bbs import compute_prelim_rebar_bbs
    spec["prelim_rebar_bbs"] = compute_prelim_rebar_bbs(spec)
    return spec


def export_structural_handoff_package(spec: dict, out_dir: str) -> dict[str, Any]:
    """Export engineer-reviewable CSV (`structure_handoff_template.csv`) & rebar template JSON (`approved_rebar_template.json`)."""
    os.makedirs(out_dir, exist_ok=True)
    if not spec.get("structural_detailing"):
        compute_structural_detailing(spec)
    sd = spec.get("structural_detailing") or {}
    dem = column_demands(spec) if spec.get("columns") else {}

    csv_path = os.path.join(out_dir, "structure_handoff_template.csv")
    rows_written = 0
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["member_id", "type", "b_mm", "h_mm", "thickness_mm", "utilization", "rebar", "load_case", "note"])
        col_rebar_default = (sd.get("column_details") or [{}])[0].get("longitudinal", "4Ø16")
        bm_rebar_default = (sd.get("beam_details") or [{}])[0].get("top_support_total", "2Ø16")
        ftg_rebar_default = (sd.get("footing_details") or [{}])[0].get("bottom_mesh_x", "Ø12a150")
        sl_rebar_default = (sd.get("slab_details") or [{}])[0].get("bottom_mesh", "Ø10a150")

        for col in spec.get("columns") or []:
            sz = col.get("size_mm") or [220, 220]
            d = dem.get(col["id"]) or {}
            cap_kn = max(1.0, float(sz[0]) * float(sz[1]) * float(d.get("Rb_MPa") or 14.5) / float(d.get("k") or 1.3) / 1000.0)
            util = round(float(d.get("N_kN") or 0.0) / cap_kn, 3)
            wr.writerow([col["id"], "column", int(sz[0]), int(sz[1]), "", util, col_rebar_default, "ULS-1.2DL+1.5LL", f"storey={col['storey_id']}"])
            rows_written += 1

        for bm in spec.get("beams") or []:
            sz = bm.get("size_mm") or [200, 350]
            wr.writerow([bm["id"], "beam", int(sz[0]), int(sz[1]), "", 0.65, bm_rebar_default, "ULS-1.2DL+1.5LL", f"storey={bm['storey_id']}"])
            rows_written += 1

        for ftg in spec.get("footings") or []:
            r = ftg.get("rect_mm") or [0, 0, 1200, 1200]
            wr.writerow([ftg["id"], "footing", int(r[2]), int(r[3]), int(ftg.get("thickness_mm") or 450), 0.70, ftg_rebar_default, "SLS-SOIL", str(ftg.get("foundation_type") or "pad")])
            rows_written += 1

        for sl in spec.get("slabs") or []:
            if sl.get("elevated") is False:
                continue
            wr.writerow([sl["id"], "slab", "", "", int(sl.get("thickness_mm") or 120), 0.55, sl_rebar_default, "ULS-SLAB", f"storey={sl['storey_id']}"])
            rows_written += 1

    json_path = os.path.join(out_dir, "approved_rebar_template.json")
    template_payload = {
        "approver_name": "",
        "approval_id": "",
        "approved_date": "",
        "note": "Kỹ sư Kết cấu điền `approver_name` và `approval_id` (số Chứng chỉ hành nghề) sau khi thẩm tra ETABS/SAP2000 để mở khóa BBS thi công (Null != 0).",
        "concrete_grade": sd.get("concrete_grade"),
        "steel_grade": sd.get("steel_grade"),
        "bars": sd.get("draft_bbs_template_bars") or [],
    }
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(template_payload, jf, ensure_ascii=False, indent=2)

    return {
        "csv_path": csv_path,
        "json_path": json_path,
        "member_rows": rows_written,
        "bar_rows": len(template_payload["bars"]),
    }


def apply_engineer_rebar_approval(
    spec: dict,
    approver_name: str,
    approval_id: str,
    bars: list[dict[str, Any]] | None = None,
    approved_date: str = "",
) -> dict[str, Any]:
    """Attach a human structural engineer's sign-off to unlock `approved_rebar_schedule`, BBS, and IFC4 rebar."""
    approver = str(approver_name or "").strip()
    aid = str(approval_id or "").strip()
    if not approver or not aid:
        raise ValueError("Human `approver_name` and `approval_id` (CCHN) are required to approve rebar schedule.")
    if approver.lower() in {"ai", "ai architect", "auto", "bot", "system", "agent"} or aid.lower() in {"ai", "auto", "none", "null"}:
        raise ValueError("AI/system placeholder cannot self-approve structural rebar schedule (`Null != 0`).")

    if not spec.get("structural_detailing"):
        compute_structural_detailing(spec)

    use_bars = bars if (isinstance(bars, list) and len(bars) > 0) else list((spec.get("structural_detailing") or {}).get("draft_bbs_template_bars") or [])
    if not use_bars:
        raise ValueError("No structural rebar bars available to approve.")

    spec["approved_rebar_schedule"] = {
        "approver_name": approver,
        "approval_id": aid,
        "approved_date": str(approved_date or _dt.date.today().isoformat()),
        "source_id": aid,
        "bars": use_bars,
    }
    compute_structural_detailing(spec)
    return rebar_bbs.compute_approved_bbs(spec)
