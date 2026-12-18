"""Approved Structural Rebar Schedule (`BBS`), `IfcReinforcingBar` & 11.7m Cutting-Stock Optimizer (`v0.23.0`).

Implements `AI-House-BIM` Section 03 (`Structural interface`) & Section 04 (`Reinforcement Engine` + `M4`):
- Strictly refuses to invent rebar when `spec.get("approved_rebar_schedule")` is absent (`Null != 0` + `NOT_GENERATED`).
- When an engineer-approved schedule (`approver_name`, `approval_id`, `bars`) is supplied:
  1. Computes exact centerline cut length per bar mark (`dims_mm` + bend radius deduction / hook rules, never double-counting hooks/laps).
  2. Computes exact SI mass (`L_m * pi * d_m^2 / 4 * 7850 kg/m³`).
  3. Runs commercial `11,700 mm` stock-bar 1D Cutting-Stock optimization (`saw_kerf_mm = 3`, tracking reusable offcuts >= `800 mm`).
  4. Exports `bbs.csv` (with CSV formula-injection protection) and provides typed bar records for `IfcReinforcingBar` in `IFC4`.
"""
import csv
import math
import os
from .spec_schema import deterministic_ifc_guid


STEEL_DENSITY_KG_M3 = 7850.0
STOCK_BAR_LENGTH_MM = 11700
SAW_KERF_MM = 3


def csv_safe_cell(val):
    """Prevent CSV Formula Injection (`=`, `+`, `-`, `@`, `\\t`, `\\r`) per `AI-House-BIM` Section 07 Security."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        return val
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _solve_1d_cutting_stock_ffd(piece_lengths_mm: list, stock_mm: int = STOCK_BAR_LENGTH_MM, kerf_mm: int = SAW_KERF_MM) -> dict:
    """First-Fit Decreasing (FFD) 1D commercial bar cutting-stock solver with splice/lap allowance when a piece > 11.7m."""
    expanded = []
    lap_splices = 0
    for L_raw in piece_lengths_mm:
        L = int(math.ceil(L_raw))
        while L > stock_mm:
            expanded.append(stock_mm)
            # Remaining length includes 40*d lap splice allowance (approx 600mm conservative if d<=16)
            L = (L - stock_mm) + 600
            lap_splices += 1
        if L > 0:
            expanded.append(L)

    expanded.sort(reverse=True)
    bins_rem = []  # remaining mm in each 11.7m stock bar
    for p in expanded:
        placed = False
        for i, rem in enumerate(bins_rem):
            needed = p if rem == stock_mm else (p + kerf_mm)
            if rem >= needed:
                bins_rem[i] -= needed
                placed = True
                break
        if not placed:
            bins_rem.append(stock_mm - p)

    total_stock_mm = len(bins_rem) * stock_mm
    used_net_mm = sum(expanded)
    reusable_remnants_mm = sum(r for r in bins_rem if r >= 800)
    scrap_mm = max(0, total_stock_mm - used_net_mm - reusable_remnants_mm)
    return {
        "stock_length_mm": stock_mm,
        "bars_to_purchase": len(bins_rem),
        "lap_splices_added": lap_splices,
        "net_cut_total_m": round(used_net_mm / 1000.0, 3),
        "purchased_stock_total_m": round(total_stock_mm / 1000.0, 3),
        "reusable_remnants_m": round(reusable_remnants_mm / 1000.0, 3),
        "scrap_waste_pct": round((scrap_mm / max(1, total_stock_mm)) * 100.0, 2),
    }


def compute_approved_bbs(spec: dict) -> dict:
    """Evaluate `spec.get('approved_rebar_schedule')`. Returns `status='UNSPECIFIED'` (`Null != 0`) when absent."""
    sched = spec.get("approved_rebar_schedule")
    if not isinstance(sched, dict) or not sched.get("bars"):
        return {
            "approved": False,
            "status": "UNSPECIFIED_NEED_ENGINEER_BBS",
            "total_mass_kg": None,
            "bars": [],
            "cutting_stock_by_diameter": {},
        }

    approver = str(sched.get("approver_name") or "").strip()
    approval_id = str(sched.get("approval_id") or "").strip()
    if not approver or not approval_id:
        raise ValueError("`approved_rebar_schedule` must include human `approver_name` and `approval_id` (AI cannot self-approve rebar).")

    pid = str(spec.get("project_id") or "ARCH-PROJ")
    density = float(sched.get("density_kg_m3") or STEEL_DENSITY_KG_M3)
    bbs_rows = []
    pieces_by_dia = {}
    total_mass_kg = 0.0

    for idx, b in enumerate(sched["bars"], start=1):
        mark = str(b["bar_mark"])
        member_id = str(b.get("member_id") or "STR")
        storey_id = str(b.get("storey_id") or "F1")
        grade = str(b.get("grade") or ("CB400-V" if int(b["diameter_mm"]) >= 10 else "CB240-T"))
        dia_mm = int(b["diameter_mm"])
        if dia_mm <= 0:
            raise ValueError(f"Invalid rebar diameter on {mark}: {dia_mm}")
        count = int(b["count"])
        if count <= 0:
            raise ValueError(f"Invalid rebar count on {mark}: {count}")

        # Centerline cut length: either explicit `centerline_mm`, or sum(`dims_mm`) + `hooks_mm` - `bend_deduction_mm`
        if "centerline_mm" in b and b["centerline_mm"] is not None:
            cut_len_mm = float(b["centerline_mm"])
        else:
            dims = [float(x) for x in (b.get("dims_mm") or [])]
            if not dims:
                raise ValueError(f"Rebar {mark} missing both `centerline_mm` and `dims_mm`")
            n_bends_90 = int(b.get("bends_90", max(0, len(dims) - 1)))
            hooks_mm = float(b.get("hooks_total_mm", 0.0))  # hooks explicitly once, never added twice
            bend_ded = n_bends_90 * 2.0 * dia_mm
            cut_len_mm = sum(dims) + hooks_mm - bend_ded

        total_len_m = (cut_len_mm * count) / 1000.0
        d_m = dia_mm / 1000.0
        unit_kg_per_m = (math.pi * (d_m ** 2) / 4.0) * density
        mass_kg = total_len_m * unit_kg_per_m
        total_mass_kg += mass_kg

        pieces_by_dia.setdefault(dia_mm, []).extend([cut_len_mm] * count)

        bbs_rows.append({
            "line_no": idx,
            "bar_mark": mark,
            "member_id": member_id,
            "storey_id": storey_id,
            "grade": grade,
            "diameter_mm": dia_mm,
            "shape_code": str(b.get("shape_code") or "00"),
            "cut_length_mm": round(cut_len_mm, 1),
            "count": count,
            "total_length_m": round(total_len_m, 3),
            "mass_kg": round(mass_kg, 3),
            "pos_mm": b.get("pos_mm") or [500.0, 500.0, 0.0],
            "ifc_guid": deterministic_ifc_guid(pid, f"REBAR:{member_id}:{mark}"),
        })

    stock_summary = {}
    total_purchased_kg = 0.0
    for dia_mm, plist in sorted(pieces_by_dia.items()):
        cs = _solve_1d_cutting_stock_ffd(plist, stock_mm=int(sched.get("stock_length_mm") or STOCK_BAR_LENGTH_MM))
        d_m = dia_mm / 1000.0
        unit_kg_m = (math.pi * (d_m ** 2) / 4.0) * density
        cs["purchased_mass_kg"] = round(cs["purchased_stock_total_m"] * unit_kg_m, 3)
        total_purchased_kg += cs["purchased_mass_kg"]
        stock_summary[f"D{dia_mm}"] = cs

    return {
        "approved": True,
        "status": "ENGINEER_APPROVED",
        "approver_name": approver,
        "approval_id": approval_id,
        "approved_date": str(sched.get("approved_date") or ""),
        "source_id": str(sched.get("source_id") or approval_id),
        "total_net_mass_kg": round(total_mass_kg, 3),
        "total_purchased_stock_mass_kg": round(total_purchased_kg, 3),
        "tie_wire_kg": round(total_mass_kg * 0.014, 2),
        "spacer_blocks_pc": int(math.ceil(total_mass_kg * 0.045)),
        "bars": bbs_rows,
        "cutting_stock_by_diameter": stock_summary,
    }


def export_bbs_csv(bbs_data: dict, out_csv_path: str) -> str:
    """Export `bbs.csv` only when `bbs_data['approved']` is True; return None otherwise (no fake placeholder files!)."""
    if not bbs_data or not bbs_data.get("approved"):
        return None
    os.makedirs(os.path.dirname(os.path.abspath(out_csv_path)), exist_ok=True)
    with open(out_csv_path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow([
            "line_no", "bar_mark", "member_id", "storey_id", "grade", "diameter_mm",
            "shape_code", "cut_length_mm", "count", "total_length_m", "mass_kg", "approver", "approval_id",
        ])
        for b in bbs_data["bars"]:
            wr.writerow([
                b["line_no"],
                csv_safe_cell(b["bar_mark"]),
                csv_safe_cell(b["member_id"]),
                csv_safe_cell(b["storey_id"]),
                csv_safe_cell(b["grade"]),
                b["diameter_mm"],
                csv_safe_cell(b["shape_code"]),
                b["cut_length_mm"],
                b["count"],
                b["total_length_m"],
                b["mass_kg"],
                csv_safe_cell(bbs_data["approver_name"]),
                csv_safe_cell(bbs_data["approval_id"]),
            ])
    return out_csv_path


def _parse_dia_spacing(notation: str, default_dia: int = 10, default_spacing: int = 200) -> tuple[int, int]:
    """Parse notation such as 'Ø10a150' or '2Ø16' into (dia_mm, spacing_or_count)."""
    import re
    s = str(notation or "")
    m = re.search(r"Ø\s*(\d+)(?:\s*[a@]\s*(\d+))?", s)
    if m:
        return int(m.group(1)), int(m.group(2) or default_spacing)
    m2 = re.search(r"D\s*(\d+)", s)
    if m2:
        return int(m2.group(1)), default_spacing
    return default_dia, default_spacing


def _parse_count_dia(notation: str, default_cnt: int = 2, default_dia: int = 16) -> tuple[int, int]:
    """Parse notation like '3Ø18' or '4Ø16 + 2Ø16' into total (count, dia_mm)."""
    import re
    total_cnt = 0
    max_dia = 0
    for cnt_s, dia_s in re.findall(r"(\d+)\s*Ø\s*(\d+)", str(notation or "")):
        total_cnt += int(cnt_s)
        max_dia = max(max_dia, int(dia_s))
    if total_cnt > 0:
        return total_cnt, max_dia
    return default_cnt, default_dia


def _diameter_band(dia_mm: int) -> str:
    if dia_mm <= 10:
        return "<=10"
    if dia_mm <= 18:
        return "10..18"
    return ">18"


def compute_prelim_rebar_bbs(spec: dict) -> dict:
    """Compute non-contractual preliminary Rebar BBS (TCVN 5574/5572) from structural_detailing.

    Strictly separate from `compute_approved_bbs(spec)` — NEVER populates `approved_rebar_schedule`
    or alters contract steel pricing (`Null != 0` remains intact).
    """
    sdet = (spec or {}).get("structural_detailing") or {}
    steel_grade = str(sdet.get("steel_grade") or "CB300-V")
    stirrup_grade = str(sdet.get("stirrup_grade") or "CB240-T")
    occ_storeys = [s for s in (spec.get("storeys") or []) if not str(s.get("id", "")).upper().startswith("R")]
    n_occ = max(1, len(occ_storeys))
    mean_h_mm = int(round(sum(float(s.get("height_mm") or 3400.0) for s in occ_storeys) / n_occ)) if occ_storeys else 3400

    rows: list[dict] = []

    def _add_row(
        bar_mark: str,
        member: str,
        member_group: str,
        storey_id: str,
        shape_code: str,
        dims_mm: list[int],
        dia_mm: int,
        count: int,
        bends_90: int = 0,
        hooks_total_mm: int = 0,
        grade: str | None = None,
    ) -> None:
        d_i = max(6, int(dia_mm))
        c_i = max(1, int(count))
        dims_clean = [max(40, int(round(x))) for x in dims_mm if x is not None]
        if not dims_clean:
            dims_clean = [1000]
        cut_mm = max(150.0, float(sum(dims_clean) + hooks_total_mm - bends_90 * 2.0 * d_i))
        total_len_m = (cut_mm * c_i) / 1000.0
        d_m = d_i / 1000.0
        unit_kg_m = (math.pi * (d_m ** 2) / 4.0) * STEEL_DENSITY_KG_M3
        mass_kg = total_len_m * unit_kg_m
        rows.append({
            "bar_mark": bar_mark,
            "member": member,
            "member_group": member_group,
            "storey_id": storey_id,
            "grade": grade or (stirrup_grade if d_i <= 10 else steel_grade),
            "shape_code": str(shape_code),
            "dims_mm": dims_clean,
            "bends_90": bends_90,
            "hooks_total_mm": hooks_total_mm,
            "diameter_mm": d_i,
            "cut_length_mm": int(round(cut_mm)),
            "count": c_i,
            "total_length_m": round(total_len_m, 2),
            "unit_weight_kg_m": round(unit_kg_m, 3),
            "total_mass_kg": round(mass_kg, 2),
            "diameter_band": _diameter_band(d_i),
        })

    # 1. Footings (bottom X/Y mesh + column starter dowels + starter stirrups)
    for ft in sdet.get("footing_details") or []:
        mk = str(ft.get("mark") or "M1")
        bw, bl, bh = [int(x) for x in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        cnt = max(1, int(ft.get("count") or 1))
        dx, sx = _parse_dia_spacing(ft.get("bottom_mesh_x"), 12, 150)
        dy, sy = _parse_dia_spacing(ft.get("bottom_mesh_y"), 12, 150)
        nx = (max(4, int(math.ceil((bl - 80) / max(100, sx))) + 1)) * cnt
        ny = (max(4, int(math.ceil((bw - 80) / max(100, sy))) + 1)) * cnt
        _add_row(f"{mk}-BX", f"Móng {mk}", "Móng & Cổ cột", "FOUND", "11", [140, max(400, bw - 80), 140], dx, nx, bends_90=2)
        _add_row(f"{mk}-BY", f"Móng {mk}", "Móng & Cổ cột", "FOUND", "11", [140, max(400, bl - 80), 140], dy, ny, bends_90=2)
        # Starter dowels anchored 40d into footing & lap 40d above slab
        _add_row(f"{mk}-COL-CHỜ", f"Cổ cột {mk}", "Móng & Cổ cột", "FOUND", "11", [250, bh + 750], 16, 4 * cnt, bends_90=1)
        _add_row(f"{mk}-COL-ĐAI", f"Đai cổ cột {mk}", "Móng & Cổ cột", "FOUND", "51", [170, 170, 170, 170], 8, 6 * cnt, bends_90=4, hooks_total_mm=140)

    # 2. Columns (main longitudinal bars + confinement/mid stirrups)
    for col in sdet.get("column_details") or []:
        mk = str(col.get("mark") or "C1")
        bx, by = [int(x) for x in (col.get("size_mm") or [220, 220])[:2]]
        cnt = max(1, int(col.get("count") or 1))
        n_bar = int(col.get("bar_count") or 4)
        dia_c = int(col.get("bar_dia_mm") or 16)
        lap_mm = int(col.get("lap_length_mm") or 40 * dia_c)
        _add_row(f"{mk}-THÉP DỌC", f"Cột {mk} ({bx}×{by})", "Cột BTCT", "ALL", "00", [mean_h_mm + lap_mm], dia_c, n_bar * cnt)
        sd_end, _ = _parse_dia_spacing(col.get("stirrup_zone_end"), 8, 100)
        n_st = max(8, int(math.ceil(mean_h_mm / 150.0))) * cnt
        _add_row(f"{mk}-ĐAI", f"Đai cột {mk}", "Cột BTCT", "ALL", "51", [max(100, bx - 50), max(100, by - 50), max(100, bx - 50), max(100, by - 50)], sd_end, n_st, bends_90=4, hooks_total_mm=140)

    # 3. Tie beams (from ground/foundation beams in spec) + Floor Beams
    def _beam_z_mm(bm: dict) -> float:
        s = bm.get("start_mm") or []
        if len(s) >= 3:
            return float(s[2])
        if bm.get("is_tie_beam") or bm.get("storey_id") in ("F1", "G", "FOUND", ""):
            return 0.0
        return 3400.0

    tie_beams = [b for b in (spec.get("beams") or []) if _beam_z_mm(b) <= 400.0]
    if tie_beams:
        tot_tie_mm = sum(math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1]) for b in tie_beams)
        avg_tie = max(2500, int(round(tot_tie_mm / max(1, len(tie_beams)))))
        _add_row("ĐK-DỌC", "Đà kiềng (trên+dưới)", "Đà kiềng", "FOUND", "11", [250, avg_tie, 250], 16, 4 * len(tie_beams), bends_90=2)
        _add_row("ĐK-ĐAI", "Đai đà kiềng", "Đà kiềng", "FOUND", "51", [150, 300, 150, 300], 8, int(math.ceil(tot_tie_mm / 180.0)), bends_90=4, hooks_total_mm=140)

    for bm in sdet.get("beam_details") or []:
        mk = str(bm.get("mark") or "D1")
        bw, bh = int(bm.get("b_mm") or 200), int(bm.get("h_mm") or 350)
        span_mm = max(1500, int(bm.get("max_span_mm") or 4000))
        cnt = max(1, int(bm.get("count") or 1))
        tc_n, tc_d = _parse_count_dia(bm.get("top_continuous"), 2, 16)
        bc_n, bc_d = _parse_count_dia(bm.get("bot_continuous"), 2, 16)
        _add_row(f"{mk}-CHỦ TRÊN", f"Dầm {mk} ({bw}×{bh})", "Dầm BTCT", "FLOOR", "11", [220, span_mm, 220], tc_d, tc_n * cnt, bends_90=2)
        _add_row(f"{mk}-CHỦ DƯỚI", f"Dầm {mk} ({bw}×{bh})", "Dầm BTCT", "FLOOR", "11", [220, span_mm, 220], bc_d, bc_n * cnt, bends_90=2)
        if bm.get("top_support_extra") not in (None, "—", ""):
            tx_n, tx_d = _parse_count_dia(bm.get("top_support_extra"), 1, 16)
            _add_row(f"{mk}-GỐI TRÊN", f"Gia cường gối {mk}", "Dầm BTCT", "FLOOR", "11", [180, max(900, int(span_mm * 0.35)), 180], tx_d, tx_n * cnt * 2, bends_90=2)
        if bm.get("bot_midspan_extra") not in (None, "—", ""):
            bx_n, bx_d = _parse_count_dia(bm.get("bot_midspan_extra"), 1, 16)
            _add_row(f"{mk}-NHỊP DƯỚI", f"Gia cường bụng {mk}", "Dầm BTCT", "FLOOR", "00", [max(1000, int(span_mm * 0.72))], bx_d, bx_n * cnt)
        sd_b, sp_b = _parse_dia_spacing(bm.get("stirrup_end"), 8, 120)
        n_st_b = max(6, int(math.ceil(span_mm / max(100, sp_b + 30)))) * cnt
        _add_row(f"{mk}-ĐAI", f"Đai dầm {mk}", "Dầm BTCT", "FLOOR", "51", [max(100, bw - 50), max(150, bh - 50), max(100, bw - 50), max(150, bh - 50)], sd_b, n_st_b, bends_90=4, hooks_total_mm=140)

    # 4. 2-way Slabs + Top support caps L/4 + Under-wall extra bars (2Ø12 / 1Ø12)
    for sl in sdet.get("slab_details") or []:
        mk = str(sl.get("mark") or "S1")
        span_s = max(2000, int(sl.get("design_span_mm") or 3600))
        ext_mm = max(600, int(sl.get("top_extend_mm") or span_s // 4))
        cnt = max(1, int(sl.get("count") or 1))
        bd, bsp = _parse_dia_spacing(sl.get("bottom_mesh"), 10, 150)
        td, tsp = _parse_dia_spacing(sl.get("top_support_mesh"), 10, 150)
        nb = max(8, int(math.ceil(span_s / max(100, bsp)))) * cnt * 2  # X + Y
        nt = max(8, int(math.ceil(span_s / max(100, tsp)))) * cnt * 2
        _add_row(f"{mk}-DƯỚI X/Y", f"Thép sàn lớp dưới {mk}", "Sàn BTCT", "FLOOR", "00", [span_s + 200], bd, nb)
        _add_row(f"{mk}-MŨ L/4", f"Thép mũ gối sàn {mk}", "Sàn BTCT", "FLOOR", "21", [90, ext_mm + 200, 90], td, nt, bends_90=2)
    # Under-wall extra bars on slab (2Ø12 for 200mm walls / 1Ø12 for 100mm walls)
    part_walls = [w for w in (spec.get("walls") or []) if not str(w.get("storey_id", "")).upper().startswith("R")]
    if part_walls:
        w200_len = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) for w in part_walls if float(w.get("thickness_mm") or 110) >= 180)
        w100_len = sum(math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) for w in part_walls if float(w.get("thickness_mm") or 110) < 180)
        if w200_len > 500:
            _add_row("S-GT200", "Thép gia cường dưới tường 200 (2Ø12)", "Sàn BTCT", "FLOOR", "11", [150, min(6000, int(w200_len / max(1, len(part_walls) // 4))), 150], 12, max(4, int(math.ceil(w200_len / 4000.0)) * 2), bends_90=2)
        if w100_len > 500:
            _add_row("S-GT100", "Thép gia cường dưới tường 100 (1Ø12)", "Sàn BTCT", "FLOOR", "11", [150, min(6000, int(w100_len / max(1, len(part_walls) // 4))), 150], 12, max(2, int(math.ceil(w100_len / 4000.0))), bends_90=2)

    # 5. Stairs & Lintels
    stairs = spec.get("stairs") or []
    for idx_st, st in enumerate(stairs, start=1):
        run_mm = int(round(float(st.get("run_length_mm") or 3600.0)))
        w_mm = int(round(float(st.get("width_mm") or 1100.0)))
        _add_row(f"TH{idx_st}-CHỦ", f"Thép dọc bản thang #{idx_st}", "Cầu thang BTCT", str(st.get("storey_id") or "F1"), "26", [450, int(run_mm * 1.15), 450], 12, max(6, int(math.ceil(w_mm / 150.0)) * 2), bends_90=2)
        _add_row(f"TH{idx_st}-CT", f"Thép cấu tạo bản thang #{idx_st}", "Cầu thang BTCT", str(st.get("storey_id") or "F1"), "00", [w_mm - 40], 8, max(12, int(math.ceil(run_mm / 200.0)) * 2))

    openings = spec.get("openings") or []
    if openings:
        avg_op_w = int(round(sum(float(o.get("width_mm") or 900.0) for o in openings) / len(openings)))
        _add_row("LT-CHỦ", f"Lanh tô cửa ({len(openings)} vị trí)", "Lanh tô - Bổ trụ", "ALL", "00", [avg_op_w + 500], 12, 4 * len(openings))
        _add_row("LT-ĐAI", "Đai lanh tô Ø6a150", "Lanh tô - Bổ trụ", "ALL", "51", [150, 150, 150, 150], 6, max(1, int(math.ceil((avg_op_w + 400) / 150.0))) * len(openings), bends_90=4, hooks_total_mm=100)

    by_band = {"<=10": 0.0, "10..18": 0.0, ">18": 0.0}
    total_mass = 0.0
    for r in rows:
        by_band[r["diameter_band"]] += float(r["total_mass_kg"])
        total_mass += float(r["total_mass_kg"])

    # Approximate RC volume for ratio reporting (strictly non-contractual)
    col_vol = sum(
        (float((c.get("size_mm") or [220, 220])[0]) / 1000.0)
        * (float((c.get("size_mm") or [220, 220])[1]) / 1000.0)
        * (mean_h_mm / 1000.0)
        for c in (spec.get("columns") or [])
    )
    bm_vol = sum(
        (float((b.get("size_mm") or [200, 350])[0]) / 1000.0)
        * (float((b.get("size_mm") or [200, 350])[1]) / 1000.0)
        * (math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1]) / 1000.0)
        for b in (spec.get("beams") or [])
    )
    sl_vol = sum(
        (float((s.get("rect_mm") or [0, 0, 4000, 4000])[2]) / 1000.0)
        * (float((s.get("rect_mm") or [0, 0, 4000, 4000])[3]) / 1000.0)
        * (float(s.get("thickness_mm") or 120.0) / 1000.0)
        for s in (spec.get("slabs") or [])
    )
    ft_vol = sum(
        (float((f.get("size_mm") or [1200, 1200, 450])[0]) / 1000.0)
        * (float((f.get("size_mm") or [1200, 1200, 450])[1]) / 1000.0)
        * (float((f.get("size_mm") or [1200, 1200, 450])[2]) / 1000.0)
        * int(f.get("count") or 1)
        for f in (sdet.get("footing_details") or [])
    )
    conc_m3 = max(1.0, col_vol + bm_vol + sl_vol + ft_vol)

    return {
        "approved": False,
        "status": "PRELIM_UNAPPROVED",
        "standard": "TCVN 5574:2018 / TCVN 5572:2012",
        "rows": rows,
        "by_diameter_band": {k: round(v, 2) for k, v in by_band.items()},
        "total_mass_kg_prelim": round(total_mass, 2),
        "concrete_m3_est": round(conc_m3, 2),
        "steel_ratio_kg_m3_prelim": round(total_mass / conc_m3, 1),
    }


