"""Stage 04 Two-Way 2D Floorplan <-> `design_spec.json` synchronization and A1–A6 freezing.

Coordinate Transform (exact inverse of `ai-architect/server/cadfabricAdapter.ts`):
- `design_spec.json`: mm, Z-up, Y=0 at street front -> Y=site_depth_mm at rear.
- Frontend `floorplan`: meters, Y=0 at rear -> Y=buildingLength at street front.
  - Room -> rect_mm: `[round(x*1000), round((siteL - y - h)*1000), round(w*1000), round(h*1000)]`
  - Wall -> start_mm/end_mm: `[round(x*1000), round((siteL - y)*1000)]`
  - Opening -> `width_mm = round(op.width*1000)`, `offset_mm` along host wall
"""
import copy
import json
import math
import os
from typing import Any

from . import aa_glb_standalone
from . import arch_checks
from . import chat_edit
from . import engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .drawings_2d import generate_dxf_drawings, generate_smart_svg_floorplans
from .flow_io import _write_json
from .flow_locks import locked_ops
from .ifc_builder import compile_ifc4
from .qto_engine import compute_project_qto
from .spec_schema import deterministic_ifc_guid
from .viewer_bridge import export_glb_and_element_map


_FP_KIND_TO_SPEC_KIND = {
    "living": "living",
    "dining": "dining_shop",
    "kitchen": "kitchen_dining",
    "bedroom": "bedroom",
    "bathroom": "wc",
    "wc": "wc",
    "stairs": "stair_hall",
    "corridor": "corridor",
    "garage": "garage",
    "balcony": "balcony",
    "terrace": "terrace",
    "courtyard": "courtyard",
    "garden": "courtyard",
    "office": "office",
    "worship": "worship",
    "storage": "storage",
    "shop": "dining_shop",
}


def _storey_for_floor_num(spec: dict, floor_num: int) -> dict | None:
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    idx = int(floor_num) - 1
    if 0 <= idx < len(non_roof):
        return non_roof[idx]
    return None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def sync_floorplan_2d_to_spec(
    project_dir: str,
    rev: str,
    floorplan_payload: dict | None,
    *,
    freeze_architecture: bool = True,
) -> dict[str, Any]:
    """Convert 2D floorplan edits back into `design_spec.json`, run checks, and optionally freeze IFC4+GLB."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    updated = copy.deepcopy(spec)

    site_w_m = float((updated.get("site") or {}).get("width_mm") or 5000) / 1000.0
    site_l_m = float((updated.get("site") or {}).get("depth_mm") or 18000) / 1000.0
    fp = floorplan_payload or {}
    fp_floors = fp.get("floors") or []

    existing_space_ids = {sp.get("id") for sp in (updated.get("spaces") or [])}
    payload_room_ids = {
        r.get("id")
        for fl in fp_floors
        for r in (fl.get("rooms") or [])
        if r.get("id")
    }
    is_procedural_non_cad = (
        fp.get("source") != "cadfabric"
        and int(fp.get("version") or 0) >= 3
        and bool(existing_space_ids)
        and not bool(payload_room_ids & existing_space_ids)
    )

    if fp_floors and not is_procedural_non_cad:
        lock_ops: list[dict[str, Any]] = []
        for fl in fp_floors:
            fnum_l = int(fl.get("floorNumber") or 1)
            st_l = _storey_for_floor_num(updated, fnum_l)
            if st_l:
                lock_ops.append({"op": "floorplan_sync", "storey_id": st_l["id"]})
            for r in fl.get("rooms") or []:
                if r.get("id"):
                    lock_ops.append({"op": "floorplan_room", "space_id": str(r["id"])})
            for w in fl.get("walls") or []:
                if w.get("id"):
                    lock_ops.append({"op": "floorplan_wall", "id": str(w["id"])})
        if lock_ops:
            conflicts = locked_ops(project_dir, {"operations": lock_ops})
            if conflicts:
                locked_ids = sorted({eid for c in conflicts for eid in (c.get("ids") or [])})
                raise ValueError(f"Phần tử mặt bằng {', '.join(locked_ids)} đang bị khóa.")

        if fp.get("buildingWidth"):
            site_w_m = max(3.6, float(fp["buildingWidth"]))
            updated.setdefault("site", {})["width_mm"] = int(round(site_w_m * 1000))
        if fp.get("buildingLength"):
            site_l_m = max(8.0, float(fp["buildingLength"]))
            updated.setdefault("site", {})["depth_mm"] = int(round(site_l_m * 1000))

        existing_spaces_by_id = {sp.get("id"): sp for sp in (updated.get("spaces") or [])}
        existing_walls_by_id = {w.get("id"): w for w in (updated.get("walls") or [])}
        existing_openings_by_id = {op.get("id"): op for op in (updated.get("openings") or [])}

        synced_storey_ids = set()
        new_spaces: list[dict] = []
        new_walls: list[dict] = []
        new_openings: list[dict] = []
        new_stairs: list[dict] = []
        stairs_synced_storeys: set[str] = set()
        new_fixtures: list[dict] = []
        fixtures_synced_storeys: set[str] = set()
        proj_id = str(updated.get("project_id") or "AA-PROJ")

        existing_stairs_by_id = {st.get("id"): st for st in (updated.get("stairs") or [])}
        existing_fixtures_by_id = {fx.get("id"): fx for fx in (updated.get("fixtures") or [])}

        for fl in fp_floors:
            fnum = int(fl.get("floorNumber") or 1)
            st = _storey_for_floor_num(updated, fnum)
            if not st:
                non_roof = [s for s in (updated.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
                roof_s = [s for s in (updated.get("storeys") or []) if s.get("is_roof") or str(s.get("id", "")).upper() == "ROOF"]
                tmpl = non_roof[-1] if non_roof else {"height_mm": 3400, "elevation_mm": 0}
                while len(non_roof) < fnum:
                    idx = len(non_roof) + 1
                    prev_s = non_roof[-1] if non_roof else {"elevation_mm": 0, "height_mm": 0}
                    elev = float(prev_s.get("elevation_mm") or 0) + float(prev_s.get("height_mm") or 3400)
                    non_roof.append({
                        **copy.deepcopy(tmpl),
                        "id": f"F{idx}",
                        "name": f"Tầng {idx}",
                        "elevation_mm": round(elev, 1),
                        "height_mm": float(tmpl.get("height_mm") or 3400),
                    })
                top_elev = float(non_roof[-1].get("elevation_mm") or 0) + float(non_roof[-1].get("height_mm") or 3400)
                for rs in roof_s:
                    rs["elevation_mm"] = round(top_elev, 1)
                updated["storeys"] = non_roof + roof_s
                updated.setdefault("template_3d_context", {})["floors"] = len(non_roof)
                st = non_roof[fnum - 1]
            sid = st["id"]
            synced_storey_ids.add(sid)

            # 1) Sync rooms -> spaces
            for idx, r in enumerate(fl.get("rooms") or []):
                rid = str(r.get("id") or f"SP-{sid}-{idx+1}")
                prev_sp = existing_spaces_by_id.get(rid) or {}
                rx_m = float(r.get("x") or 0.0)
                ry_m = float(r.get("y") or 0.0)
                rw_m = max(0.5, float(r.get("w") or 2.0))
                rh_m = max(0.5, float(r.get("h") or 2.0))
                x_mm = int(round(rx_m * 1000.0))
                y_mm = int(round((site_l_m - ry_m - rh_m) * 1000.0))
                w_mm = int(round(rw_m * 1000.0))
                h_mm = int(round(rh_m * 1000.0))
                sp_kind = prev_sp.get("kind") or _FP_KIND_TO_SPEC_KIND.get(str(r.get("kind") or "").lower(), "dining_shop")
                sp_entry = {
                    **prev_sp,
                    "id": rid,
                    "ifc_guid": prev_sp.get("ifc_guid") or deterministic_ifc_guid(proj_id, rid),
                    "storey_id": sid,
                    "name": str(r.get("name") or prev_sp.get("name") or rid),
                    "kind": sp_kind,
                    "rect_mm": [x_mm, y_mm, w_mm, h_mm],
                    "status": "USER_CONFIRMED",
                }
                poly_pts = r.get("polygon")
                if isinstance(poly_pts, list) and len(poly_pts) >= 3:
                    sp_entry["polygon_mm"] = [
                        [
                            int(round(float(pt[0]) * 1000.0)),
                            int(round((site_l_m - float(pt[1])) * 1000.0)),
                        ]
                        for pt in poly_pts
                        if isinstance(pt, (list, tuple)) and len(pt) >= 2
                    ]
                new_spaces.append(sp_entry)

            # 2) Sync walls (preserve exterior envelope walls & apply frontend edits)
            payload_walls = fl.get("walls") or []
            seen_wall_ids = set()
            wall_coords_by_id: dict[str, dict] = {}
            for idx, w in enumerate(payload_walls):
                wid = str(w.get("id") or f"W-{sid}-{idx+1}")
                prev_w = existing_walls_by_id.get(wid) or {}
                x1_mm = int(round(float(w.get("x1") or 0.0) * 1000.0))
                y1_mm = int(round((site_l_m - float(w.get("y1") or 0.0)) * 1000.0))
                x2_mm = int(round(float(w.get("x2") or 0.0) * 1000.0))
                y2_mm = int(round((site_l_m - float(w.get("y2") or 0.0)) * 1000.0))
                if math.hypot(x2_mm - x1_mm, y2_mm - y1_mm) < 150:
                    continue
                is_ext = bool(w.get("isExterior", prev_w.get("is_exterior", False)))
                thick_mm = int(round(float(w.get("thickness") or (0.2 if is_ext else 0.11)) * 1000.0))
                w_entry = {
                    **prev_w,
                    "id": wid,
                    "ifc_guid": prev_w.get("ifc_guid") or deterministic_ifc_guid(proj_id, wid),
                    "storey_id": sid,
                    "start_mm": [x1_mm, y1_mm],
                    "end_mm": [x2_mm, y2_mm],
                    "thickness_mm": max(80, min(400, thick_mm)),
                    "is_exterior": is_ext,
                    "status": "USER_CONFIRMED",
                }
                # Never hardcode wall height if omitted — inherit storey.height_mm cleanly
                if "height" in w and prev_w.get("height_mm") is not None:
                    w_entry["height_mm"] = int(round(float(w["height"]) * 1000.0))
                else:
                    w_entry.pop("height_mm", None)
                new_walls.append(w_entry)
                seen_wall_ids.add(wid)
                wall_coords_by_id[wid] = w_entry

            # Preserve any existing exterior walls on this storey if payload omitted them
            for pw in updated.get("walls") or []:
                if pw.get("storey_id") == sid and pw.get("is_exterior") and pw.get("id") not in seen_wall_ids:
                    new_walls.append(copy.deepcopy(pw))
                    wall_coords_by_id[pw["id"]] = pw

            # 3) Sync openings -> spec openings along host wall
            for idx, op in enumerate(fl.get("openings") or []):
                host_id = str(op.get("wallId") or "")
                host = wall_coords_by_id.get(host_id)
                if not host:
                    continue
                wlen = math.hypot(host["end_mm"][0] - host["start_mm"][0], host["end_mm"][1] - host["start_mm"][1])
                if wlen < 400:
                    continue
                oid = str(op.get("id") or f"OP-{sid}-{idx+1}")
                prev_op = existing_openings_by_id.get(oid) or {}
                kind = "window" if str(op.get("kind") or "").lower() == "window" else "door"
                width_mm = int(_clamp(round(float(op.get("width") or (1.2 if kind == "window" else 0.9)) * 1000.0), 500, max(500.0, wlen - 160.0)))
                offset_t = _clamp(float(op.get("offsetT") if op.get("offsetT") is not None else 0.5), 0.05, 0.95)
                center_mm = offset_t * wlen
                offset_mm = int(_clamp(round(center_mm - width_mm * 0.5), 80.0, max(80.0, wlen - width_mm - 80.0)))
                default_sku = (
                    "WIN-REAR-2PANEL-1800x1400"
                    if kind == "window"
                    else ("DOOR-WC-ALU-750x2100" if width_mm <= 800 else "DOOR-WOOD-1PANEL-900x2200")
                )
                op_entry = {
                    **prev_op,
                    "id": oid,
                    "ifc_guid": prev_op.get("ifc_guid") or deterministic_ifc_guid(str(updated.get("project_id") or "AA-PROJ"), oid),
                    "storey_id": sid,
                    "host_wall_id": host_id,
                    "kind": kind,
                    "sku": str(prev_op.get("sku") or op.get("sku") or default_sku),
                    "offset_mm": offset_mm,
                    "width_mm": width_mm,
                    "height_mm": int(round(float(op.get("height") or (1.4 if kind == "window" else 2.2)) * 1000.0)),
                    "status": "USER_CONFIRMED",
                }
                new_openings.append(op_entry)

            # 4) Sync stairs & fixtures when present on payload floor
            if fl.get("stairs"):
                stairs_synced_storeys.add(sid)
                for idx, st_item in enumerate(fl.get("stairs") or []):
                    stid = str(st_item.get("id") or f"ST-{sid}-{idx+1}")
                    prev_st = existing_stairs_by_id.get(stid) or {}
                    sx_m = float(st_item.get("x") or 0.0)
                    sy_m = float(st_item.get("y") or 0.0)
                    sw_m = max(0.8, float(st_item.get("w") or 1.7))
                    sh_m = max(1.2, float(st_item.get("h") or 3.6))
                    new_stairs.append({
                        **prev_st,
                        "id": stid,
                        "ifc_guid": prev_st.get("ifc_guid") or deterministic_ifc_guid(proj_id, stid),
                        "storey_id": sid,
                        "rect_mm": [
                            int(round(sx_m * 1000.0)),
                            int(round((site_l_m - sy_m - sh_m) * 1000.0)),
                            int(round(sw_m * 1000.0)),
                            int(round(sh_m * 1000.0)),
                        ],
                        "status": "USER_CONFIRMED",
                    })

            payload_fx = fl.get("furniture") if "furniture" in fl else fl.get("fixtures")
            if isinstance(payload_fx, list):
                from . import bim_families

                fixtures_synced_storeys.add(sid)
                z_fl = int(round(float(st.get("elevation_mm") or 0.0)))
                storey_spaces = [sp_i for sp_i in new_spaces if sp_i.get("storey_id") == sid]
                for idx, fx in enumerate(payload_fx):
                    fxid = str(fx.get("id") or f"FX-{sid}-{idx+1}")
                    prev_fx = existing_fixtures_by_id.get(fxid) or {}
                    fx_m = float(fx.get("x") or 0.0)
                    fy_m = float(fx.get("y") or 0.0)
                    fw_m = max(0.25, float(fx.get("w") or 0.6))
                    fh_m = max(0.25, float(fx.get("h") or 0.6))
                    cx_mm = int(round((fx_m + fw_m * 0.5) * 1000.0))
                    cy_mm = int(round((site_l_m - (fy_m + fh_m * 0.5)) * 1000.0))
                    rot_deg = int(round(float(fx.get("rotation") or prev_fx.get("rot_deg") or 0))) % 360
                    sub_raw = str(fx.get("subtype") or fx.get("variant") or prev_fx.get("subtype") or "cabinet").strip().lower()
                    sku = str(
                        fx.get("sku")
                        or prev_fx.get("sku")
                        or bim_families.resolve_sku_for_subtype(sub_raw, fw_m * 1000.0 + 150.0, fh_m * 1000.0 + 150.0)
                    )
                    fam = bim_families.get_family(sku)
                    # Frontend item.w/item.h are always unrotated bbox dimensions (rotated via SVG transform / rotY)
                    base_w_mm = int(round(fw_m * 1000.0))
                    base_d_mm = int(round(fh_m * 1000.0))
                    h_mm = int(round(float(fx.get("heightM") or (fam["bbox_mm"][2] / 1000.0)) * 1000.0))
                    sp_id = fx.get("roomId") or prev_fx.get("space_id")
                    if not sp_id or not any(s.get("id") == sp_id for s in storey_spaces):
                        for cand_sp in storey_spaces:
                            sr = cand_sp.get("rect_mm") or [0, 0, 0, 0]
                            if sr[0] <= cx_mm <= sr[0] + sr[2] and sr[1] <= cy_mm <= sr[1] + sr[3]:
                                sp_id = cand_sp["id"]
                                break
                    fx_entry = {
                        **prev_fx,
                        "id": fxid,
                        "ifc_guid": str(fx.get("ifcGuid") or prev_fx.get("ifc_guid") or deterministic_ifc_guid(proj_id, fxid)),
                        "storey_id": sid,
                        **({"space_id": sp_id} if sp_id else {}),
                        "sku": sku,
                        "subtype": fam["subtype"],
                        "label": str(fx.get("label") or prev_fx.get("label") or fam["label_vi"]),
                        "name": str(fx.get("label") or prev_fx.get("name") or fam["label_vi"]),
                        "pos_mm": [cx_mm, cy_mm, z_fl],
                        "rot_deg": rot_deg,
                        "size_mm": [base_w_mm, base_d_mm, h_mm],
                        "status": "USER_CONFIRMED",
                    }
                    new_fixtures.append(fx_entry)

        # Keep elements belonging to untouched/roof storeys
        for sp in updated.get("spaces") or []:
            if sp.get("storey_id") not in synced_storey_ids:
                new_spaces.append(sp)
        for w in updated.get("walls") or []:
            if w.get("storey_id") not in synced_storey_ids:
                new_walls.append(w)
        for op in updated.get("openings") or []:
            if op.get("storey_id") not in synced_storey_ids:
                new_openings.append(op)
        if stairs_synced_storeys:
            for st_old in updated.get("stairs") or []:
                if st_old.get("storey_id") not in stairs_synced_storeys:
                    new_stairs.append(st_old)
            updated["stairs"] = new_stairs
        if fixtures_synced_storeys:
            for fx_old in updated.get("fixtures") or []:
                if fx_old.get("storey_id") not in fixtures_synced_storeys:
                    new_fixtures.append(fx_old)
            updated["fixtures"] = new_fixtures

        if synced_storey_ids:
            updated["spaces"] = new_spaces
            if new_walls:
                updated["walls"] = new_walls
            if new_openings:
                updated["openings"] = new_openings

    updated.pop("mep_coordination", None)
    updated = E.propagate_spec(updated)
    from . import aa_template_3d, spatial_solver, stair_studio

    spatial_report = spatial_solver.validate_spatial_layout(updated, auto_repair=True)
    stair_studio.clear_doors_from_landings(updated)
    aa_template_3d.sync_2d_openings_to_facade_plan(updated)
    if freeze_architecture:
        updated["schema_stage"] = "FULL_BIM"
    updated = aa_template_3d.refresh_spec_blueprint_3d(updated)

    with chat_edit.project_lock(project_dir, "đồng bộ mặt bằng 2D"):
        _write_json(spath, updated)

    res = validate_and_freeze_architecture(project_dir, rev, freeze=freeze_architecture)
    res["spatialReport"] = spatial_report
    return res


def validate_and_freeze_architecture(project_dir: str, rev: str, *, freeze: bool = True) -> dict[str, Any]:
    """Run A1–A6 checks, regenerate 2D SVG/DXF + standalone GLB, and optionally compile IFC4."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    build_dir = os.path.join(rdir, "build")
    drawings_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(build_dir, exist_ok=True)
    os.makedirs(drawings_dir, exist_ok=True)
    os.makedirs(cost_dir, exist_ok=True)
    os.makedirs(aa_dir, exist_ok=True)

    ifc_path = os.path.join(build_dir, "design.ifc")
    ifc_res = None
    if freeze:
        ifc_res = compile_ifc4(spec, ifc_path)
    checks = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path if os.path.isfile(ifc_path) else None)
    _write_json(os.path.join(build_dir, "check_report.json"), checks)
    _write_json(os.path.join(build_dir, "codecheck.json"), checks)

    svg_files = generate_smart_svg_floorplans(spec, drawings_dir)
    dxf_files = generate_dxf_drawings(spec, drawings_dir)

    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, cost_dir)
    try:
        from . import openbim_handover
        openbim_handover.export_cobie_xlsx(spec, qto, os.path.join(cost_dir, "COBie_Handover.xlsx"))
        openbim_handover.export_technical_submittal_pdf(spec, qto, checks, os.path.join(cost_dir, "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"))
        check_issues = [
            {"code": str(r.get("gate") or "CHECK").upper(), "severity": "ERROR", "field": r.get("gate"), "message": r.get("summary") or ""}
            for r in (checks.get("results") or [])
            if not r.get("ok")
        ]
        openbim_handover.export_bcfzip(check_issues, spec, os.path.join(build_dir, "QA_Issues.bcfzip"))
    except Exception:
        pass

    if freeze and os.path.isfile(ifc_path):
        glb_path = os.path.join(build_dir, "building.glb")
        map_path = os.path.join(build_dir, "element_map.json")
        export_glb_and_element_map(ifc_path, spec, est, glb_path, map_path)

    glb_info = aa_glb_standalone.export_fast_standalone_glb(spec, os.path.join(aa_dir, "building_standalone.glb"))
    try:
        from . import aa_blueprint_drawings
        aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
    except Exception:
        pass

    return {
        "ok": True,
        "rev": rev,
        "freeze": freeze,
        "all_ok": bool(checks.get("all_ok")),
        "checks": checks,
        "svgCount": len(svg_files or []),
        "dxfCount": len(dxf_files or []),
        "ifc": ifc_res,
        "glb": glb_info,
    }
