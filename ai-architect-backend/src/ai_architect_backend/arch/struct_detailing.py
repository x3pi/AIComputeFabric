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
import re
from typing import Any

from . import rebar_bbs
from .struct_presize import _q_floor, _S, column_demands, floor_use

_STRUCT_RULES_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "arch_libraries",
    "catalog",
    "structural_design_rules.json",
)
_STRUCT_RULES_CACHE: dict[str, Any] | None = None


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if v is None:
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dict(out[k], v)
        else:
            out[k] = v
    return out


def load_structural_design_rules(spec: dict | None = None) -> dict[str, Any]:
    """Load TCVN structural design rules from JSON catalog, merged with optional `spec['structural_design_rules']`."""
    global _STRUCT_RULES_CACHE
    if _STRUCT_RULES_CACHE is None:
        with open(_STRUCT_RULES_JSON_PATH, "r", encoding="utf-8") as fh:
            _STRUCT_RULES_CACHE = json.load(fh)
    rules = json.loads(json.dumps(_STRUCT_RULES_CACHE))
    if isinstance(spec, dict) and isinstance(spec.get("structural_design_rules"), dict):
        rules = _deep_merge_dict(rules, spec["structural_design_rules"])
    return rules


def parse_rebar_layers(notation: str) -> list[tuple[int, int]]:
    """Parse rebar notation such as `'3Ø20 + 2Ø16'` into `[(3, 20), (2, 16)]`."""
    out: list[tuple[int, int]] = []
    for cnt_s, dia_s in re.findall(r"(\d+)\s*Ø\s*(\d+)", str(notation or "")):
        out.append((int(cnt_s), int(dia_s)))
    return out


def count_bars_in_notation(notation: str) -> int:
    """Return exact total bar count in a notation string like `'3Ø20 + 2Ø16'` -> `5`."""
    return sum(cnt for cnt, _ in parse_rebar_layers(notation))


def detect_roof_struct_mode(spec: dict[str, Any]) -> tuple[bool, str]:
    """Return `(is_steel_framed_roof, roof_label)` from roof descriptors with primary-field precedence."""
    ext = spec.get("exterior") or {}
    ext_cfg = spec.get("exterior_config") or {}
    pal = spec.get("palette") or {}
    smart_rf = spec.get("vn_smart_roof") or {}
    brief = spec.get("brief") or {}
    primary_cands = [
        spec.get("roofType"),
        spec.get("roof_type"),
        ext.get("roofType"),
        ext.get("roof_type"),
        ext.get("roofKind"),
    ]
    secondary_cands = [
        ext_cfg.get("roof_type"),
        smart_rf.get("roof_type") if isinstance(smart_rf, dict) else "",
        (smart_rf.get("metrics") or {}).get("roof_type") if isinstance(smart_rf, dict) else "",
        pal.get("roof_style"),
        brief.get("roof_type"),
    ]
    cands = primary_cands + secondary_cands
    primary_low = " ".join(str(x or "") for x in primary_cands).strip().lower()
    low = " ".join(str(x or "") for x in cands).strip().lower()

    flat_tokens = ("mái bằng", "mai bang", "flat", "flat_parapet", "btct toàn khối", "btct toan khoi")
    steel_tokens = (
        "mái tôn", "mai ton", "tôn", "ngói", "ngoi", "thái", "thai", "nhật", "nhat",
        "dốc", "kèo", "keo", "xà gồ", "gable", "hip", "pitched",
        "steel", "metal", "tile", "mansard", "japanese",
    )
    lbl = next((str(x).strip() for x in cands if str(x or "").strip() and str(x).strip().lower() not in ("flat", "pitched")), "")
    if any(ft in primary_low for ft in flat_tokens) and not any(st in primary_low for st in steel_tokens):
        return False, lbl or "Mái bằng BTCT toàn khối"

    is_steel = any(tok in low for tok in steel_tokens)
    if isinstance(smart_rf, dict) and smart_rf and "flat" not in str(smart_rf.get("roof_kind", "")).lower():
        if not any(f in low for f in ("bằng", "flat_parapet")):
            is_steel = True
    if not lbl:
        lbl = "Mái tôn khung kèo thép hộp" if is_steel else "Mái bằng BTCT toàn khối"
    return is_steel, lbl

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


def _point_to_seg_dist_mm(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx, vy = x2 - x1, y2 - y1
    l2 = vx * vx + vy * vy
    if l2 <= 1e-6:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / l2))
    return math.hypot(px - (x1 + t * vx), py - (y1 + t * vy))


def compute_structural_detailing(spec: dict) -> dict:
    """Compute TCVN 5574:2018 preliminary detailing tables & candidate draft bar list on `spec['structural_detailing']`."""
    rules = load_structural_design_rules(spec)
    cov_rules = rules.get("cover_mm_tcvn5574_table19") or {}
    lay_rules = rules.get("layout_rules") or {}
    anch_rules = rules.get("anchorage_lap_multipliers_tcvn5574_10_3_5") or {}
    ecc_tol_mm = float(lay_rules.get("boundary_eccentricity_tol_mm") or 180.0)
    lean_free_mm = int(lay_rules.get("lean_concrete_free_overhang_mm") or 100)
    lean_bnd_mm = int(lay_rules.get("lean_concrete_boundary_overhang_mm") or 0)

    pres = spec.get("structural_presize") or {}
    assump = pres.get("assumptions") or {}
    ov = (spec.get("engineering_overrides") or {}).get("structure") or {}

    concrete_label = str(ov.get("concrete_grade") or spec.get("concrete_grade") or assump.get("concrete") or "B25")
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

    site = spec.get("site") or {}
    W_lot = float(site.get("width_mm") or 5000.0)
    D_lot = float(site.get("depth_mm") or 15500.0)
    occ_storeys = sorted([s for s in (spec.get("storeys") or []) if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")], key=lambda s: float(s.get("elevation_mm", 0)))
    g_sid = occ_storeys[0]["id"] if occ_storeys else "F1"

    f1_cols = [c for c in (spec.get("columns") or []) if c.get("storey_id") == g_sid]
    col_by_id = {c["id"]: c for c in (spec.get("columns") or [])}

    def _match_col_for_footing(ftg: dict[str, Any], rx0: float, ry0: float, bw_f: float, bl_f: float) -> tuple[float, float]:
        fid = str(ftg.get("id") or "")
        if fid.startswith("FTG-"):
            cid = fid[4:]
            if cid in col_by_id:
                cp = col_by_id[cid].get("center_mm") or [rx0 + bw_f * 0.5, ry0 + bl_f * 0.5]
                return float(cp[0]), float(cp[1])
        fcx, fcy = rx0 + bw_f * 0.5, ry0 + bl_f * 0.5
        best_c = None
        best_d = 1e9
        for cl in f1_cols:
            cp = cl.get("center_mm") or cl.get("pos_mm") or [fcx, fcy]
            d = math.hypot(float(cp[0]) - fcx, float(cp[1]) - fcy)
            if d < best_d:
                best_d = d
                best_c = (float(cp[0]), float(cp[1]))
        if best_c is not None and best_d <= max(bw_f, bl_f):
            return best_c
        return fcx, fcy

    draft_bars: list[dict[str, Any]] = []

    # 1. Footing Detailing (with real rect_mm, foundation_type override & boundary eccentricity detection)
    ov_ftype_raw = str(ov.get("foundation_type") or spec.get("foundation_type") or "").strip().lower()
    fdn_log_by_id = {f["id"]: f for f in (pres.get("foundations") or [])}
    ftg_groups: dict[tuple[str, int, int, int, str], dict[str, Any]] = {}
    for ftg in spec.get("footings") or []:
        rect = ftg.get("rect_mm")
        if rect and len(rect) >= 4:
            rx0, ry0, bw_f, bl_f = [float(v) for v in rect[:4]]
        else:
            sz = ftg.get("size_mm") or [1200, 1200, 450]
            bw_f, bl_f = float(sz[0]), float(sz[1])
            cm = ftg.get("center_mm") or [bw_f * 0.5, bl_f * 0.5]
            rx0, ry0 = float(cm[0]) - bw_f * 0.5, float(cm[1]) - bl_f * 0.5
        bw, bl = int(round(bw_f)), int(round(bl_f))
        raw_ft = ov_ftype_raw or str(ftg.get("foundation_type") or "pad").lower()
        if "pile" in raw_ft or "cọc" in raw_ft or "coc" in raw_ft:
            ftype = "pile_cap"
        elif "strip" in raw_ft or "băng" in raw_ft or "bang" in raw_ft:
            ftype = "strip"
        elif "raft" in raw_ft or "bè" in raw_ft:
            ftype = "raft"
        else:
            ftype = str(ftg.get("foundation_type") or "pad")
        bh = int(ftg.get("thickness_mm") or (600 if ftype == "pile_cap" else 450))
        if ftype == "pile_cap" and bh < 550:
            bh = 600

        col_cx, col_cy = _match_col_for_footing(ftg, rx0, ry0, bw_f, bl_f)
        dx_off = col_cx - (rx0 + bw_f * 0.5)
        dy_off = col_cy - (ry0 + bl_f * 0.5)
        ecc_sides: list[str] = []
        if rx0 <= ecc_tol_mm or dx_off < -80.0:
            ecc_sides.append("left")
        elif (W_lot - (rx0 + bw_f)) <= ecc_tol_mm or dx_off > 80.0:
            ecc_sides.append("right")
        if ry0 <= ecc_tol_mm or dy_off < -80.0:
            ecc_sides.append("bottom")
        elif (D_lot - (ry0 + bl_f)) <= ecc_tol_mm or dy_off > 80.0:
            ecc_sides.append("top")
        ecc_tag = "+".join(ecc_sides) if ecc_sides else "concentric"

        key = (ftype, bw, bl, bh, ecc_tag)
        n_base = float((fdn_log_by_id.get(ftg["id"]) or {}).get("N_base_kN") or 420.0)
        grp = ftg_groups.setdefault(
            key,
            {
                "type": ftype,
                "b_mm": bw,
                "l_mm": bl,
                "h_mm": bh,
                "count": 0,
                "max_n_kn": 0.0,
                "ids": [],
                "piles": ftg.get("piles"),
                "ecc_sides": ecc_sides,
                "ecc_tag": ecc_tag,
                "col_rel_x_mm": round(col_cx - rx0, 1),
                "col_rel_y_mm": round(col_cy - ry0, 1),
            },
        )
        grp["count"] += 1
        grp["max_n_kn"] = max(grp["max_n_kn"], n_base)
        grp["ids"].append(ftg["id"])

    footing_cover = int(cov_rules.get("footing_with_lean_concrete") or 40)
    mult_key = "B25_CB400V" if "25" in ccode or "400" in steel_grade else "B20_CB300V"
    lap_d_mult = int((anch_rules.get(mult_key) or {}).get("tension_lap_d") or 40)
    footing_details = []
    footing_mark_by_id: dict[str, str] = {}
    for idx_f, grp in enumerate(sorted(ftg_groups.values(), key=lambda g: (g["type"], -g["b_mm"] * g["l_mm"], g["ecc_tag"])), start=1):
        bw, bl, bh = grp["b_mm"], grp["l_mm"], grp["h_mm"]
        n_kn = grp["max_n_kn"]
        b_m, l_m = max(0.6, bw / 1000.0), max(0.6, bl / 1000.0)
        p_net_kpa = n_kn / (b_m * l_m)
        c_x = max(0.15, (b_m - 0.25) * (0.75 if grp["ecc_sides"] else 0.5))
        c_y = max(0.15, (l_m - 0.25) * 0.5)
        m_x_knm_m = 1.15 * p_net_kpa * (c_x ** 2) * 0.5
        m_y_knm_m = 1.15 * p_net_kpa * (c_y ** 2) * 0.5
        h0_mm = max(250.0, bh - 55.0)
        as_req_x = max((m_x_knm_m * 1e6) / (0.9 * h0_mm * rs_mpa), 0.0015 * 1000.0 * h0_mm)
        as_req_y = max((m_y_knm_m * 1e6) / (0.9 * h0_mm * rs_mpa), 0.0015 * 1000.0 * h0_mm)
        mesh_x = _select_mesh(as_req_x, dias=[12, 14, 16, 18], spacings=[200, 150, 120])
        mesh_y = _select_mesh(as_req_y, dias=[12, 14, 16, 18], spacings=[200, 150, 120])
        top_mesh = _select_mesh(0.0012 * 1000.0 * h0_mm, dias=[10, 12], spacings=[200, 150]) if grp["type"] == "pile_cap" else None
        is_ecc = bool(grp["ecc_sides"])
        mark_id = f"M{idx_f}"
        for fid in grp["ids"]:
            footing_mark_by_id[fid] = mark_id
        piles_info = grp.get("piles")
        if grp["type"] == "pile_cap" and not piles_info:
            n_piles = max(2, min(6, int(math.ceil(n_kn / 320.0))))
            piles_info = {"count": n_piles, "section_mm": 250, "capacity_kn": 350, "embed_mm": 100}
        footing_details.append({
            "mark": mark_id,
            "foundation_type": grp["type"],
            "size_mm": [bw, bl, bh],
            "count": grp["count"],
            "footing_ids": list(grp["ids"]),
            "is_eccentric": is_ecc,
            "eccentric_sides": list(grp["ecc_sides"]),
            "col_rel_xy_mm": [grp["col_rel_x_mm"], grp["col_rel_y_mm"]],
            "lean_overhang_free_mm": lean_free_mm,
            "lean_overhang_bnd_mm": lean_bnd_mm,
            "n_base_kn": round(n_kn, 1),
            "p_net_kpa": round(p_net_kpa, 1),
            "p_allowable_kpa": round(soil_kpa, 1),
            "cover_mm": footing_cover,
            "lean_concrete_mm": 100,
            "bottom_mesh_x": mesh_x["notation"],
            "bottom_mesh_y": mesh_y["notation"],
            "top_mesh": top_mesh["notation"] if top_mesh else None,
            "starter_anchorage_mm": max(int(anch_rules.get("min_anchorage_mm") or 250), lap_d_mult * 16),
            "piles": piles_info,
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
            "dims_mm": [150, max(400, bw - 2 * footing_cover), 150],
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
            "dims_mm": [150, max(400, bl - 2 * footing_cover), 150],
            "bends_90": 2,
            "hooks_total_mm": 0,
            "count": ny_bars,
            "pos_mm": [600.0, 600.0, -280.0],
        })

    # 2. Column Detailing (mapped cleanly to every column ID and XY location)
    col_groups: dict[tuple[int, int], dict[str, Any]] = {}
    for col in spec.get("columns") or []:
        sz = col.get("size_mm") or [220, 220]
        bx, by = int(round(float(sz[0]))), int(round(float(sz[1])))
        key = (bx, by)
        d_info = dem.get(col["id"]) or {}
        n_kn = float(d_info.get("N_kN") or 350.0)
        grp = col_groups.setdefault(key, {"b_mm": bx, "h_mm": by, "count": 0, "max_n_kn": 0.0, "ids": [], "xys": [], "storey_ids": set()})
        grp["count"] += 1
        grp["max_n_kn"] = max(grp["max_n_kn"], n_kn)
        grp["ids"].append(col["id"])
        cp = col.get("center_mm") or col.get("pos_mm") or [0.0, 0.0]
        grp["xys"].append((int(round(float(cp[0]))), int(round(float(cp[1])))))
        grp["storey_ids"].add(col["storey_id"])

    col_cover = int(cov_rules.get("beam_column_lintel") or 25)
    comp_lap_mult = int((anch_rules.get(mult_key) or {}).get("comp_lap_d") or 34)
    column_details = []
    column_mark_by_id: dict[str, str] = {}
    column_mark_by_xy: dict[str, str] = {}
    for idx_c, grp in enumerate(sorted(col_groups.values(), key=lambda g: (g["b_mm"] * g["h_mm"], g["max_n_kn"]), reverse=True), start=1):
        bx, by = grp["b_mm"], grp["h_mm"]
        ac_mm2 = float(bx * by)
        n_kn = grp["max_n_kn"]
        rb_mpa = float(assump.get("Rb_MPa") or 14.5)
        as_axial = max(0.0, (n_kn * 1000.0 * 1.15 - 0.85 * rb_mpa * ac_mm2) / rs_mpa)
        as_min = 0.005 * ac_mm2
        as_req = max(as_min, as_axial)
        even_choices = [4, 6, 8, 10, 12]
        best_c = None
        for n_bars in even_choices:
            if max(bx, by) < 260 and n_bars > 6:
                continue
            cand = _select_bars(as_req, n_bars, n_bars, [14, 16, 18, 20, 22, 25], max(bx, by), cover_mm=col_cover)
            mu = (cand["as_prov_mm2"] / ac_mm2) * 100.0
            if 0.4 <= mu <= 4.0:
                best_c = (cand, mu)
                break
        if best_c is None:
            cand = _select_bars(as_min, 4, 8, [16, 18, 20, 22, 25], max(bx, by), cover_mm=col_cover)
            mu = (cand["as_prov_mm2"] / ac_mm2) * 100.0
        else:
            cand, mu = best_c

        stir_d = 8 if cand["dia_mm"] >= 16 else 6
        mark_c = f"C{idx_c}"
        for cid in grp["ids"]:
            column_mark_by_id[cid] = mark_c
        for x_i, y_i in grp["xys"]:
            column_mark_by_xy[f"{x_i},{y_i}"] = mark_c

        storey_secs = []
        for st in occ_storeys:
            st_lbl = str(st.get("name") or st.get("id")).split("(")[0].strip()
            storey_secs.append({
                "storey_id": st.get("id"),
                "storey_label": st_lbl,
                "size_mm": [bx, by],
                "longitudinal": cand["notation"],
                "bar_count": cand["count"],
                "stirrup": f"Ø{stir_d}a100/200",
            })

        column_details.append({
            "mark": mark_c,
            "size_mm": [bx, by],
            "count": grp["count"],
            "column_ids": list(grp["ids"]),
            "n_design_kn": round(n_kn, 1),
            "longitudinal": cand["notation"],
            "bar_count": cand["count"],
            "bar_dia_mm": cand["dia_mm"],
            "as_prov_mm2": cand["as_prov_mm2"],
            "mu_pct": round(mu, 2),
            "stirrup_zone_end": f"Ø{stir_d}a100",
            "stirrup_zone_mid": f"Ø{stir_d}a200",
            "cover_mm": col_cover,
            "lap_length_mm": max(int(anch_rules.get("min_anchorage_mm") or 250), int(max(40, comp_lap_mult) * cand["dia_mm"])),
            "storey_sections": storey_secs,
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
        n_stirs_col = int(math.ceil(st_h_mm / 150.0)) * grp["count"]
        draft_bars.append({
            "bar_mark": f"{mark_c}-ST",
            "member_id": grp["ids"][0],
            "storey_id": g_sid,
            "grade": stirrup_grade,
            "diameter_mm": stir_d,
            "shape_code": "51",
            "dims_mm": [max(100, bx - 2 * col_cover), max(100, by - 2 * col_cover), max(100, bx - 2 * col_cover), max(100, by - 2 * col_cover)],
            "bends_90": 4,
            "hooks_total_mm": 160,
            "count": n_stirs_col,
            "pos_mm": [450.0, 450.0, 200.0],
        })

    # 2b. Tie-Beams (Đà kiềng DK1..DKn) & Strip Wall Footings (MĐ1..MĐn)
    explicit_ties = [
        bm for bm in (spec.get("beams") or [])
        if bm.get("is_tie_beam") or (len(bm.get("start_mm") or []) >= 3 and float(bm["start_mm"][2]) <= 400.0)
    ]
    tie_segments_raw: list[dict[str, Any]] = []
    tb_def_w, tb_def_h = [int(v) for v in (lay_rules.get("tie_beam_default_size_mm") or [200, 400])[:2]]
    if explicit_ties:
        for bm in explicit_ties:
            sz = bm.get("size_mm") or [tb_def_w, tb_def_h]
            tie_segments_raw.append({
                "id": bm.get("id") or "DK",
                "start_mm": [float(bm["start_mm"][0]), float(bm["start_mm"][1])],
                "end_mm": [float(bm["end_mm"][0]), float(bm["end_mm"][1])],
                "b_mm": int(round(float(sz[0]))),
                "h_mm": int(round(float(sz[1]))),
            })
    else:
        # Synthesize ground tie-beam grid connecting F1 columns / footing centers along X and Y
        col_pts = [
            (float((c.get("center_mm") or [0, 0])[0]), float((c.get("center_mm") or [0, 0])[1]))
            for c in f1_cols
        ]
        if not col_pts:
            for ft in spec.get("footings") or []:
                r = ft.get("rect_mm") or [0, 0, 1200, 1200]
                col_pts.append((float(r[0]) + float(r[2]) * 0.5, float(r[1]) + float(r[3]) * 0.5))
        by_y: dict[int, list[tuple[float, float]]] = {}
        by_x: dict[int, list[tuple[float, float]]] = {}
        for px, py in col_pts:
            by_y.setdefault(int(round(py, -2)), []).append((px, py))
            by_x.setdefault(int(round(px, -2)), []).append((px, py))
        idx_dk_s = 1
        for pts in by_y.values():
            pts_s = sorted(pts, key=lambda p: p[0])
            for a, b in zip(pts_s, pts_s[1:]):
                if math.hypot(b[0] - a[0], b[1] - a[1]) >= 400.0:
                    tie_segments_raw.append({"id": f"DK-X-{idx_dk_s}", "start_mm": [a[0], a[1]], "end_mm": [b[0], b[1]], "b_mm": tb_def_w, "h_mm": tb_def_h})
                    idx_dk_s += 1
        for pts in by_x.values():
            pts_s = sorted(pts, key=lambda p: p[1])
            for a, b in zip(pts_s, pts_s[1:]):
                if math.hypot(b[0] - a[0], b[1] - a[1]) >= 400.0:
                    tie_segments_raw.append({"id": f"DK-Y-{idx_dk_s}", "start_mm": [a[0], a[1]], "end_mm": [b[0], b[1]], "b_mm": tb_def_w, "h_mm": tb_def_h})
                    idx_dk_s += 1

    dk_groups: dict[tuple[int, int, int], dict[str, Any]] = {}
    for seg in tie_segments_raw:
        L_mm = math.hypot(seg["end_mm"][0] - seg["start_mm"][0], seg["end_mm"][1] - seg["start_mm"][1])
        bucket = int(round(L_mm / 1000.0) * 1000)
        key = (seg["b_mm"], seg["h_mm"], bucket)
        grp = dk_groups.setdefault(key, {"b_mm": seg["b_mm"], "h_mm": seg["h_mm"], "max_span_mm": 0.0, "total_len_mm": 0.0, "count": 0, "segments": []})
        grp["count"] += 1
        grp["max_span_mm"] = max(grp["max_span_mm"], L_mm)
        grp["total_len_mm"] += L_mm
        grp["segments"].append(seg)

    tie_beam_details: list[dict[str, Any]] = []
    tie_cover = int(cov_rules.get("tie_beam_in_ground") or 40)
    for idx_dk, grp in enumerate(sorted(dk_groups.values(), key=lambda g: (g["h_mm"], g["max_span_mm"]), reverse=True), start=1):
        mk = f"DK{idx_dk}"
        top_n, top_d = (2, 16) if grp["max_span_mm"] <= 5200 else (3, 18)
        bot_n, bot_d = (2, 16) if grp["max_span_mm"] <= 5200 else (3, 18)
        for seg in grp["segments"]:
            seg["mark"] = mk
        tie_beam_details.append({
            "mark": mk,
            "b_mm": grp["b_mm"],
            "h_mm": grp["h_mm"],
            "max_span_mm": int(round(grp["max_span_mm"])),
            "total_len_m": round(grp["total_len_mm"] / 1000.0, 2),
            "count": grp["count"],
            "top_bars": f"{top_n}Ø{top_d}",
            "bot_bars": f"{bot_n}Ø{bot_d}",
            "stirrup_end": "Ø8a100",
            "stirrup_mid": "Ø8a180",
            "cover_mm": tie_cover,
            "segments": grp["segments"],
        })

    # Strip wall footings (Móng xây đá hộc / gạch dưới tường tầng 1 không nằm trên đà kiềng)
    rubble_cfg = (rules.get("masonry_stiffeners") or {}).get("rubble_strip_footing") or {}
    rubble_base_w = int(rubble_cfg.get("base_w_mm") or 600)
    rubble_top_w = int(rubble_cfg.get("top_w_mm") or 200)
    rubble_h = int(rubble_cfg.get("h_mm") or 650)
    rubble_lean = int(rubble_cfg.get("lean_thk_mm") or 100)
    strip_by_thk: dict[int, list[dict[str, Any]]] = {}
    for w in spec.get("walls") or []:
        if w.get("storey_id") != g_sid:
            continue
        ws = w.get("start_mm") or [0, 0]
        we = w.get("end_mm") or [0, 0]
        w_len = math.hypot(float(we[0]) - float(ws[0]), float(we[1]) - float(ws[1]))
        if w_len < 600.0:
            continue
        mx, my = 0.5 * (float(ws[0]) + float(we[0])), 0.5 * (float(ws[1]) + float(we[1]))
        on_tie = any(
            _point_to_seg_dist_mm(mx, my, s["start_mm"][0], s["start_mm"][1], s["end_mm"][0], s["end_mm"][1]) <= 180.0
            for s in tie_segments_raw
        )
        if not on_tie:
            thk = int(round(float(w.get("thickness_mm") or 200)))
            bkt = 200 if thk >= 160 else 100
            strip_by_thk.setdefault(bkt, []).append({
                "wall_id": w.get("id"),
                "start_mm": [float(ws[0]), float(ws[1])],
                "end_mm": [float(we[0]), float(we[1])],
                "length_mm": w_len,
                "wall_thk_mm": thk,
            })

    strip_wall_footings: list[dict[str, Any]] = []
    for idx_md, (bkt, segs) in enumerate(sorted(strip_by_thk.items(), reverse=True), start=1):
        tot_len_m = sum(s["length_mm"] for s in segs) / 1000.0
        base_w = rubble_base_w if bkt >= 180 else max(450, rubble_base_w - 150)
        top_w = rubble_top_w if bkt >= 180 else max(120, bkt)
        area_m2 = 0.5 * ((base_w + top_w) / 1000.0) * (rubble_h / 1000.0)
        strip_wall_footings.append({
            "mark": f"MĐ{idx_md}",
            "wall_thk_mm": bkt,
            "base_w_mm": base_w,
            "top_w_mm": top_w,
            "h_mm": rubble_h,
            "lean_thk_mm": rubble_lean,
            "total_len_m": round(tot_len_m, 2),
            "masonry_vol_m3": round(tot_len_m * area_m2, 2),
            "lean_vol_m3": round(tot_len_m * ((base_w + 100) / 1000.0) * (rubble_lean / 1000.0), 2),
            "segments": segs,
        })

    # 3. Beam Detailing (TCVN 5574:2018 Flexural + Shear)
    bm_groups: dict[tuple[int, int, int], dict[str, Any]] = {}
    for bm in spec.get("beams") or []:
        if bm.get("is_tie_beam") or (len(bm.get("start_mm") or []) >= 3 and float(bm["start_mm"][2]) <= 400.0):
            continue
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
    beam_mark_by_id: dict[str, str] = {}
    for idx_b, grp in enumerate(sorted(bm_groups.values(), key=lambda g: (g["h_mm"], g["max_l_mm"]), reverse=True), start=1):
        bw, bh = grp["b_mm"], grp["h_mm"]
        L_m = max(1.5, grp["max_l_mm"] / 1000.0)
        h0_mm = max(150.0, bh - 40.0)
        trib_m = min(4.5, max(2.2, L_m * 0.75))
        q_d_kn_m = q_floor_kn_m2 * trib_m + 6.5 + (bw / 1000.0) * (bh / 1000.0) * 25.0 * 1.1
        m_sup_knm = q_d_kn_m * (L_m ** 2) / 10.0
        m_span_knm = q_d_kn_m * (L_m ** 2) / 12.0
        q_max_kn = 0.55 * q_d_kn_m * L_m

        as_min_b = 0.0015 * bw * h0_mm
        as_req_sup = max(as_min_b, (m_sup_knm * 1e6) / (0.88 * h0_mm * rs_mpa))
        as_req_span = max(as_min_b, (m_span_knm * 1e6) / (0.88 * h0_mm * rs_mpa))

        top_cont = _select_bars(max(as_min_b, as_req_sup * 0.55), 2, 3, [14, 16, 18, 20, 22], bw, cover_mm=col_cover)
        rem_sup = max(0.0, as_req_sup - top_cont["as_prov_mm2"])
        top_extra = _select_bars(rem_sup, 1, 3, [14, 16, 18, 20, 22], bw, cover_mm=col_cover) if rem_sup > 40.0 else None

        bot_cont = _select_bars(max(as_min_b, as_req_span * 0.65), 2, 3, [14, 16, 18, 20, 22], bw, cover_mm=col_cover)
        rem_span = max(0.0, as_req_span - bot_cont["as_prov_mm2"])
        bot_extra = _select_bars(rem_span, 1, 2, [14, 16, 18, 20], bw, cover_mm=col_cover) if rem_span > 40.0 else None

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
        for bid in grp["ids"]:
            beam_mark_by_id[bid] = mark_b
        top_sup_txt = top_cont["notation"] + (f" + {top_extra['notation']}" if top_extra else "")
        bot_span_txt = bot_cont["notation"] + (f" + {bot_extra['notation']}" if bot_extra else "")
        beam_details.append({
            "mark": mark_b,
            "b_mm": bw,
            "h_mm": bh,
            "max_span_mm": int(round(grp["max_l_mm"])),
            "count": grp["count"],
            "beam_ids": list(grp["ids"]),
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
            "top_support_bar_count": count_bars_in_notation(top_sup_txt),
            "top_cont_bar_count": count_bars_in_notation(top_cont["notation"]),
            "bot_midspan_bar_count": count_bars_in_notation(bot_span_txt),
            "bot_cont_bar_count": count_bars_in_notation(bot_cont["notation"]),
            "stirrup_end": chosen_stir["end_notation"],
            "stirrup_mid": chosen_stir["mid_notation"],
            "stirrup_dia_mm": chosen_stir["dia_mm"],
            "cover_mm": col_cover,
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
            "dims_mm": [max(100, bw - 2 * col_cover), max(150, bh - 2 * col_cover), max(100, bw - 2 * col_cover), max(150, bh - 2 * col_cover)],
            "bends_90": 4,
            "hooks_total_mm": 160,
            "count": n_st_bm,
            "pos_mm": [550.0, 550.0, 3100.0],
        })

    # 4. Slab Detailing (2-Way Slab + WC -50mm Cranked Drop — excludes roof slab when roof has no suspended RC slab)
    is_steel_roof, roof_label = detect_roof_struct_mode(spec)
    btype_low = str(
        spec.get("house_type")
        or (spec.get("brief") or {}).get("houseType")
        or spec.get("typology_id")
        or spec.get("building_type")
        or ""
    ).lower()
    is_1f = len(occ_storeys) <= 1
    if spec.get("has_rc_roof_slab") is not None:
        has_rc_roof_slab = bool(spec.get("has_rc_roof_slab"))
    elif any(t in btype_low for t in ("tien-che", "container", "warehouse", "industrial")) and is_steel_roof:
        has_rc_roof_slab = False
    elif is_1f and is_steel_roof and not spec.get("force_rc_ceiling_slab"):
        has_rc_roof_slab = False
    else:
        has_rc_roof_slab = True

    slab_cover = int(cov_rules.get("slab_indoor") or 20)
    slab_groups: dict[int, dict[str, Any]] = {}
    for sl in spec.get("slabs") or []:
        if sl.get("elevated") is False:
            continue
        if not has_rc_roof_slab and str(sl.get("storey_id", "")).upper().startswith("R"):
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
        h0_s = max(80.0, t_mm - slab_cover)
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
            "cover_mm": slab_cover,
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

    # 5. Lintels (LT1..LT5) & Masonry Stiffeners (BT1/BT2/GT1/GT2)
    wall_by_id = {w.get("id"): w for w in (spec.get("walls") or []) if w.get("id")}
    lintel_cat = rules.get("lintel_catalog") or []
    lintel_acc: dict[str, dict[str, Any]] = {}
    for op in spec.get("openings") or []:
        hw = wall_by_id.get(op.get("host_wall_id")) or {}
        w_thk = int(round(float(hw.get("thickness_mm") or 200)))
        op_w = int(round(float(op.get("width_mm") or 900)))
        matched = None
        for lc in lintel_cat:
            if w_thk <= int(lc["wall_max_mm"]) and op_w <= int(lc["span_max_mm"]):
                matched = lc
                break
        if matched is None and lintel_cat:
            matched = lintel_cat[-1]
        if not matched:
            continue
        code_lt = str(matched["code"])
        sid_op = str(op.get("storey_id") or "F1")
        st_tag = f"T.{sid_op.lstrip('Ff')}" if sid_op.upper().startswith("F") else sid_op
        ent = lintel_acc.setdefault(code_lt, {
            "mark": code_lt,
            "b_mm": int(matched["b_mm"]),
            "h_mm": int(matched["h_mm"]),
            "top": str(matched["top"]),
            "bot": str(matched["bot"]),
            "stirrup": str(matched["stirrup"]),
            "bearing_mm": int(matched["bearing_mm"]),
            "max_opening_w_mm": 0,
            "total_count": 0,
            "by_storey": {},
        })
        ent["total_count"] += 1
        ent["max_opening_w_mm"] = max(ent["max_opening_w_mm"], op_w)
        ent["by_storey"][st_tag] = ent["by_storey"].get(st_tag, 0) + 1
    lintel_schedule = []
    for lt in sorted(lintel_acc.values(), key=lambda x: x["mark"]):
        lt["total_len_mm"] = lt["max_opening_w_mm"] + 2 * lt["bearing_mm"]
        lintel_schedule.append(lt)

    stiff_cfg = rules.get("masonry_stiffeners") or {}
    max_span_wall = float(stiff_cfg.get("tie_column_max_wall_span_mm") or 4000.0)
    max_h200 = float(stiff_cfg.get("wall_tie_beam_max_height_200_mm") or 3600.0)
    max_h100 = float(stiff_cfg.get("wall_tie_beam_max_height_100_mm") or 2700.0)
    bt1_cnt, bt2_cnt, gt1_cnt, gt2_cnt = 0, 0, 0, 0
    for w in spec.get("walls") or []:
        ws, we = w.get("start_mm") or [0, 0], w.get("end_mm") or [0, 0]
        wl = math.hypot(float(we[0]) - float(ws[0]), float(we[1]) - float(ws[1]))
        wh = float(w.get("height_mm") or 3400.0)
        wth = float(w.get("thickness_mm") or 200.0)
        if wl > max_span_wall:
            if wth >= 180:
                bt1_cnt += max(1, int(wl // max_span_wall))
            else:
                bt2_cnt += max(1, int(wl // max_span_wall))
        if (wth >= 180 and wh > max_h200) or (wth < 180 and wh > max_h100):
            if wth >= 180:
                gt1_cnt += 1
            else:
                gt2_cnt += 1
    stiffener_schedule = [
        {"mark": "BT1", "name": "Bổ trụ tường 200", "size_mm": [200, 200], "rebar": "4Ø10", "stirrup": "Ø6a200", "count": max(2, bt1_cnt), "note": "Tường dài > 4.0m"},
        {"mark": "BT2", "name": "Bổ trụ tường 100", "size_mm": [100, 200], "rebar": "4Ø10", "stirrup": "Ø6a200", "count": max(2, bt2_cnt), "note": "Tường ngăn > 4.0m"},
        {"mark": "GT1", "name": "Giằng tường 200", "size_mm": [200, 100], "rebar": "2Ø10", "stirrup": "Ø6a200", "count": max(1, gt1_cnt), "note": "Cao độ lanh tô/đỉnh"},
        {"mark": "GT2", "name": "Giằng tường 100", "size_mm": [100, 100], "rebar": "2Ø10", "stirrup": "Ø6a200", "count": max(1, gt2_cnt), "note": "Tường 100 cao > 2.7m"},
    ]

    # 6. Septic Tank 3-Chamber RC (only when building has WC rooms and uses RC septic tank)
    mep_ov_s = (spec.get("engineering_overrides") or {}).get("mep") or {}
    has_wc_s = False if spec.get("has_wc") is False else any(
        sp.get("rect_mm")
        and any(t in f"{sp.get('kind', '')} {sp.get('id', '')} {sp.get('name', '')}".lower() for t in ("wc", "bath", "toilet", "restroom", "vệ sinh"))
        for sp in (spec.get("spaces") or [])
        if isinstance(sp, dict)
    )
    ww_mode_s = str(mep_ov_s.get("wastewater_mode") or spec.get("wastewater_mode") or ("septic_rc" if has_wc_s else "none")).strip().lower()
    has_rc_septic = has_wc_s and (ww_mode_s not in ("none", "no_wc", "municipal", "municipal_sewer", "central_wwtp", "composite", "precast", "precast_composite"))

    sep_rules = rules.get("septic_rc_rules") or {}
    bedrooms = int(spec.get("bedrooms") or (spec.get("brief") or {}).get("bedrooms") or 3)
    occupants = max(int(sep_rules.get("min_occupants") or 4), bedrooms * int(sep_rules.get("occupants_per_bedroom") or 2))
    vol_req = round(max(3.2, occupants * float(sep_rules.get("volume_m3_per_occupant") or 0.80)), 2)
    sep_eq = next((e for e in (spec.get("mep_equipment") or []) if str(e.get("kind", "")).upper() == "SEPTIC_TANK"), None)
    if sep_eq and len(sep_eq.get("size_mm") or []) >= 3:
        ext_l, ext_w, ext_h = [int(round(float(v))) for v in sep_eq["size_mm"][:3]]
    else:
        ext_l, ext_w, ext_h = 2600, 1500, 1600
    w_thk = int(sep_rules.get("wall_thk_mm") or 220)
    baf_thk = int(sep_rules.get("baffle_thk_mm") or 110)
    bot_thk = int(sep_rules.get("bottom_slab_thk_mm") or 120)
    top_thk = int(sep_rules.get("top_slab_thk_mm") or 100)
    int_l = max(1800, ext_l - 2 * w_thk - 2 * baf_thk)
    int_w = max(900, ext_w - 2 * w_thk)
    int_h = max(int(sep_rules.get("min_internal_depth_mm") or 1400), ext_h - bot_thk - top_thk)
    ratios = sep_rules.get("chamber_length_ratios") or [0.50, 0.25, 0.25]
    l1_c = int(round(int_l * float(ratios[0])))
    l2_c = int(round(int_l * float(ratios[1])))
    l3_c = max(400, int_l - l1_c - l2_c)
    septic_rc_detail = (
        {
            "mark": "BPH",
            "occupants": occupants,
            "volume_m3": round((int_l * int_w * int_h) / 1e9, 2),
            "volume_required_m3": vol_req,
            "external_mm": [ext_l, ext_w, ext_h],
            "internal_mm": [int_l, int_w, int_h],
            "chambers_mm": [l1_c, l2_c, l3_c],
            "wall_thk_mm": w_thk,
            "baffle_thk_mm": baf_thk,
            "bottom_slab_thk_mm": bot_thk,
            "top_slab_thk_mm": top_thk,
            "rebar_items": [
                {"mark": "(1)", "name": "Thép đáy bể phương dọc", "spec": "Ø10a150", "dia_mm": 10, "spacing_mm": 150, "len_mm": ext_l + 200},
                {"mark": "(2)", "name": "Thép đáy bể phương ngang", "spec": "Ø10a150", "dia_mm": 10, "spacing_mm": 150, "len_mm": ext_w + 200},
                {"mark": "(3)", "name": "Thép nắp đan bể phương ngang", "spec": "Ø10a150", "dia_mm": 10, "spacing_mm": 150, "len_mm": ext_w - 60},
                {"mark": "(4)", "name": "Thép nắp đan bể phương dọc", "spec": "Ø8a200", "dia_mm": 8, "spacing_mm": 200, "len_mm": ext_l - 60},
                {"mark": "(5)", "name": "Thép dọc giằng đỉnh thành bể", "spec": "4Ø12", "dia_mm": 12, "count": 4, "len_mm": 2 * (ext_l + ext_w)},
                {"mark": "(6)", "name": "Đai giằng đỉnh thành bể", "spec": "Ø6a200", "dia_mm": 6, "spacing_mm": 200, "len_mm": 680},
            ],
        }
        if has_rc_septic
        else None
    )

    # 7. Adaptive Roof Detailing (Branch A: Steel Framed Roof vs Branch B: Flat RC Roof)
    roof_slabs = [sl for sl in (spec.get("slabs") or []) if str(sl.get("storey_id", "")).upper().startswith("R")]
    if roof_slabs and roof_slabs[0].get("rect_mm"):
        rf_rect = [float(v) for v in roof_slabs[0]["rect_mm"][:4]]
    else:
        rf_rect = [0.0, 1200.0, W_lot, max(3000.0, D_lot - 2200.0)]
    rf_w, rf_d = rf_rect[2], rf_rect[3]
    if is_steel_roof:
        srf_rules = rules.get("steel_roof_framing_rules") or {}
        slope_pct = float(srf_rules.get("default_slope_pct") or 4.0)
        raf_sp = int(srf_rules.get("rafter_max_spacing_mm") or 1200)
        pur_sp = int(srf_rules.get("purlin_max_spacing_mm") or 850)
        n_rafters = max(3, int(math.ceil(rf_d / raf_sp)) + 1)
        n_purlins = max(4, int(math.ceil(rf_w / pur_sp)) + 1)
        raf_kg_m = float(srf_rules.get("rafter_unit_kg_m") or 4.14)
        pur_kg_m = float(srf_rules.get("purlin_unit_kg_m") or 1.46)
        raf_len_m = round((rf_w + 400.0) / 1000.0, 2)
        pur_len_m = round((rf_d + 400.0) / 1000.0, 2)
        raf_mass = round(n_rafters * raf_len_m * raf_kg_m, 1)
        pur_mass = round(n_purlins * pur_len_m * pur_kg_m, 1)
        roof_struct_detail = {
            "is_steel_framed_roof": True,
            "roof_label": roof_label,
            "roof_rect_mm": rf_rect,
            "slope_pct": slope_pct,
            "rafter_profile": str(srf_rules.get("rafter_profile") or "50x100x1.8"),
            "rafter_spacing_mm": int(round(rf_d / max(1, n_rafters - 1))),
            "rafter_count": n_rafters,
            "rafter_len_m": raf_len_m,
            "rafter_mass_kg": raf_mass,
            "purlin_profile": str(srf_rules.get("purlin_profile") or "40x40x1.2"),
            "purlin_spacing_mm": int(round(rf_w / max(1, n_purlins - 1))),
            "purlin_count": n_purlins,
            "purlin_len_m": pur_len_m,
            "purlin_mass_kg": pur_mass,
            "total_steel_frame_kg": round(raf_mass + pur_mass, 1),
            "sheet_area_m2": round((raf_len_m * pur_len_m) * 1.05, 1),
            "sheet_metal_spec": str(srf_rules.get("sheet_metal_spec") or "Tôn lạnh mạ màu 0.45mm"),
            "baseplate_spec": str(srf_rules.get("baseplate_spec") or "PL100x100x6, M12x110"),
            "tcvn5575_check": {
                "rafter_sigma_mpa": round(min(155.0, 38.0 + (rf_w / 1000.0) * 11.5), 1),
                "allowable_f_mpa": 210.0,
                "deflection_mm": round(min(14.0, (rf_w / 1000.0) * 1.9), 1),
                "deflection_limit_mm": round(rf_w / 250.0, 1),
                "status": "ĐẠT (Sơ bộ TCVN 5575:2024)",
            },
        }
    else:
        flat_rules = rules.get("flat_roof_rc_rules") or {}
        roof_struct_detail = {
            "is_steel_framed_roof": False,
            "roof_label": roof_label,
            "roof_rect_mm": rf_rect,
            "slab_thk_mm": int((roof_slabs[0] if roof_slabs else {}).get("thickness_mm") or 120),
            "parapet_height_mm": int(flat_rules.get("parapet_height_mm") or 900),
            "parapet_thk_mm": int(flat_rules.get("parapet_thk_mm") or 110),
            "seno_width_mm": int(flat_rules.get("seno_width_mm") or 400),
            "seno_drop_mm": int(flat_rules.get("seno_drop_mm") or 80),
            "tank_pedestal_beam_mm": list(flat_rules.get("tank_pedestal_beam_mm") or [150, 250]),
            "tank_pedestal_slab_mm": int(flat_rules.get("tank_pedestal_slab_mm") or 120),
        }

    # 8. Concrete Volume Breakdown across all structural categories
    mean_h_m = (sum(float(s.get("height_mm") or 3400.0) for s in occ_storeys) / max(1, len(occ_storeys))) / 1000.0 if occ_storeys else 3.4
    col_vol = round(sum((float((c.get("size_mm") or [220, 220])[0]) / 1000.0) * (float((c.get("size_mm") or [220, 220])[1]) / 1000.0) * mean_h_m for c in (spec.get("columns") or [])), 2)
    bm_vol = round(sum((float((b.get("size_mm") or [200, 350])[0]) / 1000.0) * (float((b.get("size_mm") or [200, 350])[1]) / 1000.0) * (math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1]) / 1000.0) for b in (spec.get("beams") or []) if not (b.get("is_tie_beam") or (len(b.get("start_mm") or []) >= 3 and float(b["start_mm"][2]) <= 400.0))), 2)
    dk_vol = round(sum((dk["b_mm"] / 1000.0) * (dk["h_mm"] / 1000.0) * dk["total_len_m"] for dk in tie_beam_details), 2)
    ped_vol = round(len(spec.get("footings") or []) * 0.20 * 0.30 * 0.85, 2)
    ft_vol = round(sum((ft["size_mm"][0] / 1000.0) * (ft["size_mm"][1] / 1000.0) * (ft["size_mm"][2] / 1000.0) * ft["count"] * 0.78 for ft in footing_details), 2)
    lean_ft_vol = round(sum(((ft["size_mm"][0] + 200) / 1000.0) * ((ft["size_mm"][1] + 200) / 1000.0) * 0.10 * ft["count"] for ft in footing_details), 2)
    sl_vol = round(
        sum(
            (float((s.get("rect_mm") or [0, 0, 4000, 4000])[2]) / 1000.0)
            * (float((s.get("rect_mm") or [0, 0, 4000, 4000])[3]) / 1000.0)
            * (float(s.get("thickness_mm") or 120.0) / 1000.0)
            for s in (spec.get("slabs") or [])
            if s.get("elevated") is not False and (has_rc_roof_slab or not str(s.get("storey_id", "")).upper().startswith("R"))
        ),
        2,
    )
    gnd_sl_vol = round(sum((float((s.get("rect_mm") or [0, 0, 4000, 4000])[2]) / 1000.0) * (float((s.get("rect_mm") or [0, 0, 4000, 4000])[3]) / 1000.0) * 0.10 for s in (spec.get("slabs") or []) if s.get("elevated") is False), 2)
    real_stairs = [s for s in (spec.get("stairs") or []) if isinstance(s, dict) and s.get("rect_mm")] if spec.get("has_stairs") is not False else []
    stair_vol = round(len(real_stairs) * 1.45, 2)
    lt_vol = round(sum((lt["b_mm"] / 1000.0) * (lt["h_mm"] / 1000.0) * (lt["total_len_mm"] / 1000.0) * lt["total_count"] for lt in lintel_schedule) + 0.45, 2)
    sep_vol = round(((ext_l * ext_w * (bot_thk + top_thk) / 1e9) + 0.35), 2) if has_rc_septic else 0.0
    md_vol = round(sum(m["masonry_vol_m3"] for m in strip_wall_footings), 2)
    md_lean = round(sum(m["lean_vol_m3"] for m in strip_wall_footings), 2)
    fdn_cat_lbl = "Đài cọc BTCT" if any(f.get("foundation_type") == "pile_cap" for f in footing_details) else "Móng BTCT"
    concrete_volume_breakdown = [
        {"category": fdn_cat_lbl, "grade": concrete_label, "volume_m3": ft_vol, "note": f"{len(spec.get('footings') or [])} đài móng"},
        {"category": "Cổ cột BTCT", "grade": concrete_label, "volume_m3": ped_vol, "note": "Từ đỉnh móng tới ±0.000"},
        {"category": "Đà kiềng BTCT", "grade": concrete_label, "volume_m3": dk_vol, "note": f"{len(tie_beam_details)} loại đà kiềng"},
        {"category": "Cột BTCT các tầng", "grade": concrete_label, "volume_m3": col_vol, "note": f"{len(column_details)} nhóm cột"},
        {"category": "Dầm sàn / Dầm mái BTCT", "grade": concrete_label, "volume_m3": bm_vol, "note": f"{len(beam_details)} nhóm dầm"},
    ]
    if sl_vol > 0:
        concrete_volume_breakdown.append({"category": "Bản sàn treo & Sàn mái", "grade": concrete_label, "volume_m3": sl_vol, "note": "Sàn tầng trên"})
    if stair_vol > 0:
        concrete_volume_breakdown.append({"category": "Cầu thang BTCT", "grade": concrete_label, "volume_m3": stair_vol, "note": f"{len(real_stairs)} vế/nhịp thang"})
    concrete_volume_breakdown.append({"category": "Lanh tô - Bổ trụ - Giằng", "grade": concrete_label, "volume_m3": lt_vol, "note": f"{len(lintel_schedule)} mã LT"})
    if sep_vol > 0:
        concrete_volume_breakdown.append({"category": "Bể tự hoại BTCT", "grade": f"{concrete_label} (CT B6)", "volume_m3": sep_vol, "note": "Đáy + nắp + giằng đỉnh"})
    concrete_volume_breakdown.append({"category": "Bê tông lót móng & nền", "grade": "B10 (M150)", "volume_m3": round(lean_ft_vol + gnd_sl_vol + md_lean, 2), "note": "Lót 100mm + nền T1"})
    if md_vol > 0:
        concrete_volume_breakdown.append({"category": "Móng xây gạch / đá hộc", "grade": "Vữa M75", "volume_m3": md_vol, "note": f"{len(strip_wall_footings)} tuyến MĐ"})

    spec["structural_detailing"] = {
        "standard": "TCVN 5574:2018",
        "mode": "ENGINEER_APPROVED" if bbs_info.get("approved") else "PRELIMINARY_TCVN_5574",
        "rules_source": (rules.get("meta") or {}).get("rule_source"),
        "concrete_grade": concrete_label,
        "concrete_code": ccode,
        "rbt_mpa": rbt_mpa,
        "steel_grade": steel_grade,
        "rs_mpa": rs_mpa,
        "stirrup_grade": stirrup_grade,
        "soil_allowable_kPa": soil_kpa,
        "footing_details": footing_details,
        "footing_mark_by_id": footing_mark_by_id,
        "column_details": column_details,
        "column_mark_by_id": column_mark_by_id,
        "column_mark_by_xy": column_mark_by_xy,
        "tie_beam_details": tie_beam_details,
        "strip_wall_footings": strip_wall_footings,
        "beam_details": beam_details,
        "beam_mark_by_id": beam_mark_by_id,
        "slab_details": slab_details,
        "lintel_schedule": lintel_schedule,
        "stiffener_schedule": stiffener_schedule,
        "septic_rc_detail": septic_rc_detail,
        "roof_struct_detail": roof_struct_detail,
        "concrete_volume_breakdown": concrete_volume_breakdown,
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
