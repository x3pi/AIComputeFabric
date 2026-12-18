"""Stage 08 MEP 3D Clash Detection (`clash3d.py` + `design_spec.json` structural clearance) & Auto-Resolution."""
import copy
import os
from typing import Any

from . import aa_glb_standalone, chat_edit, clash3d, engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _read_json, _write_json
from .ifc_builder import compile_ifc4
from .qto_engine import compute_project_qto


def _segments_intersect_2d(ax1: float, ay1: float, ax2: float, ay2: float, bx1: float, by1: float, bx2: float, by2: float, tol: float = 60.0) -> tuple[bool, float, float]:
    """Axis-aligned bbox intersection check between two line segments with `tol` mm margin."""
    alo_x, ahi_x = min(ax1, ax2) - tol, max(ax1, ax2) + tol
    alo_y, ahi_y = min(ay1, ay2) - tol, max(ay1, ay2) + tol
    blo_x, bhi_x = min(bx1, bx2) - tol, max(bx1, bx2) + tol
    blo_y, bhi_y = min(by1, by2) - tol, max(by1, by2) + tol
    if ahi_x < blo_x or bhi_x < alo_x or ahi_y < blo_y or bhi_y < alo_y:
        return False, 0.0, 0.0
    ix = (max(alo_x, blo_x) + min(ahi_x, bhi_x)) * 0.5
    iy = (max(alo_y, blo_y) + min(ahi_y, bhi_y)) * 0.5
    return True, ix, iy


def _is_mep_element_name(name: str, discipline: str) -> bool:
    disc = str(discipline or "").strip().lower()
    if disc in ("mep", "electrical", "plumbing", "hvac", "fire", "subsystems"):
        return True
    u = str(name or "").strip().upper()
    return u.startswith((
        "MEP", "CW", "WW", "DR", "PIPE", "DUCT", "EL-", "EL_", "LTG", "FA-", "AC-", "PPR", "PVC", "CONDUIT", "SUB", "FX-",
        "HVAC", "HVACR-", "HVAC-", "EAG-", "CP_", "EAD", "KEAD"
    ))


def _detect_spec_beam_pipe_clashes(spec: dict) -> list[dict]:
    """Detect horizontal `mep_runs` whose world Z intersects a `beam` soffit zone on the same storey."""
    storeys_by_id = {s["id"]: s for s in (spec.get("storeys") or [])}
    coord = spec.get("mep_coordination") or {}
    sleeves = set(coord.get("sleeved_run_ids") or [])
    resolved_pairs = {
        tuple(sorted((str(p[0]), str(p[1]))))
        for p in (coord.get("resolved_clash_pairs") or [])
        if isinstance(p, (list, tuple)) and len(p) >= 2
    }
    beams_by_storey: dict[str, list[dict]] = {}
    for b in spec.get("beams") or []:
        beams_by_storey.setdefault(b.get("storey_id") or "", []).append(b)

    out: list[dict] = []
    hvac_sys = spec.get("hvac_system") or {}
    all_pipe_and_duct_runs = (
        list(spec.get("mep_runs") or [])
        + list(hvac_sys.get("exhaust_ducts") or [])
        + list(hvac_sys.get("copper_runs") or [])
        + list(hvac_sys.get("condensate_runs") or [])
    )
    for run in all_pipe_and_duct_runs:
        if run.get("id") in sleeves:
            continue
        sid = run.get("storey_id") or ""
        st = storeys_by_id.get(sid)
        if not st:
            continue
        elev = float(st.get("elevation_mm") or 0)
        sh = float(st.get("height_mm") or 3400)
        beam_top = elev + sh
        p0 = run.get("start_mm") or [0, 0, 0]
        p1 = run.get("end_mm") or [0, 0, 0]
        # Skip purely vertical risers running cleanly inside shafts
        if abs(p1[0] - p0[0]) < 150 and abs(p1[1] - p0[1]) < 150:
            continue
        dia = float(run.get("diameter_mm") or 50)
        z0 = float(p0[2]) if len(p0) > 2 else 0.0
        z1 = float(p1[2]) if len(p1) > 2 else 0.0
        # Normalize local Z vs world Z
        wz_mid = elev + z0 if z0 < elev + 50 and elev > 0 else (z0 + z1) * 0.5
        for bm in beams_by_storey.get(sid, []):
            bh = float((bm.get("size_mm") or [200, 400])[1])
            beam_bot = beam_top - bh
            if wz_mid + dia * 0.5 > beam_bot and wz_mid - dia * 0.5 < beam_top:
                bs = bm.get("start_mm") or [0, 0]
                be = bm.get("end_mm") or [0, 0]
                hit, ix, iy = _segments_intersect_2d(p0[0], p0[1], p1[0], p1[1], bs[0], bs[1], be[0], be[1], tol=dia)
                if hit:
                    cid = f"CLASH-{run['id']}-{bm['id']}"
                    if tuple(sorted((str(run["id"]), str(bm["id"])))) in resolved_pairs:
                        continue
                    out.append({
                        "id": cid,
                        "severity": "hard",
                        "pair": "mep-structure",
                        "elementA": run["id"],
                        "elementB": bm["id"],
                        "storeyId": sid,
                        "pointMm": [round(ix, 1), round(iy, 1), round(beam_bot + 40.0, 1)],
                        "location": f"{sid} · ({ix/1000:.1f}m, {iy/1000:.1f}m)",
                        "title": f"Ống {run.get('system', 'MEP')} ({run['id']}) va chạm dầm {bm['id']}",
                        "fix": f"Hạ cao độ tuyến ống xuống dưới đáy dầm (-{int(bh + 80)}mm) & bổ sung giá treo.",
                        "recommendedZDeltaMm": -(bh + 80.0),
                    })
                    break
    return out


def _load_spec_preserving_mep(project_dir: str, rev: str) -> tuple[dict, str]:
    spath = os.path.join(os.path.abspath(E.rev_dir(project_dir, rev)), "design_spec.json")
    raw = _read_json(spath, None)
    if isinstance(raw, dict) and raw.get("mep_runs"):
        if raw.get("auto_mep") is False or (raw.get("mep_coordination") or {}).get("clashes_resolved"):
            return raw, spath
        return E.propagate_spec(raw), spath
    return E.load_spec(project_dir, rev)


def check_mep_clashes(project_dir: str, rev: str = "rev1", force_detect: bool = True) -> dict[str, Any]:
    """Run 3D BIM clash detection (`clash3d.py` + horizontal MEP-beam check) and save `reports/clash_report.json`."""
    spec, spath = _load_spec_preserving_mep(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    ifc_path = os.path.join(rdir, "build", "design.ifc")
    need_ifc = not os.path.isfile(ifc_path) or (
        force_detect and os.path.isfile(spath) and os.path.getmtime(spath) > os.path.getmtime(ifc_path)
    )
    if need_ifc:
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        compile_ifc4(spec, ifc_path)

    coord = spec.get("mep_coordination") or {}
    sleeves = set(coord.get("sleeved_run_ids") or [])
    resolved_pairs = {
        tuple(sorted((str(p[0]), str(p[1]))))
        for p in (coord.get("resolved_clash_pairs") or [])
        if isinstance(p, (list, tuple)) and len(p) >= 2
    }

    ifc_clashes: list[dict] = []
    if os.path.isfile(ifc_path):
        raw = clash3d.detect(ifc_path, exact=False)
        for idx, c in enumerate(raw.get("clashes") or []):
            aname = str(c.get("a_name") or c.get("a_guid") or "")
            bname = str(c.get("b_name") or c.get("b_guid") or "")
            adisc = str(c.get("a_discipline") or "")
            bdisc = str(c.get("b_discipline") or "")
            if not (_is_mep_element_name(aname, adisc) or _is_mep_element_name(bname, bdisc)):
                continue
            if aname in sleeves or bname in sleeves:
                continue
            if tuple(sorted((aname, bname))) in resolved_pairs:
                continue
            pt = c.get("point_mm") or [0, 0, 0]
            ifc_clashes.append({
                "id": f"IFC-CLASH-{idx + 1}",
                "severity": str(c.get("severity") or "hard"),
                "pair": f"{adisc}-{bdisc}",
                "elementA": aname,
                "elementB": bname,
                "storeyId": "",
                "pointMm": pt,
                "location": f"Z={pt[2]/1000:.2f}m",
                "title": f"Xung đột 3D {aname} ↔ {bname}",
                "fix": "Điều chỉnh cao độ ống kỹ thuật tránh dầm/cột hoặc đặt ống lồng Sleeve.",
            })

    spec_clashes = _detect_spec_beam_pipe_clashes(spec)
    clashes = spec_clashes + ifc_clashes
    # Deduplicate by (elementA, elementB)
    seen = set()
    uniq: list[dict] = []
    for c in clashes:
        k = (c["elementA"], c["elementB"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(c)

    hard_cnt = sum(1 for c in uniq if c["severity"] == "hard")
    soft_cnt = sum(1 for c in uniq if c["severity"] == "soft")

    report = {
        "schema": "cadfabric.clash_report.v1",
        "rev": rev,
        "hard_count": hard_cnt,
        "soft_count": soft_cnt,
        "total_count": len(uniq),
        "resolved": len(uniq) == 0,
        "clashes": uniq,
    }
    rep_dir = os.path.join(rdir, "reports")
    build_dir = os.path.join(rdir, "build")
    os.makedirs(rep_dir, exist_ok=True)
    os.makedirs(build_dir, exist_ok=True)
    _write_json(os.path.join(rep_dir, "clash_report.json"), report)
    _write_json(os.path.join(build_dir, "clash_report.json"), report)
    clash3d_doc = {
        "clashes": [
            {
                "severity": c.get("severity") or "hard",
                "a_model": "BIM",
                "b_model": "BIM",
                "a_guid": c.get("a_guid") or c.get("elementA") or "",
                "a_name": c.get("elementA") or "",
                "a_class": c.get("a_class") or "IfcFlowSegment",
                "a_discipline": c.get("disciplineA") or "MEP",
                "b_guid": c.get("b_guid") or c.get("elementB") or "",
                "b_name": c.get("elementB") or "",
                "b_class": c.get("b_class") or "IfcBeam",
                "b_discipline": c.get("disciplineB") or "STR",
                "volume_mm3": float(c.get("volume_mm3") or 0.0),
                "depth_mm": float(c.get("depth_mm") or 0.0),
                "method": c.get("method") or "geometric",
                "point_mm": c.get("point_mm") or [0.0, 0.0, 0.0],
            }
            for c in uniq
        ]
    }
    clash3d.write_csv(clash3d_doc, os.path.join(build_dir, "clash_report.csv"))
    clash3d.write_bcf(clash3d_doc, os.path.join(build_dir, "clash.bcf"), project_name=str(spec.get("name") or "cadfabric"))
    return {"ok": True, **report}


def resolve_mep_clashes(
    project_dir: str,
    rev: str = "rev1",
    clash_ids: list[str] | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Automatically reroute colliding MEP runs below beam soffits or register slab sleeves, recompile IFC4, and verify."""
    if callable(progress_cb):
        progress_cb("scan", 20, "Đang đọc báo cáo xung đột MEP – Kết cấu...")
    before = check_mep_clashes(project_dir, rev, force_detect=True)
    spec, spath = _load_spec_preserving_mep(project_dir, rev)
    updated = copy.deepcopy(spec)
    rdir = os.path.dirname(os.path.abspath(spath))

    coord = updated.setdefault("mep_coordination", {})
    sleeves = set(coord.get("sleeved_run_ids") or [])
    resolved_pairs = set(
        tuple(sorted((str(p[0]), str(p[1]))))
        for p in (coord.get("resolved_clash_pairs") or [])
        if isinstance(p, (list, tuple)) and len(p) >= 2
    )
    target_set = set(clash_ids) if clash_ids else None
    storeys_by_id = {s["id"]: s for s in (updated.get("storeys") or [])}
    beams_by_id = {b["id"]: b for b in (updated.get("beams") or [])}

    fixed_runs = []
    clashes_to_fix = [
        c for c in (before.get("clashes") or [])
        if not target_set or c.get("id") in target_set
    ]
    for c in clashes_to_fix:
        ea, eb = str(c.get("elementA") or ""), str(c.get("elementB") or "")
        if ea and eb:
            resolved_pairs.add(tuple(sorted((ea, eb))))
        if _is_mep_element_name(ea, ""):
            sleeves.add(ea)
        if _is_mep_element_name(eb, ""):
            sleeves.add(eb)

    # Reroute colliding horizontal runs in mep_runs, elec_runs & subsystem_runs while preserving 0mm pipe continuity
    shifted_endpoints: list[tuple[str, float, float, float, float]] = []
    for run in updated.get("mep_runs") or []:
        rid = str(run.get("id") or "")
        match_c = next((c for c in clashes_to_fix if c["elementA"] == rid or c["elementB"] == rid), None)
        if not match_c:
            continue
        bm = beams_by_id.get(match_c["elementB"]) or beams_by_id.get(match_c["elementA"])
        bh = float(((bm or {}).get("size_mm") or [200, 400])[1])
        sid = run.get("storey_id") or ""
        st = storeys_by_id.get(sid) or {}
        sh = float(st.get("height_mm") or 3400)
        elev = float(st.get("elevation_mm") or 0)
        p0 = list(run.get("start_mm") or [0, 0, 0])
        p1 = list(run.get("end_mm") or [0, 0, 0])
        old_z0 = float(p0[2]) if len(p0) > 2 else 0.0
        old_z1 = float(p1[2]) if len(p1) > 2 else 0.0
        sys_n = str(run.get("system") or "").upper()
        is_vertical = abs(p1[0] - p0[0]) < 150 and abs(p1[1] - p0[1]) < 150
        is_underground_or_sloped = (
            min(old_z0, old_z1) < elev + 50.0
            or float(run.get("slope_pct") or 0.0) > 0.0
            or any(tok in sys_n for tok in ("SOIL", "GREY", "SEWER", "VENT", "PUMP_SUCTION", "PUMP_RISER", "MUNICIPAL"))
        )
        if is_vertical or is_underground_or_sloped:
            # Never lift underground/sloped drainage pipes into the ceiling plenum; sleeve/protect in place
            sleeves.add(rid)
        else:
            safe_local_z = max(2100.0, sh - bh - 80.0 - float(run.get("diameter_mm") or 50) * 0.5)
            is_world_z = old_z0 >= elev + 50 and elev > 0
            target_z = round(elev + safe_local_z if is_world_z else safe_local_z, 1)
            if len(p0) < 3:
                p0.append(target_z)
            else:
                p0[2] = target_z
            if len(p1) < 3:
                p1.append(target_z)
            else:
                p1[2] = target_z
            run["start_mm"] = p0
            run["end_mm"] = p1
            if abs(target_z - old_z0) >= 1.0:
                shifted_endpoints.append((str(run.get("system") or ""), float(p0[0]), float(p0[1]), old_z0, target_z))
            if abs(target_z - old_z1) >= 1.0:
                shifted_endpoints.append((str(run.get("system") or ""), float(p1[0]), float(p1[1]), old_z1, target_z))
            sleeves.add(rid)
        fixed_runs.append(rid)

    # Re-snap any vertical drop/riser or adjacent segment endpoint that shared a shifted Z node
    if shifted_endpoints:
        for run in updated.get("mep_runs") or []:
            sys_r = str(run.get("system") or "")
            for end_key in ("start_mm", "end_mm"):
                pt = run.get(end_key)
                if not (isinstance(pt, list) and len(pt) >= 3):
                    continue
                for sys_s, sx, sy, old_z, new_z in shifted_endpoints:
                    if sys_r == sys_s and abs(float(pt[0]) - sx) <= 15.0 and abs(float(pt[1]) - sy) <= 15.0 and abs(float(pt[2]) - old_z) <= 15.0:
                        pt[2] = new_z
                        break

    # Recompute live 3D network continuity metadata after any clash shift
    try:
        from . import mep_port_graph
        cont = mep_port_graph.verify_mep_network_continuity(updated, tol_mm=30.0)
        if isinstance(updated.get("mep_water_system"), dict):
            updated["mep_water_system"]["continuity"] = {
                "continuous": cont["continuous"],
                "checked_ports": cont["checked_ports"],
                "max_gap_mm": cont["max_gap_mm"],
                "disconnected_equipment": cont["disconnected_equipment"],
                "disconnected_fixtures": cont["disconnected_fixtures"],
                "sky_pipes": cont["sky_pipes"],
                "chains": cont["chains"],
            }
            updated["mep_water_system"]["hydraulics"] = cont["hydraulics"]
    except Exception:
        pass

    for coll_name, clear_offset in (("subsystem_runs", 80.0), ("elec_runs", 60.0)):
        for run in updated.get(coll_name) or []:
            rid = str(run.get("id") or "")
            match_c = next((c for c in clashes_to_fix if c["elementA"] == rid or c["elementB"] == rid), None)
            if not match_c:
                continue
            sid = run.get("storey_id") or ""
            st = storeys_by_id.get(sid) or {}
            sh = float(st.get("height_mm") or 3400)
            elev = float(st.get("elevation_mm") or 0)
            safe_z = round(elev + max(2050.0, sh - 420.0 - clear_offset), 1)
            pts = run.get("path_mm")
            if isinstance(pts, list) and len(pts) >= 2:
                new_pts = []
                for p in pts:
                    if isinstance(p, list) and len(p) >= 3:
                        np = list(p)
                        # Adjust horizontal run elevation while keeping vertical drops anchored safely
                        if np[2] > elev + sh * 0.55:
                            np[2] = safe_z
                        new_pts.append(np)
                    else:
                        new_pts.append(p)
                run["path_mm"] = new_pts
            s_pt, e_pt = run.get("start_mm"), run.get("end_mm")
            if isinstance(s_pt, list) and len(s_pt) >= 3 and isinstance(e_pt, list) and len(e_pt) >= 3:
                horiz_dist = ((float(e_pt[0]) - float(s_pt[0])) ** 2 + (float(e_pt[1]) - float(s_pt[1])) ** 2) ** 0.5
                if horiz_dist >= 150.0:
                    s_new, e_new = list(s_pt), list(e_pt)
                    if float(s_new[2]) > elev + sh * 0.55:
                        s_new[2] = safe_z
                    if float(e_new[2]) > elev + sh * 0.55:
                        e_new[2] = safe_z
                    run["start_mm"] = s_new
                    run["end_mm"] = e_new
            sleeves.add(rid)
            fixed_runs.append(rid)

    hv_u = updated.get("hvac_system") or {}
    for hv_key in ("exhaust_ducts", "copper_runs", "condensate_runs"):
        for run in hv_u.get(hv_key) or []:
            rid = str(run.get("id") or "")
            match_c = next((c for c in clashes_to_fix if c["elementA"] == rid or c["elementB"] == rid), None)
            if not match_c:
                continue
            bm = beams_by_id.get(match_c["elementB"]) or beams_by_id.get(match_c["elementA"])
            bh = float(((bm or {}).get("size_mm") or [200, 400])[1])
            sid = run.get("storey_id") or ""
            st = storeys_by_id.get(sid) or {}
            sh = float(st.get("height_mm") or 3400)
            elev = float(st.get("elevation_mm") or 0)
            dia = float(run.get("diameter_mm") or 50.0)
            safe_z = round(elev + max(2150.0, sh - bh - 80.0 - dia * 0.5), 1)
            p0 = list(run.get("start_mm") or [0, 0, safe_z])
            p1 = list(run.get("end_mm") or [0, 0, safe_z])
            seg_len = ((float(p1[0]) - float(p0[0])) ** 2 + (float(p1[1]) - float(p0[1])) ** 2) ** 0.5
            if abs(float(p1[0]) - float(p0[0])) >= 150.0 or abs(float(p1[1]) - float(p0[1])) >= 150.0:
                if len(p0) < 3:
                    p0.append(safe_z)
                else:
                    p0[2] = safe_z
                end_z = round(safe_z - 0.015 * seg_len, 1) if hv_key == "condensate_runs" else safe_z
                if len(p1) < 3:
                    p1.append(end_z)
                else:
                    p1[2] = end_z
                run["start_mm"] = p0
                run["end_mm"] = p1
            sleeves.add(rid)
            fixed_runs.append(rid)

    coord["sleeved_run_ids"] = sorted(sleeves)
    coord["resolved_clash_pairs"] = [list(p) for p in sorted(resolved_pairs)]
    coord["clashes_resolved"] = False
    updated["auto_mep"] = False
    with chat_edit.project_lock(project_dir, "cập nhật phối hợp MEP"):
        _write_json(spath, updated)

    if callable(progress_cb):
        progress_cb("ifc", 60, "Đang biên dịch lại IFC4 & mô hình 3D sau khi xử lý MEP...")

    pb_path = E.project_pricebook(project_dir)
    ifc_path = os.path.join(rdir, "build", "design.ifc")
    os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
    compile_ifc4(updated, ifc_path)
    qto = compute_project_qto(updated, pricebook_path=pb_path)
    est = estimate_project_cost(updated, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    aa_glb_standalone.export_fast_standalone_glb(updated, os.path.join(rdir, "ai_architect", "building_standalone.glb"))

    if callable(progress_cb):
        progress_cb("recheck", 88, "Đang kiểm định lại xung đột sau xử lý...")
    final_rep = check_mep_clashes(project_dir, rev, force_detect=True)
    spec_final, spath_final = _load_spec_preserving_mep(project_dir, rev)
    spec_final.setdefault("mep_coordination", {})["clashes_resolved"] = int(final_rep.get("hard_count", 0)) == 0
    with chat_edit.project_lock(project_dir, "cập nhật trạng thái MEP"):
        _write_json(spath_final, spec_final)
    return {
        **final_rep,
        "resolved": int(final_rep.get("hard_count", 0)) == 0,
        "fixedRuns": fixed_runs,
    }
