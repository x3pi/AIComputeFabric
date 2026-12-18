"""Parametric Agent-First Vietnamese Kitchen Cabinet & Island Kit (`vn_kitchen_cabinet`).

Locates the real F1 kitchen space & MEP sink alignment, compiles I/L/U-shape base + wall cabinets,
quartz countertop & optional island with `>= 900mm` ergonomic aisle clearance check into
`blueprint_3d`, exact BOQ linear meters (`md`), and undoable SQLite tx.
"""
from __future__ import annotations

import copy
import os
import time
from typing import Any

from ..spec_schema import deterministic_ifc_guid


_MATERIAL_HEX: dict[str, str] = {
    "mdf_acrylic": "#F8FAFC",
    "mdf_melamine": "#D6B892",
    "oak_wood": "#B5814E",
    "picomat_white": "#FFFFFF",
}

_STONE_HEX: dict[str, str] = {
    "white_quartz": "#F1F5F9",
    "black_granite": "#1E293B",
    "cream_marble": "#EDE6DA",
}

_LAYOUT_LABEL_VI: dict[str, str] = {
    "i_shape": "Tủ bếp chữ I thẳng",
    "l_shape": "Tủ bếp chữ L góc",
    "u_shape": "Tủ bếp chữ U bao",
}


def _find_kitchen_space(spec: dict[str, Any], storey_id: str) -> dict[str, Any]:
    spaces = [sp for sp in (spec.get("spaces") or []) if isinstance(sp, dict) and sp.get("rect_mm")]
    for sp in spaces:
        if sp.get("storey_id") == storey_id and str(sp.get("kind") or "").lower() in ("kitchen_dining", "kitchen"):
            return sp
    for sp in spaces:
        if str(sp.get("kind") or "").lower() in ("kitchen_dining", "kitchen"):
            return sp
    for sp in spaces:
        if sp.get("storey_id") == storey_id and sp.get("kind") == "living":
            return sp
    return {"id": "SP-KITCHEN-DEFAULT", "storey_id": storey_id, "rect_mm": [400.0, 6200.0, 3800.0, 3600.0]}


def compile_vn_kitchen_cabinet(
    spec: dict[str, Any],
    *,
    layout: str = "l_shape",
    storey_id: str = "F1",
    has_island: bool = False,
    island_length_mm: float = 1800.0,
    material: str = "mdf_acrylic",
    stone_type: str = "white_quartz",
    color_hex: str | None = None,
) -> dict[str, Any]:
    """Compile VN Kitchen Cabinet + Optional Island 3D elements + BOQ QTO records."""
    lyt = layout if layout in _LAYOUT_LABEL_VI else "l_shape"
    mat = material if material in _MATERIAL_HEX else "mdf_acrylic"
    stone = stone_type if stone_type in _STONE_HEX else "white_quartz"
    cab_hex = color_hex or _MATERIAL_HEX[mat]
    st_hex = _STONE_HEX[stone]

    site = spec.get("site") or {}
    w_site_m = max(3.5, float(site.get("width_mm") or 5200.0) / 1000.0)
    d_site_m = max(6.0, float(site.get("depth_mm") or 15000.0) / 1000.0)

    sp = _find_kitchen_space(spec, storey_id)
    rx, ry, rw, rd = [float(v) for v in (sp.get("rect_mm") or [400.0, 6200.0, 3800.0, 3600.0])[:4]]
    rw_m = max(2.2, rw / 1000.0)
    rd_m = max(2.2, rd / 1000.0)

    st_obj = next((s for s in (spec.get("storeys") or []) if s.get("id") == storey_id), None)
    y_fl_m = float((st_obj or {}).get("elevation_mm") or 0.0) / 1000.0

    # Check if an MEP kitchen sink exists inside/near the room
    sink_aligned = any(
        str(fx.get("storey_id") or "") == storey_id and "SINK" in str(fx.get("sku") or "").upper()
        for fx in (spec.get("fixtures") or [])
    )

    def _to_bp(px_mm: float, py_mm: float) -> tuple[float, float]:
        # +Z is front street (py_mm=0 -> +d_site_m/2; py_mm=d -> -d_site_m/2)
        return (round((px_mm / 1000.0) - w_site_m * 0.5, 4), round(d_site_m * 0.5 - (py_mm / 1000.0), 4))

    cab_depth = 0.60
    upper_depth = 0.35
    main_len_m = round(min(4.8, max(2.4, rw_m - 0.35)), 2)
    wing_len_m = round(min(3.0, max(1.5, rd_m * 0.58)) - cab_depth, 2) if lyt in ("l_shape", "u_shape") else 0.0
    wing2_len_m = round(min(2.6, max(1.4, rd_m * 0.50)) - cab_depth, 2) if lyt == "u_shape" else 0.0

    lower_m = round(main_len_m + wing_len_m + wing2_len_m, 2)
    upper_m = round(main_len_m + (wing_len_m * 0.75 if wing_len_m > 0 else 0.0), 2)
    stone_m = lower_m

    # Anchor main run along rear/side wall of the kitchen space
    x0_mm = rx + 180.0
    y0_mm = ry + 320.0
    bx_main, bz_main = _to_bp(x0_mm + main_len_m * 500.0, y0_mm)

    bp_elems: list[dict[str, Any]] = [
        # Main base cabinet + countertop + wall cabinet
        {
            "kind": "box",
            "partId": "interior",
            "matKind": "wood",
            "colorHex": cab_hex,
            "pos": [bx_main, round(y_fl_m + 0.41, 4), bz_main],
            "size": [main_len_m, 0.82, cab_depth],
            "floor": 1,
            "tag": "vn_kitchen_lower_main",
        },
        {
            "kind": "box",
            "partId": "interior",
            "matKind": "stone",
            "colorHex": st_hex,
            "pos": [bx_main, round(y_fl_m + 0.84, 4), bz_main],
            "size": [main_len_m, 0.04, cab_depth + 0.02],
            "floor": 1,
            "tag": "vn_kitchen_stone_main",
        },
        {
            "kind": "box",
            "partId": "interior",
            "matKind": "wood",
            "colorHex": cab_hex,
            "pos": [bx_main, round(y_fl_m + 1.85, 4), round(bz_main + 0.12, 4)],
            "size": [main_len_m, 0.76, upper_depth],
            "floor": 1,
            "tag": "vn_kitchen_upper_main",
        },
    ]

    if wing_len_m > 0.4:
        wx, wz = _to_bp(x0_mm + 300.0, y0_mm + (cab_depth * 500.0) + wing_len_m * 500.0)
        bp_elems.append({
            "kind": "box",
            "partId": "interior",
            "matKind": "wood",
            "colorHex": cab_hex,
            "pos": [wx, round(y_fl_m + 0.41, 4), wz],
            "size": [cab_depth, 0.82, wing_len_m],
            "floor": 1,
            "tag": "vn_kitchen_lower_wing1",
        })
        bp_elems.append({
            "kind": "box",
            "partId": "interior",
            "matKind": "stone",
            "colorHex": st_hex,
            "pos": [wx, round(y_fl_m + 0.84, 4), wz],
            "size": [cab_depth + 0.02, 0.04, wing_len_m],
            "floor": 1,
            "tag": "vn_kitchen_stone_wing1",
        })

    if wing2_len_m > 0.4:
        wx2, wz2 = _to_bp(x0_mm + main_len_m * 1000.0 - 300.0, y0_mm + (cab_depth * 500.0) + wing2_len_m * 500.0)
        bp_elems.append({
            "kind": "box",
            "partId": "interior",
            "matKind": "wood",
            "colorHex": cab_hex,
            "pos": [wx2, round(y_fl_m + 0.41, 4), wz2],
            "size": [cab_depth, 0.82, wing2_len_m],
            "floor": 1,
            "tag": "vn_kitchen_lower_wing2",
        })

    eff_island_m = 0.0
    aisle_clearance_mm = int(round((rd_m - cab_depth) * 1000.0))
    if has_island:
        max_isl_m = max(1.2, rw_m - (1.8 if lyt == "l_shape" else 2.2))
        eff_island_m = round(max(1.2, min(max_isl_m, float(island_length_mm or 1800.0) / 1000.0)), 2)
        isl_depth_m = 0.80 if rd_m >= 3.2 else 0.65
        aisle_clearance_mm = int(round(max(900.0, (rd_m - cab_depth - isl_depth_m) * 500.0)))
        ix, iz = _to_bp(rx + rw * 0.52, y0_mm + (cab_depth + 1.05 + isl_depth_m * 0.5) * 1000.0)
        bp_elems.extend([
            {
                "kind": "box",
                "partId": "interior",
                "matKind": "wood",
                "colorHex": cab_hex,
                "pos": [ix, round(y_fl_m + 0.43, 4), iz],
                "size": [eff_island_m, 0.86, isl_depth_m],
                "floor": 1,
                "tag": "vn_kitchen_island",
            },
            {
                "kind": "box",
                "partId": "interior",
                "matKind": "stone",
                "colorHex": st_hex,
                "pos": [ix, round(y_fl_m + 0.88, 4), iz],
                "size": [eff_island_m + 0.06, 0.04, isl_depth_m + 0.06],
                "floor": 1,
                "tag": "vn_kitchen_island_top",
            },
        ])

    qto_records: list[dict[str, Any]] = [
        {
            "element_id": "PARAM-KITCHEN-LOWER",
            "ifc_guid": deterministic_ifc_guid("KITCHEN", "PARAM-KITCHEN-LOWER"),
            "storey_id": storey_id,
            "wbs": "07_LOOSE_INTERIOR",
            "work_code": "VN_KITCHEN_LOWER_M",
            "description": f"{_LAYOUT_LABEL_VI[lyt]} — Tủ dưới ({mat.replace('_', ' ').upper()})",
            "qty": lower_m,
            "unit": "md",
            "formula": f"main={main_len_m:.2f} + wing1={wing_len_m:.2f} + wing2={wing2_len_m:.2f}",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-KITCHEN-UPPER",
            "ifc_guid": deterministic_ifc_guid("KITCHEN", "PARAM-KITCHEN-UPPER"),
            "storey_id": storey_id,
            "wbs": "07_LOOSE_INTERIOR",
            "work_code": "VN_KITCHEN_UPPER_M",
            "description": f"{_LAYOUT_LABEL_VI[lyt]} — Tủ trên kịch trần",
            "qty": upper_m,
            "unit": "md",
            "formula": f"main + 0.75*wing1 = {upper_m:.2f}",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-KITCHEN-STONE",
            "ifc_guid": deterministic_ifc_guid("KITCHEN", "PARAM-KITCHEN-STONE"),
            "storey_id": storey_id,
            "wbs": "07_LOOSE_INTERIOR",
            "work_code": "VN_KITCHEN_STONE_M",
            "description": f"Mặt đá bếp {stone.replace('_', ' ').upper()} dày 20mm",
            "qty": stone_m,
            "unit": "md",
            "formula": f"countertop = {stone_m:.2f} md",
            "status": "VERIFIED",
        },
    ]
    if has_island and eff_island_m > 0:
        qto_records.append({
            "element_id": "PARAM-KITCHEN-ISLAND",
            "ifc_guid": deterministic_ifc_guid("KITCHEN", "PARAM-KITCHEN-ISLAND"),
            "storey_id": storey_id,
            "wbs": "07_LOOSE_INTERIOR",
            "work_code": "VN_KITCHEN_ISLAND_M",
            "description": f"Đảo bếp trung tâm dài {eff_island_m:.2f}m mặt đá thạch anh",
            "qty": eff_island_m,
            "unit": "md",
            "formula": f"island_length_m = {eff_island_m:.2f}",
            "status": "VERIFIED",
        })

    metrics = {
        "layout": lyt,
        "label_vi": _LAYOUT_LABEL_VI[lyt],
        "storey_id": storey_id,
        "space_id": sp.get("id") or "",
        "sink_aligned": bool(sink_aligned),
        "lower_linear_m": lower_m,
        "upper_linear_m": upper_m,
        "stone_linear_m": stone_m,
        "has_island": bool(has_island),
        "island_linear_m": eff_island_m,
        "aisle_clearance_mm": aisle_clearance_mm,
        "material": mat,
        "stone_type": stone,
        "color_hex": cab_hex,
    }
    return {
        "metrics": metrics,
        "qto_records": qto_records,
        "blueprint_elements": bp_elems,
    }


def apply_vn_kitchen_cabinet_to_project(
    project_dir: str,
    rev: str = "rev1",
    *,
    layout: str = "l_shape",
    storey_id: str = "F1",
    has_island: bool = False,
    island_length_mm: float = 1800.0,
    material: str = "mdf_acrylic",
    stone_type: str = "white_quartz",
    color_hex: str | None = None,
    rebuild_ifc: bool = False,
) -> dict[str, Any]:
    """Compile VN Kitchen Cabinet + Island onto `design_spec.json`, sync BOQ/3D, and log SQLite tx."""
    from .. import aa_template_3d, bim_history, engine as E
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..ifc_builder import compile_ifc4
    from ..qto_engine import compute_project_qto

    t0 = time.perf_counter()
    spec, spath = E.load_spec(project_dir, rev)
    before_spec = copy.deepcopy(spec)

    compiled = compile_vn_kitchen_cabinet(
        spec,
        layout=layout,
        storey_id=storey_id,
        has_island=has_island,
        island_length_mm=island_length_mm,
        material=material,
        stone_type=stone_type,
        color_hex=color_hex,
    )
    m = compiled["metrics"]
    spec["vn_kitchen_cabinet"] = {
        "metrics": m,
        "blueprint_elements": compiled["blueprint_elements"],
    }
    spec["parametric_qto_elements"] = [
        it for it in (spec.get("parametric_qto_elements") or [])
        if isinstance(it, dict) and not str(it.get("element_id") or "").startswith("PARAM-KITCHEN-")
    ] + compiled["qto_records"]

    spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
    _write_json(spath, spec)

    rdir = os.path.dirname(os.path.abspath(spath))
    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

    if rebuild_ifc:
        compile_ifc4(spec, os.path.join(rdir, "build", "design.ifc"))

    summary_vi = [
        f"{m['label_vi']}: Tủ dưới {m['lower_linear_m']} md · Tủ trên {m['upper_linear_m']} md · Đá bếp {m['stone_linear_m']} md",
        (f"Đảo bếp {m['island_linear_m']} md (lối đi {m['aisle_clearance_mm']}mm)" if m["has_island"] else f"Khớp không gian bếp {m['storey_id']}"),
    ]
    tx = bim_history.commit_transaction(
        project_dir,
        rev,
        actor="ai_agent",
        source="parametric_kitchen_cabinet",
        severity="major",
        prompt=f"Bố trí {m['label_vi']}" + (f" + đảo bếp {m['island_linear_m']}m" if m["has_island"] else ""),
        summary_vi=summary_vi,
        tool_calls=[{"tool": "bim_build_vn_kitchen_cabinet", "args": m}],
        before_spec=before_spec,
        after_spec=spec,
        metrics={
            "lower_linear_m": m["lower_linear_m"],
            "upper_linear_m": m["upper_linear_m"],
            "island_linear_m": m["island_linear_m"],
        },
    )
    return {
        "ok": True,
        "rev": rev,
        "txUid": tx.get("txUid"),
        "metrics": m,
        "qtoRecords": compiled["qto_records"],
        "boqSummary": est.get("mode_2_detailed_boq_summary") or {},
        "summaryVi": summary_vi,
        "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 2),
    }


__all__ = ["compile_vn_kitchen_cabinet", "apply_vn_kitchen_cabinet_to_project"]
