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

