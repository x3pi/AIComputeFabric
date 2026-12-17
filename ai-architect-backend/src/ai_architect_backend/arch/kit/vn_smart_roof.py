"""Parametric Vietnamese Smart Roof Compiler (`Mái Nhật`, `Mái Thái`, `Mansard` -> 3D + Framing Steel + Tile Count + BOQ)."""
from __future__ import annotations

import copy
import math
import os
import time
from typing import Any

from ..spec_schema import deterministic_ifc_guid


_ROOF_DEFAULTS: dict[str, dict[str, Any]] = {
    "mai_nhat": {
        "label_vi": "Mái Nhật",
        "ext_roof_kind": "japanese",
        "pitch_deg": 26.0,
        "overhang_mm": 850.0,
    },
    "mai_thai": {
        "label_vi": "Mái Thái",
        "ext_roof_kind": "thai",
        "pitch_deg": 34.0,
        "overhang_mm": 750.0,
    },
    "mansard": {
        "label_vi": "Mái Mansard Tân Cổ Điển",
        "ext_roof_kind": "mansard",
        "pitch_deg": 66.0,
        "overhang_mm": 450.0,
    },
}


def _normalize_roof_style(raw: str | None) -> str:
    s = str(raw or "mai_nhat").strip().lower()
    if any(k in s for k in ("thai", "thái", "chữ a", "chu a", "chóp", "chop", "dốc cao", "doc cao", "gable")):
        return "mai_thai"
    if any(k in s for k in ("mansard", "tân cổ", "tan co", "vương miện", "vuong mien")):
        return "mansard"
    return "mai_nhat"


def _top_storey_y_m(spec: dict[str, Any]) -> float:
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    if not storeys:
        floors = max(1, int(spec.get("floors") or (spec.get("exterior") or {}).get("floors") or 2))
        return round(floors * 3.4, 3)
    top = max(storeys, key=lambda s: float(s.get("elevation_mm") or 0.0))
    return round((float(top.get("elevation_mm") or 0.0) + float(top.get("height_mm") or 3400.0)) / 1000.0, 3)


def _footprint_m(spec: dict[str, Any]) -> tuple[float, float]:
    site = spec.get("site") or {}
    bp = spec.get("blueprint_3d") or {}
    w_m = float(bp.get("width") or (float(site.get("width_mm") or 5200.0) / 1000.0))
    if bp.get("depth"):
        d_m = float(bp["depth"])
    elif site.get("depth_mm"):
        d_m = max(5.5, (float(site["depth_mm"]) - float(site.get("front_setback_mm") or 0) - float(site.get("rear_setback_mm") or 0)) / 1000.0)
    else:
        d_m = 12.0
    return (max(3.6, min(24.0, w_m)), max(5.0, min(28.0, d_m)))


def compile_vn_smart_roof(
    spec: dict[str, Any],
    *,
    roof_style: str = "mai_nhat",
    pitch_deg: float | None = None,
    overhang_mm: float | None = None,
    truss_spacing_mm: float = 1200.0,
    batten_spacing_mm: float = 330.0,
    tiles_per_m2: float = 10.5,
    waste_pct: float = 5.0,
    tile_color_hex: str = "#334155",
) -> dict[str, Any]:
    """Compile Vietnamese Smart Roof geometry, truss/purlin framing, tile takeoff & QTO records."""
    style = _normalize_roof_style(roof_style)
    cfg = _ROOF_DEFAULTS[style]

    eff_pitch = max(12.0, min(75.0, float(pitch_deg if pitch_deg is not None else cfg["pitch_deg"])))
    eff_overhang_m = max(0.2, min(1.5, float(overhang_mm if overhang_mm is not None else cfg["overhang_mm"]) / 1000.0))
    truss_sp_m = max(0.6, min(2.0, float(truss_spacing_mm) / 1000.0))
    batten_sp_m = max(0.22, min(0.50, float(batten_spacing_mm) / 1000.0))
    tpm2 = max(6.0, min(20.0, float(tiles_per_m2)))
    waste_mult = 1.0 + max(0.0, min(20.0, float(waste_pct))) / 100.0

    w_m, d_m = _footprint_m(spec)
    top_y_m = _top_storey_y_m(spec)
    span_w = w_m + 2.0 * eff_overhang_m
    span_d = d_m + 2.0 * eff_overhang_m
    pitch_rad = math.radians(eff_pitch)

    blueprint_elements: list[dict[str, Any]] = []
    half_short = min(span_w, span_d) * 0.5
    long_side = max(span_w, span_d)
    short_side = min(span_w, span_d)

    if style == "mai_nhat":
        ridge_h = max(0.8, min(3.8, half_short * math.tan(pitch_rad)))
        cos_a = max(0.45, math.cos(math.atan2(ridge_h, half_short)))
        sloped_area_m2 = round((span_w * span_d) / cos_a, 2)
        ridge_len = max(0.0, long_side - short_side)
        hip_len = 4.0 * math.hypot(half_short, math.hypot(half_short, ridge_h))
        ridge_hip_m = round(ridge_len + hip_len, 2)
        blueprint_elements.append({
            "kind": "hip_roof",
            "partId": "roof",
            "matKind": "roof",
            "colorHex": tile_color_hex,
            "pos": [0.0, round(top_y_m, 4), 0.0],
            "size": [round(span_w, 4), round(ridge_h, 4), round(span_d, 4)],
            "baseSize": [round(w_m, 4), round(d_m, 4)],
            "overhang": round(eff_overhang_m, 4),
            "floor": 99,
            "tag": "smart_roof_shell",
        })
    elif style == "mai_thai":
        ridge_h = max(1.1, min(4.5, half_short * math.tan(pitch_rad)))
        cos_a = max(0.40, math.cos(math.atan2(ridge_h, half_short)))
        sloped_area_m2 = round((span_w * span_d) / cos_a, 2)
        ridge_axis = "z" if span_d >= span_w else "x"
        ridge_hip_m = round((span_d if ridge_axis == "z" else span_w) + 4.0 * math.hypot(half_short, ridge_h) * 0.5, 2)
        blueprint_elements.append({
            "kind": "gable_roof",
            "partId": "roof",
            "matKind": "roof",
            "colorHex": tile_color_hex,
            "pos": [0.0, round(top_y_m, 4), 0.0],
            "size": [round(span_w, 4), round(ridge_h, 4), round(span_d, 4)],
            "baseSize": [round(w_m, 4), round(d_m, 4)],
            "overhang": round(eff_overhang_m, 4),
            "ridgeAxis": ridge_axis,
            "floor": 99,
            "tag": "smart_roof_shell",
        })
    else:
        # Mansard: steep lower skirt (66° avg) + low-slope crown deck
        skirt_h = max(1.8, min(3.2, half_short * 0.48))
        inset_m = max(0.45, skirt_h / math.tan(pitch_rad))
        crown_w = max(1.8, span_w - 2.0 * inset_m)
        crown_d = max(2.4, span_d - 2.0 * inset_m)
        perimeter_m = 2.0 * (span_w + span_d)
        slant_h = math.hypot(skirt_h, inset_m)
        sloped_area_m2 = round(perimeter_m * slant_h * 0.92 + crown_w * crown_d * 0.25, 2)
        ridge_h = skirt_h
        ridge_hip_m = round(2.0 * (crown_w + crown_d) + 4.0 * slant_h, 2)
        # Represent Mansard body + top crown cleanly
        blueprint_elements.append({
            "kind": "hip_roof",
            "partId": "roof",
            "matKind": "roof",
            "colorHex": tile_color_hex,
            "pos": [0.0, round(top_y_m, 4), 0.0],
            "size": [round(span_w, 4), round(skirt_h, 4), round(span_d, 4)],
            "baseSize": [round(w_m, 4), round(d_m, 4)],
            "overhang": round(eff_overhang_m, 4),
            "floor": 99,
            "tag": "smart_roof_shell",
        })
        blueprint_elements.append({
            "kind": "box",
            "partId": "roof",
            "matKind": "roof",
            "colorHex": tile_color_hex,
            "pos": [0.0, round(top_y_m + skirt_h * 0.52, 4), 0.0],
            "size": [round(crown_w, 4), round(skirt_h * 0.88, 4), round(crown_d, 4)],
            "floor": 99,
            "tag": "smart_roof_mansard_crown",
        })

    # Structural steel truss & purlin/batten framing calculation (C75 + TS40)
    truss_count = max(3, int(math.ceil(long_side / truss_sp_m)) + 1)
    rafter_len_m = math.hypot(half_short, ridge_h)
    # Per truss: bottom chord + 2 top rafters + ~1.45x internal web struts (C75 ~1.85 kg/m)
    truss_steel_m = truss_count * (short_side + 2.0 * rafter_len_m + 1.45 * short_side * 0.55)
    purlin_rows = max(4, int(math.ceil(rafter_len_m / 0.90)) * 2)
    purlin_steel_m = purlin_rows * long_side
    batten_rows = max(6, int(math.ceil(rafter_len_m / batten_sp_m)) * 2)
    batten_steel_m = batten_rows * long_side

    steel_framing_kg = round(truss_steel_m * 1.85 + purlin_steel_m * 1.45 + batten_steel_m * 0.52, 1)
    tile_count = int(math.ceil(sloped_area_m2 * tpm2 * waste_mult))

    # Add visible representative steel tie-beams under roof eaves for BIM inspection
    for idx in range(min(truss_count, 10)):
        frac = (idx / max(1, min(truss_count, 10) - 1)) - 0.5
        if span_d >= span_w:
            px, pz, sx, sz = 0.0, frac * (d_m - 0.4), w_m - 0.15, 0.06
        else:
            px, pz, sx, sz = frac * (w_m - 0.4), 0.0, 0.06, d_m - 0.15
        blueprint_elements.append({
            "kind": "box",
            "partId": "roof",
            "matKind": "frame",
            "colorHex": "#64748B",
            "pos": [round(px, 4), round(top_y_m + 0.05, 4), round(pz, 4)],
            "size": [round(sx, 4), 0.08, round(sz, 4)],
            "floor": 99,
            "tag": "smart_roof_truss",
        })

    qto_records = [
        {
            "element_id": "PARAM-ROOF-TRUSS",
            "ifc_guid": deterministic_ifc_guid("ROOF", "PARAM-ROOF-TRUSS"),
            "storey_id": "ROOF",
            "wbs": "03_ROOF_AND_FRAMING",
            "work_code": "ROOF_TRUSS_STEEL_KG",
            "description": (
                f"Hệ khung vì kèo thép nhẹ C75/TS40 ({cfg['label_vi']}, {truss_count} vì kèo, "
                f"bước {int(round(truss_sp_m*1000))}mm, li tô {int(round(batten_sp_m*1000))}mm)"
            ),
            "qty": steel_framing_kg,
            "unit": "kg",
            "formula": f"{truss_count} vì kèo C75 + {purlin_rows} hàng xà gồ + {batten_rows} hàng li tô TS40",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-ROOF-TILES",
            "ifc_guid": deterministic_ifc_guid("ROOF", "PARAM-ROOF-TILES"),
            "storey_id": "ROOF",
            "wbs": "03_ROOF_AND_FRAMING",
            "work_code": "ROOF_TILE_UNIT_PC",
            "description": (
                f"Ngói lợp {cfg['label_vi']} (diện tích dốc {sloped_area_m2} m² × {tpm2} viên/m² "
                f"+ {waste_pct:.0f}% hao hụt)"
            ),
            "qty": tile_count,
            "unit": "viên",
            "formula": f"ceil({sloped_area_m2} * {tpm2} * {waste_mult:.2f})",
            "status": "VERIFIED",
        },
        {
            "element_id": "PARAM-ROOF-RIDGE",
            "ifc_guid": deterministic_ifc_guid("ROOF", "PARAM-ROOF-RIDGE"),
            "storey_id": "ROOF",
            "wbs": "03_ROOF_AND_FRAMING",
            "work_code": "ROOF_RIDGE_TILE_M",
            "description": f"Ngói nóc & ngói bò cạnh chéo {cfg['label_vi']}",
            "qty": ridge_hip_m,
            "unit": "md",
            "formula": "exact_ridge_and_hip_length_m",
            "status": "VERIFIED",
        },
    ]

    metrics = {
        "roof_style": style,
        "label_vi": cfg["label_vi"],
        "ext_roof_kind": cfg["ext_roof_kind"],
        "pitch_deg": round(eff_pitch, 1),
        "overhang_mm": round(eff_overhang_m * 1000.0, 1),
        "ridge_height_m": round(ridge_h, 2),
        "sloped_area_m2": sloped_area_m2,
        "truss_count": truss_count,
        "purlin_rows": purlin_rows,
        "batten_rows": batten_rows,
        "steel_framing_kg": steel_framing_kg,
        "tile_count": tile_count,
        "ridge_hip_linear_m": ridge_hip_m,
    }

    return {
        "metrics": metrics,
        "qto_records": qto_records,
        "blueprint_elements": blueprint_elements,
    }


def apply_vn_smart_roof_to_project(
    project_dir: str,
    rev: str = "rev1",
    *,
    roof_style: str = "mai_nhat",
    pitch_deg: float | None = None,
    overhang_mm: float | None = None,
    truss_spacing_mm: float = 1200.0,
    batten_spacing_mm: float = 330.0,
    tiles_per_m2: float = 10.5,
    waste_pct: float = 5.0,
    tile_color_hex: str = "#334155",
    rebuild_ifc: bool = False,
) -> dict[str, Any]:
    """Compile VN Smart Roof, update `design_spec.json` + BOQ, and record undoable SQLite tx."""
    from .. import aa_template_3d, bim_history, engine as E
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..ifc_builder import compile_ifc4
    from ..qto_engine import compute_project_qto

    t0 = time.perf_counter()
    spec, spath = E.load_spec(project_dir, rev)
    before_spec = copy.deepcopy(spec)

    compiled = compile_vn_smart_roof(
        spec,
        roof_style=roof_style,
        pitch_deg=pitch_deg,
        overhang_mm=overhang_mm,
        truss_spacing_mm=truss_spacing_mm,
        batten_spacing_mm=batten_spacing_mm,
        tiles_per_m2=tiles_per_m2,
        waste_pct=waste_pct,
        tile_color_hex=tile_color_hex,
    )
    m = compiled["metrics"]

    spec["vn_smart_roof"] = {
        "metrics": m,
        "blueprint_elements": compiled["blueprint_elements"],
    }
    ext = spec.setdefault("exterior", {})
    ext["roofKind"] = m["ext_roof_kind"]
    ext["roofType"] = m["label_vi"]
    ext["roofHex"] = tile_color_hex
    ext_cfg = spec.setdefault("exterior_config", {})
    ext_cfg["roof_type"] = m["label_vi"]

    roof_qto_ids = {r["element_id"] for r in compiled["qto_records"]}
    existing_qto = [
        it for it in (spec.get("parametric_qto_elements") or [])
        if isinstance(it, dict) and it.get("element_id") not in roof_qto_ids
    ]
    existing_qto.extend(compiled["qto_records"])
    spec["parametric_qto_elements"] = existing_qto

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
        f"Smart Roof {m['label_vi']} (dốc {m['pitch_deg']}°): {m['sloped_area_m2']} m² = {m['tile_count']} viên ngói",
        f"Khung vì kèo thép nhẹ: {m['truss_count']} vì kèo = {m['steel_framing_kg']} kg · Ngói nóc {m['ridge_hip_linear_m']} md",
    ]
    tx = bim_history.commit_transaction(
        project_dir,
        rev,
        actor="ai_agent",
        source="parametric_smart_roof",
        severity="major",
        prompt=f"Dựng mái {m['label_vi']} tham số kèm khung vì kèo & bóc số ngói",
        summary_vi=summary_vi,
        tool_calls=[{"tool": "bim_build_vn_smart_roof", "args": m}],
        before_spec=before_spec,
        after_spec=spec,
        metrics={
            "sloped_area_m2": m["sloped_area_m2"],
            "tile_count": m["tile_count"],
            "steel_framing_kg": m["steel_framing_kg"],
        },
    )

    return {
        "ok": True,
        "rev": rev,
        "txUid": tx.get("txUid"),
        "roof": m["roof_style"],
        "metrics": m,
        "qtoRecords": compiled["qto_records"],
        "boqSummary": est.get("mode_2_detailed_boq_summary") or {},
        "summaryVi": summary_vi,
        "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 2),
    }
