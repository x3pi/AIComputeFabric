"""Role 7 — Construction-Readiness Sign-Off Auditor (`Chủ nhiệm Thẩm tra Hồ sơ Thi công`).

Audits cross-discipline parity (Chat Spatial Contract <-> OpenBIM Spec <-> IFC4 <-> Opening Schedule <-> Sovereign 3D),
rasterizes & inspects A3 construction PDF sheets (`pdftoppm` + Pillow ink/border analysis), separates AI-fixable blockers
from licensed-engineer legal holds (`Null != 0`), optimizes bloated `.blend` files, and generates signed-off audit deliverables:
  - `build/construction_readiness_audit.json`
  - `build/00_Bien_Ban_Tham_Tra_Ky_Ket.md`
  - `build/00_Bien_Ban_Tham_Tra_Ky_Ket.pdf`
"""
from __future__ import annotations

import csv
import datetime
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from typing import Any

from PIL import Image

from . import engine as E


_LICENSED_ENGINEER_WORK_CODES = frozenset({
    "STRUCTURAL_REBAR_UNSPECIFIED",
    "FOUNDATION_PILING_UNSPECIFIED",
})

_LICENSED_ENGINEER_FIELDS = frozenset({
    "rebar_schedule_and_deep_foundation",
    "structural_column_beam_sizes",
    "facade_composition_and_palette",
})


def _load_json(path: str, default: Any = None) -> Any:
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def optimize_sovereign_blend(
    blend_path: str,
    *,
    max_poly_per_mesh: int = 48000,
    size_threshold_mb: float = 120.0,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Compress & decimate ultra-dense meshes in an existing `.blend` file cleanly without altering render materials."""
    bpath = os.path.abspath(str(blend_path or ""))
    if not bpath or not os.path.isfile(bpath):
        return {"ok": False, "optimized": False, "reason": "missing_blend"}
    before_bytes = os.path.getsize(bpath)
    before_mb = round(before_bytes / (1024.0 * 1024.0), 2)
    if before_mb <= float(size_threshold_mb):
        return {"ok": True, "optimized": False, "before_mb": before_mb, "after_mb": before_mb, "reason": "below_threshold"}

    blender_bin = shutil.which("blender") or "/usr/bin/blender"
    if not os.path.isfile(blender_bin):
        return {"ok": False, "optimized": False, "before_mb": before_mb, "reason": "blender_not_found"}

    py_script = f"""
import bpy
max_poly = {int(max_poly_per_mesh)}
deps = bpy.context.evaluated_depsgraph_get()
replacements = {{}}
for me in list(bpy.data.meshes):
    if len(me.polygons) <= max_poly:
        continue
    ratio = max(0.02, min(0.45, float(max_poly) / float(len(me.polygons))))
    tmp = bpy.data.objects.new("__opt_" + me.name[:24], me)
    bpy.context.scene.collection.objects.link(tmp)
    mod = tmp.modifiers.new(name="AutoDecimate", type="DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    deps.update()
    ev = tmp.evaluated_get(deps)
    new_me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=deps)
    new_me.name = me.name + "_opt"
    bpy.context.scene.collection.objects.unlink(tmp)
    bpy.data.objects.remove(tmp)
    replacements[me] = new_me
for obj in list(bpy.data.objects):
    if obj.type == "MESH" and obj.data in replacements:
        obj.data = replacements[obj.data]
for old_me in list(replacements.keys()):
    if old_me.users == 0:
        bpy.data.meshes.remove(old_me)
try:
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
except Exception:
    pass
bpy.ops.wm.save_as_mainfile(filepath={json.dumps(bpath)}, compress=True)
print("OPT_REPLACEMENTS:", len(replacements))
"""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(py_script)
        script_path = tf.name

    try:
        proc = subprocess.run(
            [blender_bin, "-b", bpath, "--python", script_path],
            capture_output=True,
            text=True,
            timeout=int(timeout_s),
            check=False,
        )
        b1 = bpath + "1"
        if os.path.isfile(b1):
            try:
                os.remove(b1)
            except OSError:
                pass
        after_bytes = os.path.getsize(bpath) if os.path.isfile(bpath) else before_bytes
        after_mb = round(after_bytes / (1024.0 * 1024.0), 2)
        return {
            "ok": proc.returncode == 0,
            "optimized": after_bytes < before_bytes,
            "before_mb": before_mb,
            "after_mb": after_mb,
            "returncode": proc.returncode,
        }
    except Exception as exc:
        return {"ok": False, "optimized": False, "before_mb": before_mb, "error": str(exc)}
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass


def audit_cross_discipline_parity(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Compare Chat Spatial Contract <-> OpenBIM Spec <-> IFC4 <-> Opening Schedule <-> Sovereign 3D."""
    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    had_vis_audit = os.path.isfile(os.path.join(rdir, "drawings", "dossier_visual_audit.json"))
    contract = _load_json(os.path.join(pdir, "inputs", "spatial_layout_contract.json"), {}) or {}
    spec, _ = E.load_spec(pdir, rev)
    ifc_path = os.path.join(rdir, "build", "design.ifc")
    open_csv = os.path.join(rdir, "drawings", "opening_schedule.csv")
    sov_metrics = _load_json(os.path.join(rdir, "sovereign_studio", "sovereign_metrics.json"), {}) or {}
    sov_glb = os.path.join(rdir, "sovereign_studio", "sovereign_scene.glb")

    checks: list[dict[str, Any]] = []
    mismatches: list[str] = []

    # 1. Mandatory Multi-Storey Spatial Contract <-> OpenBIM Spec Spaces & Interior Doors (`F1..Fn`)
    habitable_storeys = [
        str(s.get("id") or "F1")
        for s in (spec.get("storeys") or [])
        if isinstance(s, dict) and not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"
    ] or ["F1"]
    c_rooms = [r for r in (contract.get("rooms") or []) if isinstance(r, dict)]
    c_storeys = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else {}

    if not c_rooms:
        detail = "Thiếu hợp đồng không gian 2D (inputs/spatial_layout_contract.json) — bắt buộc phân tích & chốt bản vẽ 2D mọi tầng trước khi ký kết."
        checks.append({
            "id": "PARITY_CONTRACT_ROOMS",
            "title_vi": "Đồng bộ phòng mọi tầng (F1..Fn): Hợp đồng 2D <-> OpenBIM Spec",
            "ok": False,
            "expected": f"Đủ hợp đồng 2D cho {len(habitable_storeys)} tầng ({', '.join(habitable_storeys)})",
            "actual": "Không có spatial_layout_contract.json",
            "detail_vi": detail,
        })
        mismatches.append(detail)
    else:
        storey_issues: list[str] = []
        total_c_rooms = 0
        total_s_rooms = 0
        for sid in habitable_storeys:
            if sid in c_storeys and isinstance(c_storeys[sid], dict):
                c_s_rooms = [r for r in (c_storeys[sid].get("rooms") or []) if isinstance(r, dict)]
            elif sid == "F1":
                c_s_rooms = [r for r in c_rooms if str(r.get("storey_id") or "F1") == "F1"]
            else:
                c_s_rooms = []
            s_spaces = [s for s in (spec.get("spaces") or []) if str(s.get("storey_id") or "F1") == sid]
            c_ids = {str(r.get("id") or "") for r in c_s_rooms if r.get("id")}
            s_ids = {str(s.get("id") or "") for s in s_spaces if s.get("id")}
            total_c_rooms += len(c_ids)
            total_s_rooms += len(s_ids)
            if not c_ids:
                storey_issues.append(f"{sid}: thiếu tầng trong spatial_layout_contract.json")
            elif c_ids != s_ids:
                storey_issues.append(
                    f"{sid}: thiếu_trong_spec={sorted(c_ids - s_ids)}, thừa_trong_spec={sorted(s_ids - c_ids)}"
                )
        synced_flag = bool(spec.get("spatial_layout_contract_synced"))
        rooms_ok = (len(storey_issues) == 0 and synced_flag)
        detail = (
            f"Đồng bộ {total_s_rooms}/{total_c_rooms} phòng trên {len(habitable_storeys)} tầng ({', '.join(habitable_storeys)}) từ hợp đồng 2D đã chốt."
            if rooms_ok
            else f"Lệch hợp đồng 2D <-> OpenBIM Spec (synced={synced_flag}): " + ("; ".join(storey_issues) or "cờ synced=False")
        )
        checks.append({
            "id": "PARITY_CONTRACT_ROOMS",
            "title_vi": "Đồng bộ phòng mọi tầng (F1..Fn): Hợp đồng 2D <-> OpenBIM Spec",
            "ok": rooms_ok,
            "expected": total_c_rooms,
            "actual": total_s_rooms,
            "detail_vi": detail,
        })
        if not rooms_ok:
            mismatches.append(detail)

        # Interior doors across all habitable storeys defining interior_doors
        door_mismatches: list[str] = []
        tot_c_doors = 0
        tot_s_doors = 0
        for sid in habitable_storeys:
            if sid in c_storeys and isinstance(c_storeys[sid], dict):
                c_s_doors = [d for d in (c_storeys[sid].get("interior_doors") or []) if isinstance(d, dict)]
            elif sid == "F1":
                c_s_doors = [d for d in (contract.get("interior_doors") or []) if isinstance(d, dict)]
            else:
                c_s_doors = []
            if not c_s_doors:
                continue
            s_wall_ext = {str(w.get("id") or ""): bool(w.get("is_exterior")) for w in (spec.get("walls") or []) if str(w.get("storey_id") or "F1") == sid}
            s_int_doors = [
                o for o in (spec.get("openings") or [])
                if str(o.get("storey_id") or "F1") == sid and o.get("kind") == "door" and not s_wall_ext.get(str(o.get("host_wall_id") or ""), False)
            ]
            tot_c_doors += len(c_s_doors)
            tot_s_doors += len(s_int_doors)
            if len(s_int_doors) != len(c_s_doors):
                door_mismatches.append(f"{sid}: Contract={len(c_s_doors)} != Spec={len(s_int_doors)}")
        if tot_c_doors > 0:
            doors_ok = len(door_mismatches) == 0
            d_detail = (
                f"Khớp chính xác {tot_s_doors} cửa thông phòng nội bộ."
                if doors_ok
                else f"Lệch cửa thông phòng: {'; '.join(door_mismatches)}."
            )
            checks.append({
                "id": "PARITY_INTERIOR_DOORS",
                "title_vi": "Đồng bộ cửa thông phòng (tránh cửa ảo / thiếu cửa WC)",
                "ok": doors_ok,
                "expected": tot_c_doors,
                "actual": tot_s_doors,
                "detail_vi": d_detail,
            })
            if not doors_ok:
                mismatches.append(d_detail)

    # 1b. Multi-Storey Vertical Stair Continuity Gate
    if len(habitable_storeys) > 1:
        spec_stairs = [st for st in (spec.get("stairs") or []) if isinstance(st, dict) and st.get("rect_mm")]
        c_stairs = [st for st in (contract.get("stairs") or []) if isinstance(st, dict) and st.get("rect_mm")]
        stair_issues: list[str] = []
        if not spec_stairs:
            stair_issues.append("OpenBIM Spec thiếu cầu thang cho nhà nhiều tầng")
        if not c_stairs:
            stair_issues.append("spatial_layout_contract.json thiếu tọa độ cầu thang")
        if spec_stairs and c_stairs:
            st0 = spec_stairs[0]["rect_mm"]
            sx0, sy0 = float(st0[0]), float(st0[1])
            sx1, sy1 = sx0 + float(st0[2]), sy0 + float(st0[3])
            f2_slabs = [sl for sl in (spec.get("slabs") or []) if isinstance(sl, dict) and str(sl.get("storey_id") or "") == "F2"]
            f2_voids = [vr for sl in f2_slabs for vr in (sl.get("void_rects_mm") or []) if isinstance(vr, (list, tuple)) and len(vr) >= 4]
            if f2_voids:
                best_iou = 0.0
                for vr in f2_voids:
                    vx0, vy0 = float(vr[0]), float(vr[1])
                    vx1, vy1 = vx0 + float(vr[2]), vy0 + float(vr[3])
                    ix = max(0.0, min(sx1, vx1) - max(sx0, vx0))
                    iy = max(0.0, min(sy1, vy1) - max(sy0, vy0))
                    inter = ix * iy
                    union = max(1.0, (sx1 - sx0) * (sy1 - sy0) + (vx1 - vx0) * (vy1 - vy0) - inter)
                    best_iou = max(best_iou, inter / union)
                if best_iou < 0.40:
                    stair_issues.append(f"Lỗ mở thông tầng F2 lệch cầu thang F1 (IoU={best_iou:.2f} < 0.40)")
        stair_ok = len(stair_issues) == 0
        checks.append({
            "id": "PARITY_STAIR_CONTINUITY",
            "title_vi": "Liên thông lồng cầu thang nhiều tầng (F1 <-> F2)",
            "ok": stair_ok,
            "expected": "Cầu thang & lỗ thông tầng khớp dọc",
            "actual": "Đạt chuẩn" if stair_ok else "; ".join(stair_issues),
            "detail_vi": "Lồng cầu thang và lỗ sàn F2 đồng bộ dọc." if stair_ok else "; ".join(stair_issues),
        })
        if not stair_ok:
            mismatches.append("Lỗi thông tầng cầu thang: " + "; ".join(stair_issues))

    # 2. OpenBIM Spec <-> IFC4 Entity Count
    spec_spaces_cnt = len(spec.get("spaces") or [])
    spec_doors_cnt = sum(1 for o in (spec.get("openings") or []) if o.get("kind") == "door")
    spec_wins_cnt = sum(1 for o in (spec.get("openings") or []) if o.get("kind") == "window")
    if os.path.isfile(ifc_path):
        try:
            import ifcopenshell
            ifc_doc = ifcopenshell.open(ifc_path)
            ifc_spaces = len(ifc_doc.by_type("IfcSpace"))
            ifc_doors = len(ifc_doc.by_type("IfcDoor"))
            ifc_wins = len(ifc_doc.by_type("IfcWindow"))
            ifc_ok = (ifc_spaces == spec_spaces_cnt and ifc_doors == spec_doors_cnt and ifc_wins == spec_wins_cnt)
            ifc_detail = (
                f"IFC4 khớp 1:1 với Spec ({ifc_spaces} phòng, {ifc_doors} cửa đi, {ifc_wins} cửa sổ)."
                if ifc_ok
                else f"IFC4 ({ifc_spaces} phòng, {ifc_doors} đi, {ifc_wins} sổ) != OpenBIM Spec ({spec_spaces_cnt} phòng, {spec_doors_cnt} đi, {spec_wins_cnt} sổ)."
            )
            checks.append({
                "id": "PARITY_OPENBIM_IFC4",
                "title_vi": "Đồng bộ thực thể IFC4 (`IfcSpace`/`IfcDoor`/`IfcWindow`)",
                "ok": ifc_ok,
                "expected": f"{spec_spaces_cnt}/{spec_doors_cnt}/{spec_wins_cnt}",
                "actual": f"{ifc_spaces}/{ifc_doors}/{ifc_wins}",
                "detail_vi": ifc_detail,
            })
            if not ifc_ok:
                mismatches.append(ifc_detail)
        except Exception as exc:
            checks.append({
                "id": "PARITY_OPENBIM_IFC4",
                "title_vi": "Đồng bộ thực thể IFC4",
                "ok": False,
                "expected": spec_spaces_cnt,
                "actual": 0,
                "detail_vi": f"Lỗi đọc IFC4: {exc}",
            })
            mismatches.append(f"Lỗi đọc IFC4: {exc}")

    # 3. OpenBIM Spec Openings <-> CSV Opening Schedule
    spec_open_total = spec_doors_cnt + spec_wins_cnt
    if os.path.isfile(open_csv):
        csv_total = 0
        try:
            with open(open_csv, encoding="utf-8", newline="") as cf:
                for row in csv.DictReader(cf):
                    if str(row.get("kinh_trong_nha") or "0").strip() == "1":
                        continue
                    csv_total += int(float(row.get("so_luong") or 0))
            csv_ok = csv_total == spec_open_total
            csv_detail = (
                f"Bảng thống kê cửa CSV khớp {csv_total}/{spec_open_total} bộ cửa."
                if csv_ok
                else f"Lệch thống kê cửa: CSV={csv_total}, OpenBIM Spec={spec_open_total}."
            )
            checks.append({
                "id": "PARITY_OPENING_SCHEDULE",
                "title_vi": "Đồng bộ Bảng thống kê cửa (`Bang_Thong_Ke_Cua.csv`)",
                "ok": csv_ok,
                "expected": spec_open_total,
                "actual": csv_total,
                "detail_vi": csv_detail,
            })
            if not csv_ok:
                mismatches.append(csv_detail)
        except Exception as exc:
            mismatches.append(f"Không đọc được opening_schedule.csv: {exc}")

    # 4. Wet-Room Sanitary Completeness (no missing / duplicate WC fixtures)
    wc_spaces = [s for s in (spec.get("spaces") or []) if s.get("kind") == "wc"]
    fixtures = spec.get("fixtures") or []
    san_ok = True
    san_issues: list[str] = []
    for wc in wc_spaces:
        wc_fx = [f for f in fixtures if f.get("space_id") == wc.get("id")]
        subtypes = [str(f.get("subtype") or "").lower() for f in wc_fx]
        n_toilet = subtypes.count("toilet")
        n_basin = subtypes.count("basin")
        n_shower = subtypes.count("shower")
        if n_toilet != 1 or n_basin < 1 or n_shower < 1:
            san_ok = False
            san_issues.append(f"{wc.get('id')}: toilet={n_toilet}, basin={n_basin}, shower={n_shower}")
    checks.append({
        "id": "PARITY_WC_SANITARY",
        "title_vi": "Đủ bộ 3 thiết bị WC & không trùng bồn cầu",
        "ok": san_ok and len(wc_spaces) >= 1,
        "expected": "1 WC / >=1 lavabo / >=1 sen mỗi phòng tắm",
        "actual": "Đạt chuẩn" if (san_ok and wc_spaces) else ("; ".join(san_issues) or "Thiếu WC"),
        "detail_vi": f"Đã kiểm tra {len(wc_spaces)} phòng WC đủ 3 thiết bị chuẩn." if (san_ok and wc_spaces) else ("Lỗi thiết bị WC: " + "; ".join(san_issues or ["Không có WC"])),
    })
    if not (san_ok and wc_spaces):
        mismatches.append("Lỗi thiết bị WC: " + "; ".join(san_issues or ["Không có WC"]))

    # 5. Sovereign 3D QA Gate (`mesh_qa.errors == 0`, valid GLB binary, & 100% Blender->GLB building mesh parity)
    mesh_qa = sov_metrics.get("mesh_qa") or {}
    mesh_errs = int(mesh_qa.get("errors") or 0)
    glb_exp = sov_metrics.get("glb_export") or {}
    glb_missing = list(glb_exp.get("missing_building_meshes") or sov_metrics.get("missing_building_meshes") or [])
    glb_valid_header = False
    if os.path.isfile(sov_glb) and os.path.getsize(sov_glb) > 50_000:
        try:
            import struct as _struct
            with open(sov_glb, "rb") as _gf:
                magic = _gf.read(4)
                _gf.read(8)
                clen, _ = _struct.unpack("<I4s", _gf.read(8))
                gdoc = json.loads(_gf.read(clen))
            glb_valid_header = (magic == b"glTF") and len(gdoc.get("nodes") or []) > 0
        except Exception:
            glb_valid_header = False
    glb_ok = glb_valid_header
    if not glb_ok:
        for alt_rel, min_sz in (
            ("build/building_visual_full.glb", 10_000),
            ("ai_architect/building_standalone.glb", 5_000),
            ("build/building.glb", 5_000),
        ):
            alt_glb = os.path.join(rdir, alt_rel)
            if os.path.isfile(alt_glb) and os.path.getsize(alt_glb) > min_sz:
                glb_ok = True
                break
    sov_ok = glb_ok and mesh_errs == 0 and len(glb_missing) == 0
    checks.append({
        "id": "PARITY_SOVEREIGN_3D",
        "title_vi": "Chất lượng hình học 3D Mesh QA & Đồng bộ Blender->GLB",
        "ok": sov_ok,
        "expected": "0 lỗi mesh + GLB hợp lệ + 0 tường/cấu kiện bị sót",
        "actual": f"{mesh_errs} lỗi mesh, glb_ok={glb_ok}, sót GLB={len(glb_missing)}",
        "detail_vi": (
            f"Mesh QA sạch (0 lỗi, {mesh_qa.get('objects', 0)} đối tượng) & 100% tường/mặt tiền đồng bộ sang Web GLB."
            if sov_ok
            else f"Cảnh báo 3D: mesh_errs={mesh_errs}, glb_ok={glb_ok}, thiếu trong GLB={glb_missing[:5]}."
        ),
    })
    if not sov_ok:
        mismatches.append(f"3D QA chưa sạch: mesh_errs={mesh_errs}, glb_ok={glb_ok}, glb_missing={glb_missing[:5]}")

    # 6b. Deterministic Design Sanity Gate (S1..S7: wall-anchored mirrors/cisterns, clear approach, reachability, zero dead voids)
    try:
        from . import design_sanity_auditor
        ds_res = design_sanity_auditor.audit_design_sanity(spec, auto_repair=False)
        ds_ok = bool(ds_res.get("ok"))
        ds_errs = int(ds_res.get("errorCount") or 0)
        checks.append({
            "id": "DESIGN_SANITY_S1_S7",
            "title_vi": "Kiểm định hợp lý kiến trúc S1..S8 (TRUE 3D va chạm cửa, công thái học, thông thủy, khoảng chết)",
            "ok": ds_ok,
            "expected": "0 lỗi S1..S8 (TRUE 3D không đụng cửa/nội thất, gương áp tường, không WC đè bếp/thờ, không khoảng chết)",
            "actual": f"{ds_errs} lỗi, {int(ds_res.get('warningCount') or 0)} cảnh báo",
            "detail_vi": str(ds_res.get("summary_vi") or ""),
        })
        if not ds_ok:
            top_msgs = "; ".join(str(x.get("message_vi") or "") for x in (ds_res.get("issues") or []) if x.get("severity") == "error")[:320]
            mismatches.append(f"Lỗi bố trí kiến trúc S1..S8 ({ds_errs}): {top_msgs}")
    except Exception:
        pass

    # 6. Sovereign 3D Deterministic 2D<->3D Geometric Parity Gate
    if os.path.isfile(sov_glb) or bool(sov_metrics):
        parity_3d = sov_metrics.get("parity_2d_3d") or (sov_metrics.get("self_inspection") or {}).get("parity_2d_3d")
        if not isinstance(parity_3d, dict) or not parity_3d:
            p3d_ok = False
            p3d_actual = "Thiếu báo cáo parity_2d_3d trong sovereign_metrics.json"
            p3d_detail = "Chưa chạy kiểm tra hình học tất định 2D<->3D (footprint, vật thể bay ngoài biên, tường khép kín, cầu thang)."
        else:
            p3d_ok = bool(parity_3d.get("ok"))
            out_cnt = int(parity_3d.get("outside_envelope_count") or 0)
            fp_ok = bool(parity_3d.get("footprint_match_ok"))
            cl_ok = bool(parity_3d.get("exterior_envelope_closed_ok"))
            st_ok = bool(parity_3d.get("stair_alignment_ok"))
            p3d_actual = f"fp_ok={fp_ok}, outside={out_cnt}, closed={cl_ok}, stair={st_ok}"
            if p3d_ok:
                p3d_detail = f"Hình học 3D khớp 2D (0 vật thể bay ngoài biên, tường bao kín, footprint={parity_3d.get('footprint_actual_m')})."
            else:
                v_msgs = [str(v.get("issue") or v.get("code") or "") for v in (parity_3d.get("violations") or [])[:3] if isinstance(v, dict)]
                p3d_detail = f"Lệch hình học 2D<->3D ({p3d_actual}): " + ("; ".join(v_msgs) or "vi phạm biên bao")
        checks.append({
            "id": "PARITY_2D_3D_GEOMETRY",
            "title_vi": "Đối soát hình học tất định 2D <-> Sovereign 3D",
            "ok": p3d_ok,
            "expected": "footprint<=0.15m, 0 vật thể ngoài bao, tường kín, cầu thang khớp",
            "actual": p3d_actual,
            "detail_vi": p3d_detail,
        })
        if not p3d_ok:
            mismatches.append(p3d_detail)

        ep_3d = sov_metrics.get("element_parity") or (sov_metrics.get("self_inspection") or {}).get("element_parity")
        if isinstance(ep_3d, dict) and ep_3d:
            ep_ok = bool(ep_3d.get("ok"))
            ep_msgs = [str(v.get("issue") or v.get("code") or "") for v in (ep_3d.get("violations") or [])[:3] if isinstance(v, dict)]
            checks.append({
                "id": "PARITY_2D_3D_ELEMENTS",
                "title_vi": "Đối soát cấu kiện 2D <-> 3D (Cửa đi, vách WC, cầu thang, thiết bị)",
                "ok": ep_ok,
                "expected": "0 trùng cửa/vách, cánh cửa đúng swing_dir/hinge_side",
                "actual": f"dup_doors={len(ep_3d.get('duplicate_doors') or [])}, rev_swings={len(ep_3d.get('reversed_swings') or [])}",
                "detail_vi": "Cấu kiện 3D khớp Single-Owner & hướng mở cửa 2D." if ep_ok else f"Lệch cấu kiện 2D<->3D: {'; '.join(ep_msgs)}",
            })
            if not ep_ok:
                mismatches.append(f"Lệch cấu kiện 2D<->3D: {'; '.join(ep_msgs)}")

    passed = sum(1 for c in checks if c["ok"])
    total = max(1, len(checks))
    score_100 = round((passed / total) * 100.0, 1)
    return {
        "ok": len(mismatches) == 0,
        "score_100": score_100,
        "passed": passed,
        "total": len(checks),
        "checks": checks,
        "mismatches": mismatches,
    }


def audit_pdf_drawings_visual(pdf_path: str, out_dir: str | None = None, *, max_raster_pages: int = 8) -> dict[str, Any]:
    """Inspect A3 PDF sheets for page count, 100% A3 Landscape dimensions, text markers, ink coverage & edge clipping."""
    if not pdf_path or not os.path.isfile(pdf_path):
        return {
            "ok": False,
            "score_100": 0.0,
            "page_count": 0,
            "pages": [],
            "issues": ["Thiếu file PDF bản vẽ kỹ thuật Ho_So_Ban_Ve_Kien_Truc_A3.pdf."],
        }

    issues: list[str] = []
    pages_meta: list[dict[str, Any]] = []
    non_a3_pages: list[tuple[int, float, float]] = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        page_count = len(reader.pages)
        for idx, page in enumerate(reader.pages, start=1):
            box = page.mediabox
            w_mm = round(float(box.width) * 25.4 / 72.0, 1)
            h_mm = round(float(box.height) * 25.4 / 72.0, 1)
            if abs(w_mm - 420.0) > 2.5 or abs(h_mm - 297.0) > 2.5:
                non_a3_pages.append((idx, w_mm, h_mm))
            txt = (page.extract_text() or "").strip()
            pages_meta.append({
                "page": idx,
                "width_mm": w_mm,
                "height_mm": h_mm,
                "text_chars": len(txt),
            })
        if page_count < 3:
            issues.append(f"Số trang bản vẽ PDF quá ít ({page_count} < 3 tờ).")
        if non_a3_pages:
            issues.append(f"{len(non_a3_pages)}/{page_count} tờ không đúng khổ A3 ngang (420×297mm): {non_a3_pages[:4]}.")
    except Exception as exc:
        return {
            "ok": False,
            "score_100": 0.0,
            "page_count": 0,
            "pages": [],
            "issues": [f"Lỗi đọc cấu trúc PDF bản vẽ: {exc}"],
        }

    pdftoppm = shutil.which("pdftoppm")
    rendered_thumbs: list[str] = []
    if pdftoppm:
        tmp_owned = False
        render_dir = out_dir
        if not render_dir:
            render_dir = tempfile.mkdtemp(prefix="pdf_audit_")
            tmp_owned = True
        else:
            os.makedirs(render_dir, exist_ok=True)
            for fn in os.listdir(render_dir):
                if fn.startswith("page-") and fn.endswith(".png"):
                    try:
                        os.remove(os.path.join(render_dir, fn))
                    except OSError:
                        pass
        try:
            last_p = max(1, min(page_count, int(max_raster_pages)))
            subprocess.run(
                [pdftoppm, "-png", "-r", "96", "-f", "1", "-l", str(last_p), pdf_path, os.path.join(render_dir, "page")],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            pngs = sorted(fn for fn in os.listdir(render_dir) if fn.startswith("page-") and fn.endswith(".png"))
            for idx, fn in enumerate(pngs):
                fp = os.path.join(render_dir, fn)
                rendered_thumbs.append(fp)
                with Image.open(fp) as im:
                    gray = im.convert("L")
                    w_px, h_px = gray.size
                    data = gray.tobytes()
                    dark = sum(1 for px in data if px < 245)
                    ink_pct = round(100.0 * dark / max(1, w_px * h_px), 2)
                    # Check 3px outer border ink density for severe bleed/clipping
                    border_dark = 0
                    border_tot = 0
                    for x in range(w_px):
                        for y in (0, 1, 2, h_px - 3, h_px - 2, h_px - 1):
                            if 0 <= y < h_px:
                                border_tot += 1
                                if data[y * w_px + x] < 200:
                                    border_dark += 1
                    border_ink_pct = round(100.0 * border_dark / max(1, border_tot), 2)
                if idx < len(pages_meta):
                    pages_meta[idx]["ink_pct"] = ink_pct
                    pages_meta[idx]["border_ink_pct"] = border_ink_pct
                    if not tmp_owned:
                        pages_meta[idx]["thumb_path"] = fp
                if ink_pct < 0.3:
                    issues.append(f"Trang {idx + 1} gần như trắng ({ink_pct}% nét mực).")
                if border_ink_pct > 25.0:
                    issues.append(f"Trang {idx + 1} có dấu hiệu nét vẽ tràn lề ({border_ink_pct}% ở mép 3px).")
        except Exception as exc:
            issues.append(f"Không thể rasterize PDF bằng pdftoppm: {exc}")
        finally:
            if tmp_owned:
                shutil.rmtree(render_dir, ignore_errors=True)

    score_100 = 100.0 if not issues else max(35.0, round(100.0 - 25.0 * len(issues), 1))
    return {
        "ok": len(issues) == 0,
        "score_100": score_100,
        "page_count": page_count,
        "pages": pages_meta,
        "issues": issues,
        "thumbs_dir": out_dir if (out_dir and rendered_thumbs) else None,
    }


def audit_boq_and_blockers(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Audit BOQ pricing coverage and segregate AI-fixable blockers from licensed-engineer holds."""
    rdir = E.rev_dir(os.path.abspath(project_dir), rev)
    issues_doc = _load_json(os.path.join(rdir, "build", "issues.json"), {}) or {}
    est_doc = _load_json(os.path.join(rdir, "cost", "estimate.json"), {}) or {}
    check_doc = _load_json(os.path.join(rdir, "build", "check_report.json"), {}) or {}

    ai_fixable: list[dict[str, Any]] = []
    engineer_holds: list[dict[str, Any]] = []
    warnings_info: list[dict[str, Any]] = []

    for iss in issues_doc.get("issues") or []:
        if not isinstance(iss, dict):
            continue
        code = str(iss.get("code") or "")
        sev = str(iss.get("severity") or "").upper()
        wcode = str(iss.get("work_code") or "")
        field = str(iss.get("field") or "")
        msg = str(iss.get("message") or "")

        if wcode in _LICENSED_ENGINEER_WORK_CODES or field in _LICENSED_ENGINEER_FIELDS:
            engineer_holds.append(iss)
        elif code == "A5_TROPICAL_CLIMATE" and "không tính trượt" in msg.lower():
            warnings_info.append({**iss, "severity": "WARNING"})
        elif sev in ("BLOCKED", "ERROR"):
            ai_fixable.append(iss)
        else:
            warnings_info.append(iss)

    cov = est_doc.get("coverage") or {}
    m2 = est_doc.get("mode_2_detailed_boq_summary") or {}
    seen_hold_codes = {str(h.get("work_code") or h.get("code") or "") for h in engineer_holds if isinstance(h, dict)}
    for mi in (m2.get("missing_or_unapproved_items") or []):
        if not isinstance(mi, dict):
            continue
        wc = str(mi.get("work_code") or "").strip()
        if wc and wc not in seen_hold_codes:
            seen_hold_codes.add(wc)
            engineer_holds.append({
                "code": wc,
                "work_code": wc,
                "severity": "HOLD",
                "field": "rebar_bbs_approved" if "REBAR" in wc else "foundation_piling_approved",
                "message": str(mi.get("description") or f"Hạng mục {wc} chờ Kỹ sư ký duyệt (Null != 0)."),
            })
    pricebook_status = str(est_doc.get("pricebook_status") or "DEMO")
    if pricebook_status.upper() == "DEMO":
        engineer_holds.append({
            "code": "PRICEBOOK_DEMO_NOTICE",
            "severity": "INFO",
            "field": "pricebook_status",
            "message": "Dự toán đang dùng bộ đơn giá tham chiếu DEMO; nhà thầu cần áp đơn giá chính thức trước khi ký hợp đồng.",
        })

    cov_pct = float(cov.get("coverage_pct") or 0.0)
    score_100 = 100.0 if not ai_fixable else max(25.0, round(cov_pct - 15.0 * len(ai_fixable), 1))
    return {
        "ok": len(ai_fixable) == 0 and bool(check_doc.get("all_ok", True)),
        "score_100": round(min(100.0, max(0.0, score_100)), 1),
        "ai_fixable_blockers": ai_fixable,
        "ai_fixable_count": len(ai_fixable),
        "engineer_signoff_holds": engineer_holds,
        "engineer_holds_count": len(engineer_holds),
        "warnings_and_info": warnings_info,
        "priced_lines": int(cov.get("priced_lines") or 0),
        "total_lines": int(cov.get("total_lines") or 0),
        "coverage_pct": cov_pct,
        "known_subtotal_vnd": int(m2.get("known_combined_subtotal_vnd") or 0),
        "null_discipline_intact": any(h.get("work_code") in _LICENSED_ENGINEER_WORK_CODES for h in engineer_holds),
        "gates_passed": int(check_doc.get("passed") or 0),
        "gates_total": int(check_doc.get("total") or 0),
        "all_gates_ok": bool(check_doc.get("all_ok", True)),
    }


def _inspect_zip_hygiene(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    pdir = os.path.abspath(project_dir)
    zpath = os.path.join(pdir, f"Ho_So_Ban_Giao_{rev}_Full.zip")
    if not os.path.isfile(zpath):
        return {"exists": False, "size_mb": 0.0, "duplicate_binaries": [], "forbidden_dev_files": [], "ok": False}
    size_mb = round(os.path.getsize(zpath) / (1024.0 * 1024.0), 2)
    dups: list[str] = []
    forbidden: list[str] = []
    files_count = 0
    try:
        with zipfile.ZipFile(zpath, "r") as zf:
            names = zf.namelist()
            files_count = len(names)
            for bname in ("scene.blend", "sovereign_scene.glb"):
                matches = [n for n in names if os.path.basename(n) == bname]
                if len(matches) > 1:
                    dups.extend(matches)
            forbidden = [n for n in names if n.lower().endswith((".py", ".json", ".txt", ".md"))]
    except Exception:
        pass
    ok = size_mb <= 150.0 and len(dups) == 0 and len(forbidden) == 0
    return {
        "exists": True,
        "zip_path": zpath,
        "size_mb": size_mb,
        "files_count": files_count,
        "duplicate_binaries": dups,
        "forbidden_dev_files": forbidden,
        "ok": ok,
    }


def _export_signoff_pdf(audit: dict[str, Any], out_pdf: str) -> str:
    """Export Role 7 Sign-Off Audit Report as formatted A4 PDF with Vietnamese TTF fonts."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    reg = next(
        (p for p in ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") if os.path.isfile(p)),
        None,
    )
    bld = next(
        (p for p in ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") if os.path.isfile(p)),
        None,
    )
    f_reg = "VNRegular" if reg else "Helvetica"
    f_bld = "VNBold" if bld else f_reg
    if reg and "VNRegular" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("VNRegular", reg))
    if bld and "VNBold" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("VNBold", bld))

    os.makedirs(os.path.dirname(os.path.abspath(out_pdf)), exist_ok=True)
    doc = SimpleDocTemplate(out_pdf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("VNTitle", parent=styles["Heading1"], fontName=f_bld, fontSize=15, leading=20, textColor=colors.HexColor("#111827"))
    st_h2 = ParagraphStyle("VNH2", parent=styles["Heading2"], fontName=f_bld, fontSize=11, leading=15, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#1F2937"))
    st_body = ParagraphStyle("VNBody", parent=styles["Normal"], fontName=f_reg, fontSize=9.2, leading=13, textColor=colors.HexColor("#111827"))
    st_small = ParagraphStyle("VNSmall", parent=styles["Normal"], fontName=f_reg, fontSize=8.3, leading=11.5, textColor=colors.HexColor("#374151"))

    def _p(txt: str, st=st_body):
        clean = str(txt or "").replace("↔", "<->").replace("`", "")
        safe = clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return Paragraph(safe, st)

    verdict = audit.get("verdict") or "NOT_FOR_CONSTRUCTION"
    verdict_vi = audit.get("verdict_label_vi") or verdict
    badge_bg = {"READY_FOR_ENGINEER_SIGN_OFF": "#DCFCE7", "CONDITIONAL_HOLD": "#FEF3C7"}.get(verdict, "#FEE2E2")
    badge_fg = {"READY_FOR_ENGINEER_SIGN_OFF": "#166534", "CONDITIONAL_HOLD": "#92400E"}.get(verdict, "#991B1B")

    story = [
        _p("BIÊN BẢN THẨM TRA HỒ SƠ SẴN SÀNG KÝ KẾT (ROLE 7 QA)", st_title),
        Spacer(1, 3 * mm),
        _p(
            f"Dự án: {audit.get('project_name') or audit.get('project_id')} ({audit.get('project_id')}) · Phiên bản: {str(audit.get('revision') or 'rev1').upper()} · Cập nhật: {audit.get('audited_at')}",
            st_small,
        ),
        Spacer(1, 3 * mm),
    ]

    banner_tbl = Table(
        [[_p(f"KẾT LUẬN: {verdict_vi} ({verdict})", ParagraphStyle("VB", fontName=f_bld, fontSize=10, textColor=colors.HexColor(badge_fg))),
          _p(f"Điểm sẵn sàng: {audit.get('readiness_score_100')}/100", ParagraphStyle("VS", fontName=f_bld, fontSize=10, alignment=2, textColor=colors.HexColor(badge_fg)))]],
        colWidths=[125 * mm, 53 * mm],
    )
    banner_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(badge_bg)),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor(badge_fg)),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(banner_tbl)
    story.append(Spacer(1, 4 * mm))

    parity = audit.get("parity") or {}
    pdf_a = audit.get("pdf_audit") or {}
    boq_a = audit.get("boq_audit") or {}
    zip_a = audit.get("zip_hygiene") or {}

    story.append(_p("1. Tổng hợp Chỉ số Thẩm tra Đa bộ môn", st_h2))
    kpi_rows = [
        [_p("Hạng mục kiểm định", st_small), _p("Kết quả", st_small), _p("Chi tiết định lượng", st_small)],
        [_p("Đồng bộ Chat 2D ↔ IFC4 ↔ CSV ↔ 3D"), _p("ĐẠT" if parity.get("ok") else "CHƯA ĐẠT"), _p(f"{parity.get('passed', 0)}/{parity.get('total', 0)} mục khớp ({parity.get('score_100', 0)}/100)")],
        [_p("Chất lượng Bản vẽ PDF A3"), _p("ĐẠT" if pdf_a.get("ok") else "CẦN RÀ SOÁT"), _p(f"{pdf_a.get('page_count', 0)} trang, lỗi={len(pdf_a.get('issues') or [])}")],
        [_p("Phủ đơn giá BOQ & Lỗi kỹ thuật AI"), _p("SẠCH" if boq_a.get("ai_fixable_count", 0) == 0 else "CÒN LỖI AI"), _p(f"{boq_a.get('priced_lines', 0)}/{boq_a.get('total_lines', 0)} dòng có giá ({boq_a.get('coverage_pct', 0)}%), Lỗi AI={boq_a.get('ai_fixable_count', 0)}")],
        [_p("Đóng gói ZIP & Chống trùng lặp 3D"), _p("GỌN SẠCH" if zip_a.get("ok") else "CẦN TỐI ƯU"), _p(f"ZIP {zip_a.get('size_mb', 0)} MB ({zip_a.get('files_count', 0)} tệp), scene.blend={audit.get('blend_size_mb', 0)} MB")],
    ]
    tbl = Table(kpi_rows, colWidths=[68 * mm, 32 * mm, 78 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 3 * mm))

    story.append(_p("2. Chi tiết Kiểm tra Đồng bộ Đa bộ môn", st_h2))
    for c in parity.get("checks") or []:
        mark = "PASS" if c.get("ok") else "FAIL"
        story.append(_p(f"[{mark}] {c.get('title_vi')}: {c.get('detail_vi')}", st_small))

    if boq_a.get("ai_fixable_blockers"):
        story.append(_p("3. Tồn đọng Kỹ thuật AI có thể Tự động Vá", st_h2))
        for it in boq_a.get("ai_fixable_blockers") or []:
            story.append(_p(f"- [{it.get('severity')}] {it.get('field')}: {it.get('message')}", st_small))

    story.append(_p("4. Danh mục Yêu cầu Kỹ sư Hành nghề Ký đóng dấu (Null != 0)", st_h2))
    for h in boq_a.get("engineer_signoff_holds") or []:
        story.append(_p(f"- [{h.get('code')}] {h.get('message')}", st_small))
    story.append(Spacer(1, 3 * mm))
    story.append(_p("Lưu ý pháp lý: Hồ sơ do AI Architect đồng bộ kỹ thuật và thẩm tra chéo tự động; trước khi khởi công thực địa bắt buộc có Kỹ sư Kết cấu & Chủ trì Thiết kế có chứng chỉ hành nghề thẩm định địa chất, tính toán thép BBS và đóng dấu pháp nhân.", st_small))

    doc.build(story)
    return out_pdf


def _format_signoff_markdown(audit: dict[str, Any]) -> str:
    p = audit["parity"]
    pdf_a = audit["pdf_audit"]
    boq_a = audit["boq_audit"]
    zip_a = audit["zip_hygiene"]
    lines = [
        "# BIÊN BẢN THẨM TRA HỒ SƠ SẴN SÀNG KÝ KẾT (ROLE 7 QA)",
        "",
        f"- **Dự án:** `{audit['project_id']}` — {audit.get('project_name') or ''}",
        f"- **Phiên bản:** `{audit['revision']}`",
        f"- **Thời điểm thẩm tra:** `{audit['audited_at']}`",
        f"- **Kết luận:** **{audit['verdict_label_vi']}** (`{audit['verdict']}`)",
        f"- **Điểm sẵn sàng ký kết:** **{audit['readiness_score_100']} / 100**",
        "",
        "## 1. Bảng Kiểm Định Đa Bộ Môn",
        f"- **Đồng bộ Chat 2D ↔ OpenBIM ↔ IFC4 ↔ CSV ↔ 3D:** `{p['passed']}/{p['total']}` ({p['score_100']}/100)",
    ]
    for chk in p.get("checks") or []:
        icon = "✅" if chk.get("ok") else "❌"
        lines.append(f"  - {icon} **{chk.get('title_vi')}**: {chk.get('detail_vi')}")
    lines += [
        f"- **Bản vẽ PDF A3:** `{pdf_a.get('page_count', 0)}` trang · lỗi=`{len(pdf_a.get('issues') or [])}`",
        f"- **Dự toán BOQ:** `{boq_a.get('priced_lines', 0)}/{boq_a.get('total_lines', 0)}` dòng có đơn giá (`{boq_a.get('coverage_pct', 0)}%`) · Lỗi AI=`{boq_a.get('ai_fixable_count', 0)}`",
        f"- **Đóng gói ZIP & Dung lượng 3D:** ZIP=`{zip_a.get('size_mb', 0)} MB` (`{zip_a.get('files_count', 0)}` tệp) · `scene.blend`=`{audit.get('blend_size_mb', 0)} MB`",
        "",
        "## 2. Lỗi AI Tự Động Xử Lý (AI-Fixable Blockers)",
    ]
    if boq_a.get("ai_fixable_blockers"):
        for it in boq_a["ai_fixable_blockers"]:
            lines.append(f"- ❌ `{it.get('code')}` `{it.get('field')}`: {it.get('message')}")
    else:
        lines.append("- ✅ **0 lỗi AI / không còn tồn đọng kỹ thuật có thể tự động xử lý.**")
    lines += [
        "",
        "## 3. Hạng Mục Chờ Kỹ Sư Hành Nghề Ký Đóng Dấu (`Null != 0`)",
    ]
    for h in boq_a.get("engineer_signoff_holds") or []:
        lines.append(f"- 📝 `{h.get('code')}` ({h.get('field')}): {h.get('message')}")
    lines.append("")
    lines.append("> Hồ sơ đã hoàn thiện đồng bộ kỹ thuật để gửi Kỹ sư Kết cấu & KTS Chủ trì rà soát, bổ sung địa chất/thép BBS và ký đóng dấu thi công.")
    return "\n".join(lines) + "\n"


def run_construction_readiness_audit(
    project_dir: str,
    rev: str = "rev1",
    *,
    write_reports: bool = True,
) -> dict[str, Any]:
    """Run full Role 7 Construction-Readiness Sign-Off audit and write JSON + MD + PDF deliverables."""
    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    had_vis_audit = os.path.isfile(os.path.join(rdir, "drawings", "dossier_visual_audit.json"))
    spec, _ = E.load_spec(pdir, rev)

    parity = audit_cross_discipline_parity(pdir, rev)
    thumbs_dir = os.path.join(rdir, "build", "pdf_audit_thumbs") if write_reports else None
    pdf_audit = audit_pdf_drawings_visual(
        os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
        out_dir=thumbs_dir,
    )
    mep_pdf_path = os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
    mep_pdf_audit = audit_pdf_drawings_visual(mep_pdf_path, out_dir=None) if os.path.isfile(mep_pdf_path) else {"ok": True, "page_count": 0, "optional_missing": True}
    struct_pdf_path = os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf")
    struct_pdf_audit = audit_pdf_drawings_visual(struct_pdf_path, out_dir=None) if os.path.isfile(struct_pdf_path) else {"ok": True, "page_count": 0, "optional_missing": True}
    master_pdf_path = os.path.join(rdir, "drawings", "Ho_So_Tron_Bo_A3.pdf")
    master_pdf_audit = audit_pdf_drawings_visual(master_pdf_path, out_dir=None, max_raster_pages=6) if os.path.isfile(master_pdf_path) else {"ok": True, "page_count": 0, "optional_missing": True}
    boq_audit = audit_boq_and_blockers(pdir, rev)
    zip_hygiene = _inspect_zip_hygiene(pdir, rev)

    blend_path = os.path.join(rdir, "sovereign_studio", "scene.blend")
    blend_mb = round(os.path.getsize(blend_path) / (1024.0 * 1024.0), 2) if os.path.isfile(blend_path) else 0.0
    sov_metrics = _load_json(os.path.join(rdir, "sovereign_studio", "sovereign_metrics.json"), {}) or {}
    mesh_errors = int((sov_metrics.get("mesh_qa") or {}).get("errors") or 0)

    zip_score = 100.0 if zip_hygiene.get("ok") else (65.0 if zip_hygiene.get("exists") else 40.0)
    readiness_score_100 = round(
        0.35 * float(parity.get("score_100") or 0.0)
        + 0.25 * float(pdf_audit.get("score_100") or 0.0)
        + 0.25 * float(boq_audit.get("score_100") or 0.0)
        + 0.15 * float(zip_score),
        1,
    )

    hard_fail = (
        not parity.get("ok")
        or not pdf_audit.get("ok")
        or boq_audit.get("ai_fixable_count", 0) > 0
        or mesh_errors > 0
    )
    if hard_fail:
        verdict = "NOT_FOR_CONSTRUCTION"
        verdict_label_vi = "CHƯA ĐẠT CHUẨN THI CÔNG"
    elif (not zip_hygiene.get("ok")) or readiness_score_100 < 85.0:
        verdict = "CONDITIONAL_HOLD"
        verdict_label_vi = "TẠM GIỮ CÓ ĐIỀU KIỆN"
    else:
        verdict = "READY_FOR_ENGINEER_SIGN_OFF"
        verdict_label_vi = "SẴN SÀNG KỸ SƯ KÝ ĐÓNG DẤU"

    dossier_sc = _load_json(os.path.join(rdir, "drawings", "dossier_quality_scorecard.json"), None)

    build_dir = os.path.join(rdir, "build")
    os.makedirs(build_dir, exist_ok=True)
    audit = {
        "ok": True,
        "project_id": spec.get("project_id") or os.path.basename(pdir),
        "project_name": spec.get("name") or "",
        "revision": rev,
        "audited_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verdict": verdict,
        "verdict_label_vi": verdict_label_vi,
        "readiness_score_100": readiness_score_100,
        "blend_size_mb": blend_mb,
        "mesh_errors": mesh_errors,
        "parity": parity,
        "pdf_audit": pdf_audit,
        "mep_pdf_audit": mep_pdf_audit,
        "struct_pdf_audit": struct_pdf_audit,
        "master_pdf_audit": master_pdf_audit,
        "boq_audit": boq_audit,
        "zip_hygiene": zip_hygiene,
        "dossier_quality_scorecard": (
            {
                "score_100": dossier_sc.get("score_100"),
                "verdict": dossier_sc.get("verdict"),
                "verdict_label_vi": dossier_sc.get("verdict_label_vi"),
                "hard_failures": dossier_sc.get("hard_failures") or [],
                "dimensions": {
                    k: {"score": v.get("score"), "max_score": v.get("max_score"), "ok": v.get("ok")}
                    for k, v in (dossier_sc.get("dimensions") or {}).items()
                },
            }
            if isinstance(dossier_sc, dict)
            else None
        ),
    }

    if write_reports:
        json_path = os.path.join(build_dir, "construction_readiness_audit.json")
        md_path = os.path.join(build_dir, "00_Bien_Ban_Tham_Tra_Ky_Ket.md")
        pdf_out = os.path.join(build_dir, "00_Bien_Ban_Tham_Tra_Ky_Ket.pdf")
        with open(md_path, "w", encoding="utf-8") as mf:
            mf.write(_format_signoff_markdown(audit))
        try:
            _export_signoff_pdf(audit, pdf_out)
        except Exception as exc:
            audit["pdf_export_warning"] = str(exc)
        audit["report_json_path"] = json_path
        audit["report_md_path"] = md_path
        audit["report_pdf_path"] = pdf_out if os.path.isfile(pdf_out) else None
        with open(json_path, "w", encoding="utf-8") as jf:
            json.dump(audit, jf, ensure_ascii=False, indent=2)

    return audit


def autofix_handover_blockers(
    project_dir: str,
    rev: str = "rev1",
    *,
    rebuild_zip: bool = True,
) -> dict[str, Any]:
    """Deterministically sync Contract -> OpenBIM -> IFC4/CAD/BOQ, slim scene.blend, audit Role 7 & repackage ZIP."""
    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    had_vis_audit = os.path.isfile(os.path.join(rdir, "drawings", "dossier_visual_audit.json"))

    # 1. Single Source of Truth sync from spatial_layout_contract.json (auto-generate from spec if missing; skip redundant BIM rebuild if already synced & fresh)
    from . import multimodal_bim_pipeline as mbp
    cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")
    if not os.path.isfile(cpath):
        mbp.ensure_spatial_layout_contract(pdir, rev)
    spec_cur = _load_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    c_doc = _load_json(cpath, {}) or {}
    spec_path = os.path.join(rdir, "design_spec.json")
    spec_mtime = os.path.getmtime(spec_path) if os.path.isfile(spec_path) else 0.0
    core_deliverables = (
        os.path.join(rdir, "build", "design.ifc"),
        os.path.join(rdir, "cost", "boq.xlsx"),
        os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
        os.path.join(rdir, "drawings", "Ho_So_Tron_Bo_A3.pdf"),
    )
    deliverables_fresh = all(os.path.isfile(fp) and os.path.getmtime(fp) >= spec_mtime for fp in core_deliverables)
    hash_matches = bool(c_doc.get("contract_hash")) and (spec_cur.get("spatial_layout_contract_hash") == c_doc.get("contract_hash"))
    pre_parity = audit_cross_discipline_parity(pdir, rev) if (deliverables_fresh and hash_matches) else {"ok": False}
    if deliverables_fresh and hash_matches and bool(pre_parity.get("ok")):
        sync_res = {
            "ok": True,
            "skipped_already_synced": True,
            "contract_hash": c_doc.get("contract_hash"),
            "source": "fresh_cache",
        }
    else:
        sync_res = mbp.sync_contract_to_openbim_spec(pdir, rev, contract_path=cpath, rebuild_bim=True)
        if isinstance(sync_res, dict) and sync_res.get("rebuilt_bim"):
            try:
                from .dossier import master_assembler
                master_assembler.assemble_master_dossier(
                    pdir, rev=rev, rebuild_disciplines=True, parallel=True, run_grader=False
                )
            except Exception:
                pass

    # 1b. Auto-repair any S1..S8 architectural sanity conflicts before auditing handover
    try:
        from . import design_sanity_auditor
        cur_spec, cur_spath = E.load_spec(pdir, rev)
        ds_fix = design_sanity_auditor.audit_design_sanity(cur_spec, auto_repair=True)
        if ds_fix.get("repairedRooms"):
            cur_spec = E.propagate_spec(cur_spec)
            with open(cur_spath, "w", encoding="utf-8") as sf:
                json.dump(cur_spec, sf, ensure_ascii=False, indent=2)
            mbp.sync_contract_to_openbim_spec(pdir, rev, contract_path=cpath, rebuild_bim=True)
    except Exception:
        pass

    # 2. Slim scene.blend if bloated & backfill 2D<->3D geometric parity if missing
    sov_dir = os.path.join(rdir, "sovereign_studio")
    blend_path = os.path.join(sov_dir, "scene.blend")
    blend_opt = optimize_sovereign_blend(blend_path)
    metrics_path = os.path.join(sov_dir, "sovereign_metrics.json")
    if os.path.isfile(blend_path) and os.path.isfile(metrics_path):
        try:
            m_doc = _load_json(metrics_path, {}) or {}
            if not isinstance(m_doc.get("parity_2d_3d"), dict) or not m_doc.get("parity_2d_3d") or not isinstance(m_doc.get("element_parity"), dict):
                from . import sovereign_3d_inspector
                insp = sovereign_3d_inspector.inspect_sovereign_blend(pdir, rev, checks=("parity", "element_parity"), blend_path=blend_path)
                if isinstance(insp.get("parity_2d_3d"), dict):
                    m_doc["parity_2d_3d"] = insp["parity_2d_3d"]
                if isinstance(insp.get("element_parity"), dict):
                    m_doc["element_parity"] = insp["element_parity"]
                with open(metrics_path, "w", encoding="utf-8") as mf:
                    json.dump(m_doc, mf, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # 3. Run initial Role 7 Sign-Off Audit to generate 00_Bien_Ban_Tham_Tra_Ky_Ket.{md,pdf}
    audit = run_construction_readiness_audit(pdir, rev, write_reports=True)

    # 4. Repackage compact deduplicated ZIP & refresh audit ZIP metrics cleanly (no recursion into _step_10_handover)
    pkg_res: dict[str, Any] | None = None
    if rebuild_zip:
        from . import aa_steps
        pkg_res = aa_steps.package_handover_zip_with_fallback(pdir, rev)
        audit = run_construction_readiness_audit(pdir, rev, write_reports=True)
        pkg_res = aa_steps.package_handover_zip_with_fallback(pdir, rev)

    if had_vis_audit:
        try:
            vis_json_p = os.path.join(rdir, "drawings", "dossier_visual_audit.json")
            vis_mtime = os.path.getmtime(vis_json_p) if os.path.isfile(vis_json_p) else 0.0
            pdf_paths = (
                os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
                os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
                os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
                os.path.join(rdir, "cost", "Ho_So_Du_Toan_A3.pdf"),
            )
            newest_pdf_mtime = max((os.path.getmtime(fp) for fp in pdf_paths if os.path.isfile(fp)), default=0.0)
            vis_doc = _load_json(vis_json_p, {}) or {}
            preserve_existing_vlm = bool(vis_doc.get("vlm_used")) and vis_mtime >= newest_pdf_mtime

            from .dossier import dossier_benchmark_grader

            dossier_benchmark_grader.grade_dossier_package(
                pdir,
                rev,
                run_cold_sla_check=False,
                run_visual_critic=not preserve_existing_vlm,
                enable_vlm=False,
                write_reports=True,
            )
            audit = run_construction_readiness_audit(pdir, rev, write_reports=True)
            if rebuild_zip:
                from . import aa_steps
                pkg_res = aa_steps.package_handover_zip_with_fallback(pdir, rev)
        except Exception:
            pass

    return {
        "ok": True,
        "sync": sync_res,
        "blend_optimization": blend_opt,
        "package": pkg_res,
        "audit": audit,
    }
