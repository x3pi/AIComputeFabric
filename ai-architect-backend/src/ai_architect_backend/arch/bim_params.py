"""Stage 05 BIM Parametric Sliders -> `design_spec.json` + cumulative `elevation_mm` + GLB/IFC4."""
import copy
import math
import os
from typing import Any

from . import aa_glb_standalone
from . import arch_checks
from . import chat_edit
from . import engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _write_json
from .flow_locks import locked_ops
from .ifc_builder import compile_ifc4
from .qto_engine import compute_project_qto
from .viewer_bridge import export_glb_and_element_map


def mutate_spec_with_bim_params(spec: dict[str, Any], params: dict | None) -> dict[str, Any]:
    """Pure in-memory mutation of `design_spec` for Stage 05 BIM parametric sliders (no disk writes)."""
    updated = copy.deepcopy(spec)
    p = params or {}
    updated.pop("mep_coordination", None)

    bim_cfg = updated.setdefault("bim_params", {})
    bim_cfg.update({k: v for k, v in p.items() if v is not None})

    # 1. Storey heights & cumulative bottom-up elevation stacking (never leave gaps)
    ground_h_mm = int(round(float(p["groundFloorHeight"]) * 1000.0)) if p.get("groundFloorHeight") else None
    upper_h_mm = int(round(float(p["floorHeight"]) * 1000.0)) if p.get("floorHeight") else None
    parapet_h_mm = int(round(float(p["parapetHeight"]))) if p.get("parapetHeight") else None

    if p.get("floorHeight") is not None:
        fh_m = max(2.7, min(5.0, float(p["floorHeight"])))
        updated["floor_height"] = round(fh_m, 3)
        updated.setdefault("template_3d_context", {})["floor_height"] = round(fh_m, 3)

    non_roof = [s for s in (updated.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    roofs = [s for s in (updated.get("storeys") or []) if s.get("is_roof") or str(s.get("id", "")).upper() == "ROOF"]

    cum_elev_mm = 0
    for idx, st in enumerate(non_roof):
        st["elevation_mm"] = cum_elev_mm
        if idx == 0 and ground_h_mm:
            st["height_mm"] = max(2700, min(6000, ground_h_mm))
        elif idx == 0 and upper_h_mm:
            st["height_mm"] = max(2700, min(6000, upper_h_mm))
        elif idx > 0 and upper_h_mm:
            st["height_mm"] = max(2600, min(5000, upper_h_mm))
        elif ground_h_mm and len(non_roof) == 1:
            st["height_mm"] = max(2700, min(6000, ground_h_mm))
        cum_elev_mm += int(st.get("height_mm") or 3400)

    for rst in roofs:
        rst["elevation_mm"] = cum_elev_mm
        if parapet_h_mm:
            rst["height_mm"] = max(300, min(2500, parapet_h_mm))
        cum_elev_mm += int(rst.get("height_mm") or 900)

    # 1b. Ceiling height (`ceilingHeight` in meters)
    if p.get("ceilingHeight") is not None:
        ceil_mm = max(2400, min(4200, int(round(float(p["ceilingHeight"]) * 1000.0))))
        updated["ceiling_height_mm"] = ceil_mm
        updated.setdefault("exterior_config", {})["ceiling_height_mm"] = ceil_mm
        for sp in updated.get("spaces") or []:
            sp["ceiling_height_mm"] = ceil_mm

    # 2. Slab thickness
    if p.get("slabThickness") is not None:
        slab_mm = max(100, min(300, int(round(float(p["slabThickness"])))))
        for sl in updated.get("slabs") or []:
            sl["thickness_mm"] = slab_mm

    # 3. Roof pitch (`roofPitch` deg or `roofSlope` %)
    if p.get("roofSlope") is not None:
        slope_pct = max(0.5, min(60.0, float(p["roofSlope"])))
        updated["roof_slope_pct"] = round(slope_pct, 2)
        deg = round(math.degrees(math.atan(slope_pct / 100.0)), 2)
        updated.setdefault("exterior_config", {})["roof_slope_deg"] = deg
        if slope_pct >= 14.0 and (updated.get("palette") or {}).get("roof_style") in (None, "flat_parapet", "asymmetric_parapet"):
            updated.setdefault("palette", {})["roof_style"] = "gable_thai"
    if p.get("roofPitch") is not None:
        pitch = max(0.0, min(45.0, float(p["roofPitch"])))
        updated.setdefault("exterior_config", {})["roof_slope_deg"] = pitch
        if p.get("roofSlope") is None:
            updated["roof_slope_pct"] = round(math.tan(math.radians(pitch)) * 100.0, 2)
        if pitch >= 8.0 and (updated.get("palette") or {}).get("roof_style") in (None, "flat_parapet", "asymmetric_parapet"):
            updated.setdefault("palette", {})["roof_style"] = "gable_thai"
        elif pitch < 5.0 and (updated.get("palette") or {}).get("roof_style") in ("gable_thai", "hip_japanese"):
            updated.setdefault("palette", {})["roof_style"] = "flat_parapet"

    # 4. Wall thicknesses & clear stale height_mm overrides so walls match new storey heights cleanly
    ext_t = max(110, min(400, int(round(float(p["extWallThickness"]))))) if p.get("extWallThickness") is not None else None
    int_t = max(80, min(250, int(round(float(p["intWallThickness"]))))) if p.get("intWallThickness") is not None else None
    if ext_t is not None:
        updated["ext_wall_thickness_mm"] = ext_t
    for w in updated.get("walls") or []:
        w.pop("height_mm", None)
        if w.get("is_exterior") and ext_t is not None:
            w["thickness_mm"] = ext_t
        elif not w.get("is_exterior") and int_t is not None:
            w["thickness_mm"] = int_t

    # 5. Openings: `windowSillHeight`, `windowRatio` (%), `mainDoorWidth` (m), `mainDoorHeight` (m) / `doorHeight` (mm)
    if p.get("windowSillHeight") is not None:
        sill_mm = max(100, min(1400, int(round(float(p["windowSillHeight"])))))
        updated.setdefault("exterior_config", {})["window_sill_mm"] = sill_mm
        for op in updated.get("openings") or []:
            if str(op.get("kind") or "").lower() == "window":
                op["sill_mm"] = sill_mm
                op["sill_height_mm"] = sill_mm

    if p.get("windowRatio") is not None:
        win_ratio = max(15.0, min(85.0, float(p["windowRatio"])))
        prev_ratio = max(15.0, float(updated.get("window_ratio_pct") or 50.0))
        scale = win_ratio / prev_ratio
        updated["window_ratio_pct"] = round(win_ratio, 1)
        updated.setdefault("exterior_config", {})["window_ratio_pct"] = round(win_ratio, 1)
        for op in updated.get("openings") or []:
            if str(op.get("kind") or "").lower() == "window":
                cur_w = float(op.get("width_mm") or 1200.0)
                op["width_mm"] = max(600, min(3200, int(round(cur_w * scale))))

    raw_dh = p.get("mainDoorHeight") if p.get("mainDoorHeight") is not None else p.get("doorHeight")
    if raw_dh is not None:
        dh_f = float(raw_dh)
        door_h = max(1950, min(3200, int(round(dh_f * 1000.0 if dh_f <= 10.0 else dh_f))))
        updated.setdefault("exterior_config", {})["door_height_mm"] = door_h
        for op in updated.get("openings") or []:
            if str(op.get("kind") or "").lower() == "door":
                if p.get("doorHeight") is not None or str(op.get("storey_id") or "") in ("F1", ""):
                    op["height_mm"] = door_h

    if p.get("mainDoorWidth") is not None:
        dw_f = float(p["mainDoorWidth"])
        door_w = max(900, min(4200, int(round(dw_f * 1000.0 if dw_f <= 10.0 else dw_f))))
        updated.setdefault("exterior_config", {})["door_width_mm"] = door_w
        f1_doors = [
            op for op in (updated.get("openings") or [])
            if str(op.get("kind") or "").lower() == "door" and str(op.get("storey_id") or "") == "F1"
        ]
        target_doors = f1_doors or [op for op in (updated.get("openings") or []) if str(op.get("kind") or "").lower() == "door"][:1]
        if target_doors:
            # Update the primary/widest main entry door
            primary = max(target_doors, key=lambda d: float(d.get("width_mm") or 0))
            primary["width_mm"] = door_w

    # 6. Balcony depth (`balconyDepth` m) & skylight area (`skylightArea` m²)
    if p.get("balconyDepth") is not None:
        balc_d = max(0.4, min(2.8, round(float(p["balconyDepth"]), 2)))
        balc_mm = int(round(balc_d * 1000.0))
        updated.setdefault("exterior", {})["balconyDepth"] = balc_d
        updated.setdefault("exterior_config", {})["balcony_depth_m"] = balc_d
        updated.setdefault("exterior_config", {})["balcony_depth"] = balc_d
        for sb in updated.get("slabs") or []:
            if (sb.get("is_balcony") or "BALC" in str(sb.get("id") or "").upper()) and isinstance(sb.get("rect_mm"), list) and len(sb["rect_mm"]) >= 4:
                end_y = float(sb["rect_mm"][1]) + float(sb["rect_mm"][3])
                sb["rect_mm"][3] = balc_mm
                sb["rect_mm"][1] = int(round(end_y - balc_mm))

    if p.get("skylightArea") is not None:
        sk_area = max(0.5, min(16.0, round(float(p["skylightArea"]), 2)))
        updated["skylight_area_m2"] = sk_area
        side_mm = int(round(math.sqrt(sk_area) * 1000.0))
        for sb in updated.get("slabs") or []:
            sid_u = str(sb.get("storey_id") or "").upper()
            id_u = str(sb.get("id") or "").upper()
            if (sid_u == "ROOF" or "ROOF" in id_u) and isinstance(sb.get("rect_mm"), list) and len(sb["rect_mm"]) >= 4:
                sx, sy, sw, sh = [float(v) for v in sb["rect_mm"][:4]]
                vw = min(max(600.0, side_mm * 0.8), max(600.0, sw - 600.0))
                vh = min(max(600.0, (sk_area * 1_000_000.0) / max(1.0, vw)), max(600.0, sh - 800.0))
                sb["void_rects_mm"] = [[
                    int(round(sx + (sw - vw) * 0.5)),
                    int(round(sy + (sh - vh) * 0.5)),
                    int(round(vw)),
                    int(round(vh)),
                ]]

    # 7. Stair clear run width (`stairWidth` m <= 5.0 or mm) & risers recalculated to match storey heights
    if p.get("stairWidth") is not None:
        raw_sw = float(p["stairWidth"])
        stair_w = max(800, min(1600, int(round(raw_sw * 1000.0 if raw_sw <= 5.0 else raw_sw))))
    else:
        stair_w = None
    from .stair_studio import u_stair_geometry

    storeys_by_id = {s["id"]: s for s in (updated.get("storeys") or [])}
    for st in updated.get("stairs") or []:
        sid = st.get("storey_id")
        sh_mm = int((storeys_by_id.get(sid) or {}).get("height_mm") or 3400)
        st["total_rise_mm"] = sh_mm
        if stair_w is not None and isinstance(st.get("rect_mm"), list) and len(st["rect_mm"]) >= 4:
            # Maintain U-turn 2 flights + 100mm well gap
            st["rect_mm"][2] = int(stair_w * 2 + 100)

        scored: list[tuple[tuple[int, int, float], int, float, float]] = []
        for n in range(15, 28):
            h_r = round(sh_mm / n, 2)
            if not (148.0 <= h_r <= 185.0):
                continue
            ideal_b = round(max(240.0, min(310.0, 620.0 - 2.0 * h_r)), 1)
            trial = dict(st, num_risers=n, riser_height_mm=h_r, tread_depth_mm=ideal_b)
            eff_b = ideal_b
            if isinstance(st.get("rect_mm"), list) and len(st["rect_mm"]) >= 4:
                g = u_stair_geometry(trial)
                max_b = float(g.get("eff_tread_mm") or ideal_b)
                if max_b < ideal_b:
                    eff_b = round(max(220.0, min(310.0, math.floor(max_b))), 1)
            stride = 2.0 * h_r + eff_b
            h_ok = 150.0 <= h_r <= 180.0
            s_ok = 598.0 <= stride <= 648.0
            fengshui_rank = 0 if n % 4 == 1 else (1 if n % 2 == 1 else 2)
            score = (
                0 if (h_ok and s_ok) else (1 if h_ok else 2),
                fengshui_rank,
                abs(stride - 620.0),
            )
            scored.append((score, n, h_r, eff_b))
        scored.sort(key=lambda item: item[0])
        _, best_n, best_h, best_b = scored[0] if scored else (0, 21, round(sh_mm / 21.0, 2), 270.0)
        st["num_risers"] = int(best_n)
        st["riser_height_mm"] = best_h
        st["tread_depth_mm"] = best_b
        st["clear_headroom_mm"] = max(2150, int(sh_mm - 350))

    from . import aa_template_3d
    updated = E.propagate_spec(updated)
    updated["schema_stage"] = "FULL_BIM"
    return aa_template_3d.refresh_spec_blueprint_3d(updated)


def apply_bim_parametric_sliders(
    project_dir: str,
    rev: str,
    params: dict | None,
    *,
    rebuild_ifc: bool = False,
) -> dict[str, Any]:
    """Apply Stage 05 parametric sliders (`BIM_PARAM_GROUPS` 10 UI keys + legacy keys)
    to `design_spec.json`, recompute cumulative `elevation_mm`, refresh blueprint_3d & QTO/BOQ/GLB/IFC4.
    """
    spec, spath = E.load_spec(project_dir, rev)
    p = params or {}

    lock_ops: list[dict[str, Any]] = []
    non_roof0 = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    roofs0 = [s for s in (spec.get("storeys") or []) if s.get("is_roof") or str(s.get("id", "")).upper() == "ROOF"]
    if p.get("groundFloorHeight") and non_roof0:
        if abs(float(p["groundFloorHeight"]) * 1000.0 - float(non_roof0[0].get("height_mm") or 3400)) > 1.0:
            lock_ops.append({"op": "set_storey_height", "storey_id": non_roof0[0]["id"]})
    if p.get("floorHeight") and len(non_roof0) > 1:
        if any(abs(float(p["floorHeight"]) * 1000.0 - float(s.get("height_mm") or 3400)) > 1.0 for s in non_roof0[1:]):
            lock_ops.extend({"op": "set_storey_height", "storey_id": s["id"]} for s in non_roof0[1:])
    if p.get("parapetHeight") and roofs0:
        if abs(float(p["parapetHeight"]) - float(roofs0[0].get("height_mm") or 900)) > 1.0:
            lock_ops.append({"op": "set_roof_param", "part_id": "roof"})
    if p.get("roofSlope") is not None and abs(float(p["roofSlope"]) - float(spec.get("roof_slope_pct") or 0.0)) > 0.2:
        lock_ops.append({"op": "set_roof_param", "part_id": "roof"})
    if p.get("roofPitch") is not None and abs(float(p["roofPitch"]) - float((spec.get("exterior_config") or {}).get("roof_slope_deg") or 0.0)) > 0.2:
        lock_ops.append({"op": "set_roof_param", "part_id": "roof"})
    if p.get("skylightArea") is not None and abs(float(p["skylightArea"]) - float(spec.get("skylight_area_m2") or 2.0)) > 0.05:
        lock_ops.append({"op": "set_roof_param", "part_id": "roof"})
    if p.get("extWallThickness") is not None:
        ext_w = next((w for w in (spec.get("walls") or []) if w.get("is_exterior")), None)
        if ext_w and abs(float(p["extWallThickness"]) - float(ext_w.get("thickness_mm") or 200)) > 1.0:
            lock_ops.append({"op": "set_wall_thickness", "part_id": "walls"})
    if p.get("intWallThickness") is not None:
        int_w = next((w for w in (spec.get("walls") or []) if not w.get("is_exterior")), None)
        if int_w and abs(float(p["intWallThickness"]) - float(int_w.get("thickness_mm") or 110)) > 1.0:
            lock_ops.append({"op": "set_wall_thickness", "part_id": "walls"})
    if p.get("balconyDepth") is not None and abs(float(p["balconyDepth"]) - float((spec.get("exterior") or {}).get("balconyDepth") or 1.2)) > 0.02:
        lock_ops.append({"op": "set_balcony_depth", "part_id": "balcony"})
    if p.get("windowSillHeight") is not None and abs(float(p["windowSillHeight"]) - float((spec.get("exterior_config") or {}).get("window_sill_mm") or 900)) > 2.0:
        lock_ops.append({"op": "set_window_param", "part_id": "windows"})
    if p.get("windowRatio") is not None and abs(float(p["windowRatio"]) - float(spec.get("window_ratio_pct") or 50.0)) > 0.5:
        lock_ops.append({"op": "set_window_param", "part_id": "windows"})
    if p.get("mainDoorWidth") is not None and abs(float(p["mainDoorWidth"]) * 1000.0 - float((spec.get("exterior_config") or {}).get("door_width_mm") or 1200)) > 10.0:
        lock_ops.append({"op": "set_door_param", "part_id": "mainDoor"})
    if p.get("mainDoorHeight") is not None or p.get("doorHeight") is not None:
        raw_chk = p.get("mainDoorHeight") if p.get("mainDoorHeight") is not None else p.get("doorHeight")
        dh_chk = float(raw_chk) * 1000.0 if float(raw_chk) <= 10.0 else float(raw_chk)
        if abs(dh_chk - float((spec.get("exterior_config") or {}).get("door_height_mm") or 2200)) > 10.0:
            lock_ops.append({"op": "set_door_param", "part_id": "mainDoor"})
    if p.get("stairWidth") is not None and (spec.get("stairs") or []):
        raw_st = float(p["stairWidth"])
        sw_chk = raw_st * 1000.0 if raw_st <= 5.0 else raw_st
        st0_w = float(((spec["stairs"][0].get("rect_mm") or [0, 0, 2000, 0])[2] - 100) * 0.5)
        if abs(sw_chk - st0_w) > 10.0:
            lock_ops.append({"op": "set_stair_width", "part_id": "stairs"})
    if lock_ops:
        conflicts = locked_ops(project_dir, {"operations": lock_ops})
        if conflicts:
            locked_ids = sorted({eid for c in conflicts for eid in (c.get("ids") or [])})
            raise ValueError(f"Cấu kiện {', '.join(locked_ids)} đang bị khóa — không thể thay đổi tham số BIM.")

    updated = mutate_spec_with_bim_params(spec, p)
    with chat_edit.project_lock(project_dir, "cập nhật tham số BIM"):
        _write_json(spath, updated)

    rdir = os.path.dirname(os.path.abspath(spath))
    build_dir = os.path.join(rdir, "build")
    cost_dir = os.path.join(rdir, "cost")
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(build_dir, exist_ok=True)
    os.makedirs(cost_dir, exist_ok=True)
    os.makedirs(aa_dir, exist_ok=True)

    ifc_path = os.path.join(build_dir, "design.ifc")
    ifc_res = compile_ifc4(updated, ifc_path) if rebuild_ifc else None

    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(updated, pricebook_path=pb_path)
    est = estimate_project_cost(updated, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, cost_dir)

    checks = arch_checks.run_all_arch_checks(updated, ifc_path=ifc_path if os.path.isfile(ifc_path) else None)
    _write_json(os.path.join(build_dir, "check_report.json"), checks)

    if rebuild_ifc and os.path.isfile(ifc_path):
        export_glb_and_element_map(
            ifc_path,
            updated,
            est,
            os.path.join(build_dir, "building.glb"),
            os.path.join(build_dir, "element_map.json"),
        )

    glb_info = aa_glb_standalone.export_fast_standalone_glb(updated, os.path.join(aa_dir, "building_standalone.glb"))
    try:
        from . import aa_blueprint_drawings
        aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
    except Exception:
        pass

    return {
        "ok": True,
        "rev": rev,
        "storeys": [{"id": s["id"], "elevation_mm": s["elevation_mm"], "height_mm": s["height_mm"]} for s in (updated.get("storeys") or [])],
        "checks": checks,
        "ifc": ifc_res,
        "glb": glb_info,
    }
