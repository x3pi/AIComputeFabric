"""Parametric Agent-First Vietnamese Gate & Perimeter Fence Kit (`vn_gate_fence`).

Compiles sized 2/4-leaf main gate (CNC steel or cast aluminum), gate pillars, optional
pedestrian side gate & rain canopy, and front/perimeter fence into `blueprint_3d`,
exact QTO/BOQ (`VN_GATE_*`, `VN_FENCE_WALL_M`, `VN_GATE_PILLAR_PC`), and undoable SQLite tx.
"""
from __future__ import annotations

import copy
import math
import os
import time
from typing import Any

from ..spec_schema import deterministic_ifc_guid


_GATE_STYLES: dict[str, dict[str, Any]] = {
    "cnc_steel": {
        "label_vi": "Cổng sắt hộp cắt CNC sơn tĩnh điện",
        "work_code": "VN_GATE_CNC_M2",
        "mat_kind": "frame",
        "default_hex": "#1E293B",
    },
    "alu_cast": {
        "label_vi": "Cổng nhôm đúc mỹ thuật",
        "work_code": "VN_GATE_ALU_CAST_M2",
        "mat_kind": "frame",
        "default_hex": "#8B6914",
    },
    "wood_slat": {
        "label_vi": "Cổng nan gỗ nhựa ngoài trời khung thép",
        "work_code": "VN_GATE_CNC_M2",
        "mat_kind": "wood",
        "default_hex": "#9A5B2C",
    },
}

_FENCE_STYLES: dict[str, str] = {
    "brick_iron": "Tường rào xây gạch kết hợp song sắt",
    "brick_wood_slat": "Tường rào gạch ốp đá kết hợp lam gỗ nhựa",
    "solid_concrete": "Tường rào kín BTCT + gạch trang trí",
}


def compile_vn_gate_fence(
    spec: dict[str, Any],
    *,
    gate_style: str = "cnc_steel",
    leaves: int = 4,
    gate_width_mm: float | None = None,
    gate_height_mm: float = 2400.0,
    fence_style: str = "brick_wood_slat",
    fence_height_mm: float = 2200.0,
    has_canopy: bool = False,
    has_side_gate: bool = True,
    color_hex: str | None = None,
) -> dict[str, Any]:
    """Deterministically compile VN Gate & Fence 3D elements + BOQ QTO records."""
    style = gate_style if gate_style in _GATE_STYLES else "cnc_steel"
    cfg = _GATE_STYLES[style]
    f_style = fence_style if fence_style in _FENCE_STYLES else "brick_wood_slat"
    n_leaves = 2 if int(leaves or 4) <= 2 else 4
    gate_hex = color_hex or cfg["default_hex"]

    site = spec.get("site") or {}
    bp = spec.get("blueprint_3d") or {}
    w_site_m = max(3.5, float(site.get("width_mm") or 5200.0) / 1000.0)
    d_site_m = max(6.0, float(site.get("depth_mm") or 15000.0) / 1000.0)
    front_sb_m = float(site.get("front_setback_mm") or 0.0) / 1000.0
    d_bldg_m = float(bp.get("depth") or max(5.5, d_site_m - front_sb_m))

    # Place gate line right at front lot edge (+Z axis is street edge)
    z_front_m = max(d_bldg_m * 0.5 + max(0.8, front_sb_m * 0.85), d_site_m * 0.5)
    max_gate_m = max(2.2, w_site_m - 1.0)
    eff_gate_w_m = (
        max(2.0, min(max_gate_m, float(gate_width_mm) / 1000.0))
        if gate_width_mm
        else round(max(2.4, min(max_gate_m, w_site_m * 0.58)), 2)
    )
    eff_gate_h_m = max(1.8, min(3.2, float(gate_height_mm or 2400.0) / 1000.0))
    eff_fence_h_m = max(1.4, min(2.8, float(fence_height_mm or 2200.0) / 1000.0))

    pillar_w_m = 0.40
    side_w_m = 0.90 if (has_side_gate and (w_site_m - eff_gate_w_m - 2.0 * pillar_w_m) >= 1.1) else 0.0
    rem_front_fence_m = max(0.0, w_site_m - eff_gate_w_m - 2.0 * pillar_w_m - side_w_m)
    # Front return wing fences along side setbacks if front setback > 1.0m
    side_return_m = max(0.0, front_sb_m) * 2.0 if front_sb_m >= 1.0 else 0.0
    total_fence_m = round(max(0.8, rem_front_fence_m + side_return_m), 2)

    gate_area_m2 = round((eff_gate_w_m + side_w_m) * eff_gate_h_m, 2)
    pillar_count = 3 if side_w_m > 0 else 2
    canopy_area_m2 = round((eff_gate_w_m + 2.0 * pillar_w_m + 0.4) * 1.1, 2) if has_canopy else 0.0

    bp_elems: list[dict[str, Any]] = []
    # Center gate group around x = 0 (shifted slightly left if side gate exists)
    x_gate_center = -side_w_m * 0.45 if side_w_m > 0 else 0.0
    x_left_pil = x_gate_center - eff_gate_w_m * 0.5 - pillar_w_m * 0.5
    x_right_pil = x_gate_center + eff_gate_w_m * 0.5 + pillar_w_m * 0.5

    pil_xs = [x_left_pil, x_right_pil]
    if side_w_m > 0:
        pil_xs.append(min(w_site_m * 0.5 - pillar_w_m * 0.5, x_right_pil + side_w_m + pillar_w_m))

    for px in pil_xs:
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": "wall",
            "colorHex": "#CBD5E1",
            "pos": [round(px, 4), round((eff_gate_h_m + 0.25) * 0.5, 4), round(z_front_m, 4)],
            "size": [pillar_w_m, round(eff_gate_h_m + 0.25, 4), pillar_w_m],
            "floor": 0,
            "tag": "vn_gate_fence_pillar",
        })

    # Gate leaves
    leaf_w = (eff_gate_w_m - 0.04 * (n_leaves - 1)) / n_leaves
    for li in range(n_leaves):
        lx = (x_gate_center - eff_gate_w_m * 0.5) + leaf_w * (li + 0.5) + 0.04 * li
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": cfg["mat_kind"],
            "colorHex": gate_hex,
            "pos": [round(lx, 4), round(eff_gate_h_m * 0.5 + 0.06, 4), round(z_front_m, 4)],
            "size": [round(max(0.35, leaf_w), 4), round(eff_gate_h_m - 0.06, 4), 0.06],
            "floor": 0,
            "tag": "vn_gate_fence_leaf",
        })

    if side_w_m > 0:
        sx = x_right_pil + pillar_w_m * 0.5 + side_w_m * 0.5
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": cfg["mat_kind"],
            "colorHex": gate_hex,
            "pos": [round(sx, 4), round(eff_gate_h_m * 0.5 + 0.06, 4), round(z_front_m, 4)],
            "size": [round(side_w_m - 0.06, 4), round(eff_gate_h_m - 0.06, 4), 0.05],
            "floor": 0,
            "tag": "vn_gate_fence_side",
        })

    # Front remaining fence segments
    left_span = max(0.0, (x_left_pil - pillar_w_m * 0.5) - (-w_site_m * 0.5))
    if left_span > 0.25:
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": "wall",
            "colorHex": "#E2E8F0",
            "pos": [round(-w_site_m * 0.5 + left_span * 0.5, 4), round(eff_fence_h_m * 0.5, 4), round(z_front_m, 4)],
            "size": [round(left_span, 4), round(eff_fence_h_m, 4), 0.22],
            "floor": 0,
            "tag": "vn_gate_fence_wall",
        })
    last_pil_right = max(pil_xs) + pillar_w_m * 0.5
    right_span = max(0.0, (w_site_m * 0.5) - last_pil_right)
    if right_span > 0.25:
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": "wall",
            "colorHex": "#E2E8F0",
            "pos": [round(last_pil_right + right_span * 0.5, 4), round(eff_fence_h_m * 0.5, 4), round(z_front_m, 4)],
            "size": [round(right_span, 4), round(eff_fence_h_m, 4), 0.22],
            "floor": 0,
            "tag": "vn_gate_fence_wall",
        })

    if has_canopy:
        bp_elems.append({
            "kind": "box",
            "partId": "gateFence",
            "matKind": "roof",
            "colorHex": "#334155",
            "pos": [round(x_gate_center, 4), round(eff_gate_h_m + 0.34, 4), round(z_front_m, 4)],
            "size": [round(eff_gate_w_m + 2.0 * pillar_w_m + 0.4, 4), 0.16, 1.1],
            "floor": 0,
            "tag": "vn_gate_fence_canopy",
        })

    qto_records: list[dict[str, Any]] = [
        {
            "element_id": "PARAM-GATE-MAIN",
            "ifc_guid": deterministic_ifc_guid("GATE", "PARAM-GATE-MAIN"),
            "storey_id": "SITE",
            "wbs": "08_LANDSCAPE_AND_SITEWORKS",
            "work_code": cfg["work_code"],
            "description": f"{cfg['label_vi']} {n_leaves} cánh ({eff_gate_w_m:.2f}×{eff_gate_h_m:.2f}m" + (" + cửa phụ)" if side_w_m > 0 else ")"),
            "qty": gate_area_m2,
            "unit": "m2",
            "formula": f"({eff_gate_w_m:.2f} + {side_w_m:.2f}) * {eff_gate_h_m:.2f}",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-GATE-PILLARS",
            "ifc_guid": deterministic_ifc_guid("GATE", "PARAM-GATE-PILLARS"),
            "storey_id": "SITE",
            "wbs": "08_LANDSCAPE_AND_SITEWORKS",
            "work_code": "VN_GATE_PILLAR_PC",
            "description": f"Trụ cổng BTCT 400x400mm ốp đá & đèn trụ cổng ({pillar_count} trụ)",
            "qty": pillar_count,
            "unit": "trụ",
            "formula": "exact_pillar_count",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-FENCE-WALL",
            "ifc_guid": deterministic_ifc_guid("GATE", "PARAM-FENCE-WALL"),
            "storey_id": "SITE",
            "wbs": "08_LANDSCAPE_AND_SITEWORKS",
            "work_code": "VN_FENCE_WALL_M",
            "description": f"{_FENCE_STYLES[f_style]} cao {eff_fence_h_m:.2f}m",
            "qty": total_fence_m,
            "unit": "md",
            "formula": f"front_fence + side_return = {total_fence_m:.2f} md",
            "status": "VERIFIED",
        },
    ]
    if has_canopy and canopy_area_m2 > 0:
        qto_records.append({
            "element_id": "PARAM-GATE-CANOPY",
            "ifc_guid": deterministic_ifc_guid("GATE", "PARAM-GATE-CANOPY"),
            "storey_id": "SITE",
            "wbs": "08_LANDSCAPE_AND_SITEWORKS",
            "work_code": "VN_GATE_CANOPY_M2",
            "description": f"Mái sảnh che cổng ({canopy_area_m2} m²)",
            "qty": canopy_area_m2,
            "unit": "m2",
            "formula": f"({eff_gate_w_m + 0.8:.2f} * 1.10)",
            "status": "VERIFIED",
        })

    metrics = {
        "gate_style": style,
        "label_vi": cfg["label_vi"],
        "leaves": n_leaves,
        "gate_width_m": round(eff_gate_w_m, 2),
        "gate_height_m": round(eff_gate_h_m, 2),
        "has_side_gate": bool(side_w_m > 0),
        "has_canopy": bool(has_canopy),
        "gate_area_m2": gate_area_m2,
        "pillar_count": pillar_count,
        "fence_style": f_style,
        "fence_linear_m": total_fence_m,
        "color_hex": gate_hex,
    }
    return {
        "metrics": metrics,
        "qto_records": qto_records,
        "blueprint_elements": bp_elems,
    }


def apply_vn_gate_fence_to_project(
    project_dir: str,
    rev: str = "rev1",
    *,
    gate_style: str = "cnc_steel",
    leaves: int = 4,
    gate_width_mm: float | None = None,
    gate_height_mm: float = 2400.0,
    fence_style: str = "brick_wood_slat",
    fence_height_mm: float = 2200.0,
    has_canopy: bool = False,
    has_side_gate: bool = True,
    color_hex: str | None = None,
    rebuild_ifc: bool = False,
) -> dict[str, Any]:
    """Compile VN Gate & Fence onto `design_spec.json`, sync BOQ/3D, and log undoable SQLite tx."""
    from .. import aa_template_3d, bim_history, engine as E
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..ifc_builder import compile_ifc4
    from ..qto_engine import compute_project_qto

    t0 = time.perf_counter()
    spec, spath = E.load_spec(project_dir, rev)
    before_spec = copy.deepcopy(spec)

    compiled = compile_vn_gate_fence(
        spec,
        gate_style=gate_style,
        leaves=leaves,
        gate_width_mm=gate_width_mm,
        gate_height_mm=gate_height_mm,
        fence_style=fence_style,
        fence_height_mm=fence_height_mm,
        has_canopy=has_canopy,
        has_side_gate=has_side_gate,
        color_hex=color_hex,
    )
    m = compiled["metrics"]
    spec["vn_gate_fence"] = {
        "metrics": m,
        "blueprint_elements": compiled["blueprint_elements"],
    }

    # Anti-double-counting: replace any previous PARAM-GATE-*/PARAM-FENCE-* and avoid duplicate estate landscape gate/fence
    spec["parametric_qto_elements"] = [
        it for it in (spec.get("parametric_qto_elements") or [])
        if isinstance(it, dict) and not str(it.get("element_id") or "").startswith(("PARAM-GATE-", "PARAM-FENCE-"))
    ] + compiled["qto_records"]
    if spec.get("landscape_elements"):
        spec["landscape_elements"] = [
            ls for ls in spec["landscape_elements"]
            if str(ls.get("work_code") or "") not in ("LANDSCAPE_MAIN_GATE_SET", "LANDSCAPE_FENCE_PERIM_M")
        ]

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
        f"{m['label_vi']} {m['leaves']} cánh ({m['gate_width_m']}×{m['gate_height_m']}m = {m['gate_area_m2']} m²)",
        f"{m['pillar_count']} trụ cổng BTCT · Hàng rào {m['fence_linear_m']} md" + (" · Có mái sảnh cổng" if m["has_canopy"] else ""),
    ]
    tx = bim_history.commit_transaction(
        project_dir,
        rev,
        actor="ai_agent",
        source="parametric_gate_fence",
        severity="major",
        prompt=f"Dựng cổng & hàng rào tham số ({m['label_vi']}, {m['leaves']} cánh)",
        summary_vi=summary_vi,
        tool_calls=[{"tool": "bim_build_vn_gate_fence", "args": m}],
        before_spec=before_spec,
        after_spec=spec,
        metrics={
            "gate_area_m2": m["gate_area_m2"],
            "fence_linear_m": m["fence_linear_m"],
            "pillar_count": m["pillar_count"],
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


__all__ = ["compile_vn_gate_fence", "apply_vn_gate_fence_to_project"]
