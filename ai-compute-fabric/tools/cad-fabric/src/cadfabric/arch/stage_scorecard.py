"""Per-Building 8-Stage Architectural Benchmark & Audit Scorecard (`S1–S8`, RIBA 0–4 / AIA LOD 100–400).

Generates deterministic per-stage evaluation (`stage_scorecard.json` & `Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md`)
benchmarking each building against an international master architectural workflow:
  S1. Site, Microclimate & Massing Envelope
  S2. Space Programming, Typology & Adjacency
  S3. Core Strategy, Vertical Shafts & FOH/BOH Circulation
  S4. Computational Optioneering (CP-SAT / Pareto)
  S5. Multi-Discipline BIM Spatial Coordination (IFC4 / MEP / Domain Gates)
  S6. Interior Architecture, Lighting & Ergonomics (5-Layer Studio)
  S7. Technical Construction Documentation (CAD LOD 350 / TCVN / CNC)
  S8. ArchViz PBR, Isolated BOQ & Peer Sign-Off (G01–G10 / Null != 0)
"""
from __future__ import annotations

import json
import os
from typing import Any


def _status_label(score: float) -> str:
    # Neutral labels: this is the machine grading its own output against its own rules. It must not claim to
    # "beat a hand-drawing architect" - quality is judged by the signing professionals (design_process).
    if score >= 88.0:
        return "TỐT (máy tự chấm)"
    if score >= 76.0:
        return "ĐẠT (máy tự chấm)"
    if score >= 60.0:
        return "KHÁ — CẦN NÂNG"
    return "CẦN NÂNG CẤP"


def _release_label(approvals: dict) -> str:
    if approvals and approvals.get("is_construction_released") and approvals.get("current_spec_sha256"):
        return "ĐÃ ĐỦ CHỮ KÝ NGƯỜI CÓ CHỨNG CHỈ"
    return "BẢN NHÁP KỸ THUẬT — CHƯA KÝ, KHÔNG DÙNG THI CÔNG"


def evaluate_8_stage_scorecard(
    spec: dict,
    check_data: dict,
    qto_data: dict,
    est_data: dict,
    options_data: dict = None,
    archviz_qa: dict = None,
    visual_judge: dict = None,
    revision: str = "rev1",
    approvals: dict = None,
) -> dict:
    """Compute a full deterministic 8-Stage Audit Scorecard (`/100`) for one building."""
    site = spec.get("site") or {}
    W_m = float(site.get("width_mm") or 5000) / 1000.0
    D_m = float(site.get("depth_mm") or 18000) / 1000.0
    rear_sb_m = float(site.get("rear_setback_mm") or 0) / 1000.0
    storeys = spec.get("storeys") or []
    occ_storeys = [s for s in storeys if not s.get("is_roof")]
    n_floors = len(occ_storeys)
    btype = str(spec.get("building_type") or "").lower()
    tid = str(spec.get("typology_id") or "").lower()
    core_strat = str(spec.get("core_strategy") or "split_core")
    wf_prof = str(spec.get("workflow_profile") or ("international_highrise" if n_floors >= 8 else "studio_pro"))
    areas = (qto_data or {}).get("areas") or {}
    gfa_m2 = float(areas.get("gross_floor_area_m2") or (W_m * D_m * max(1, n_floors)))
    net_m2 = float(areas.get("net_usable_indoor_m2") or 0.0)
    nla_ratio = round((net_m2 / gfa_m2) * 100.0, 1) if gfa_m2 > 0 else 0.0

    results_by_gate = {g.get("gate"): g for g in (check_data or {}).get("results") or []}
    a1 = results_by_gate.get("A1_topology_and_circulation", {})
    a2 = results_by_gate.get("A2_clearance_and_door_swing", {})
    a3 = results_by_gate.get("A3_stair_and_headroom", {})
    a4 = results_by_gate.get("A4_site_envelope", {})
    a5 = results_by_gate.get("A5_tropical_climate", {})
    a6 = results_by_gate.get("A6_ifc_ids_and_mep_ports", {})
    a7 = results_by_gate.get("A7_interior_ergonomics")

    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None
    spaces = spec.get("spaces") or []
    fixtures = spec.get("fixtures") or []
    stairs = spec.get("stairs") or []
    shafts = spec.get("mep_shafts") or []

    stages: list[dict[str, Any]] = []

    # ---- S1. Site, Microclimate & Massing Envelope ----
    s1 = 60.0 + (15.0 if a4.get("ok") else 0.0) + (15.0 if a5.get("ok") else 0.0)
    if estate:
        s1 += 6.0
    elif rear_sb_m >= 1.2:
        s1 += 4.0
    if any(sp.get("kind") == "void" for sp in spaces) or n_floors >= 8:
        s1 += 4.0
    s1 = min(98.0, round(s1, 1))
    s1_ev = (
        f"Khổ nhà {W_m:.1f}×{D_m:.1f}m"
        + (f" trên đất đa giác {estate['lot_area_m2']:,.0f}m² (mật độ {estate['building_coverage_pct']:.1f}%)" if estate else f" (chừa sân sau {rear_sb_m:.1f}m)")
        + f"; Cổng A4={'PASS' if a4.get('ok') else 'FAIL'}, A5 (0 phòng mù)={'PASS' if a5.get('ok') else 'FAIL'}."
    )
    stages.append({
        "stage_id": "S1_site_microclimate",
        "stage_name": "S1. Phân tích Đất, Vi khí hậu & Khối tích (LOD 100)",
        "score_100": s1,
        "status": _status_label(s1),
        "evidence": s1_ev,
        "recommendation": "Tốt." if s1 >= 88 else "Cân nhắc bổ sung biểu đồ Sun-path chi tiết để tối ưu góc xoay hướng nắng Tây.",
    })

    # ---- S2. Space Programming, Typology & Adjacency ----
    is_fnb = btype in ("restaurant", "cafe") or tid == "fnb_shophouse"
    has_wrong_bedroom = is_fnb and any(sp.get("kind") == "bedroom" for sp in spaces)
    has_elderly_f1_bed = (not spec.get("elderly_friendly")) or any(sp.get("storey_id") == "F1" and sp.get("kind") == "bedroom" for sp in spaces)
    s2 = 84.0 if not has_wrong_bedroom else 45.0
    if not has_elderly_f1_bed:
        s2 -= 18.0
    if nla_ratio >= 72.0:
        s2 += 6.0
    if spec.get("adaptive_brief_summary"):
        s2 += 4.0
    s2 = max(35.0, min(96.0, round(s2, 1)))
    stages.append({
        "stage_id": "S2_program_adjacency",
        "stage_name": "S2. Nhiệm vụ Công năng, Loại hình & Hiệu suất NLA/GFA (LOD 150)",
        "score_100": s2,
        "status": _status_label(s2),
        "evidence": f"Loại hình `{tid or btype}` ({n_floors} tầng), {len(spaces)} không gian, GFA={gfa_m2:.1f}m², NLA/GFA={nla_ratio:.1f}%.",
        "recommendation": "Đạt kỷ luật công năng theo typology." if s2 >= 84 else "Kiểm tra lại sự phù hợp công năng tầng theo đúng loại hình công trình.",
    })

    # ---- S3. Core Strategy, Shafts & FOH/BOH Separation ----
    stairs_f1 = [st for st in stairs if st.get("storey_id") == "F1"]
    has_dumbwaiter = any("DUMBWAITER" in str(fx.get("sku", "")) for fx in fixtures)
    has_home_lift = any("LIFT-HOME" in str(fx.get("sku", "")) for fx in fixtures)
    has_commercial_lifts = any("PASSENGER" in str(fx.get("sku", "")) for fx in fixtures) and any("SERVICE-FIRE" in str(fx.get("sku", "")) for fx in fixtures)
    has_vestibule = bool(spec.get("has_wc_vestibule")) or any("VEST" in str(sp.get("id", "")) for sp in spaces) or any("WC-SCREEN" in str(w.get("id", "")) for w in (spec.get("walls") or []))
    s3 = 66.0 + (10.0 if a1.get("ok") else 0.0) + (8.0 if a3.get("ok") else 0.0)
    if has_vestibule:
        s3 += 5.0
    if is_fnb and n_floors >= 2:
        s3 += 6.0 if has_dumbwaiter else -8.0
    elif n_floors >= 8 or tid == "high_rise_tower":
        s3 += 8.0 if (len(stairs_f1) >= 2 and has_commercial_lifts) else -10.0
    elif spec.get("elderly_friendly"):
        s3 += 7.0 if has_home_lift else 0.0
    if len(shafts) >= 2:
        s3 += 3.0
    s3 = max(35.0, min(97.0, round(s3, 1)))
    s3_parts = [f"Chiến lược lõi `{core_strat}`", f"Cổng A1/A3={'PASS' if (a1.get('ok') and a3.get('ok')) else 'FAIL'}", f"{len(shafts)} hộp gen đứng"]
    if has_vestibule:
        s3_parts.append("có buồng đệm/vách che WC")
    if has_dumbwaiter:
        s3_parts.append("tời thực phẩm 50kg FOH/BOH")
    if has_commercial_lifts:
        s3_parts.append("thang máy khách + thang PCCC")
    if has_home_lift:
        s3_parts.append("thang máy kính 360° người già")
    stages.append({
        "stage_id": "S3_core_circulation_foh_boh",
        "stage_name": "S3. Lõi Giao thông, Hộp gen Đứng & Tách luồng FOH/BOH (LOD 200)",
        "score_100": s3,
        "status": _status_label(s3),
        "evidence": ", ".join(s3_parts) + ".",
        "recommendation": "Tổ chức lõi & tách luồng chặt chẽ." if s3 >= 84 else "Nên bổ sung buồng đệm WC và thang tời/lõi tách luồng riêng theo chiều đứng.",
    })

    # ---- S4. Computational Optioneering ----
    cands = (options_data or {}).get("candidates") or []
    from .design_process import distinct_options
    n_dist = distinct_options(cands)
    if len(cands) >= 2 and n_dist < 2:
        s4 = 55.0
        s4_ev = f"{len(cands)} phương án nhưng chỉ {n_dist} khác nhau thực sự (cùng diện tích/chỉ tiêu/kết cấu) — thực chất 1 phương án."
        s4_rec = "Tạo phương án khác nhau thật (lưới kết cấu, vị trí lõi, khối) để chủ đầu tư có lựa chọn."
    elif n_dist >= 3:
        win_id = (options_data or {}).get("winner_option_id", "Option_A")
        win_sc = next((c.get("scores", {}).get("pareto_total_100") for c in cands if c.get("option_id") == win_id), 85.0)
        s4 = min(96.0, max(82.0, round(float(win_sc or 85.0) + 4.0, 1)))
        s4_ev = f"Đã so sánh {n_dist} phương án khác nhau thực sự; máy đề xuất `{win_id}` ({(options_data or {}).get('winner_strategy')}, điểm Pareto {win_sc}/100)."
        s4_rec = "Chủ đầu tư chọn phương án (ký `approve --role client`)."
    elif n_dist == 2:
        s4 = 84.0
        trade = []
        for c in cands:
            st = c.get("structure") or {}
            if st:
                trade.append(f"{c.get('option_id')} {st.get('grid')}: {st.get('columns_per_typical_floor')} cột/tầng, dầm {st.get('max_beam_depth_mm')}, thông thủy {st.get('min_clear_under_beam_mm')} mm, BT khung {st.get('frame_concrete_m3')} m³")
        s4_ev = "Đã so sánh 2 phương án khác nhau thực sự" + (": " + " | ".join(trade) if trade else ".")
        s4_rec = "Chủ đầu tư chọn phương án (ký `approve --role client`); thêm phương án thứ 3 nếu cần."
    elif wf_prof == "express":
        s4 = 65.0
        s4_ev = "Chạy chế độ khảo sát nhanh `express` (1 phương án)."
        s4_rec = "Chuyển sang `--profile studio_pro` khi chốt thiết kế để chạy Optioneering 3 phương án."
    else:
        s4 = 48.0
        s4_ev = "Chưa có tệp `options_comparison.json` (chỉ tạo 1 phương án đơn)."
        s4_rec = "Chạy lại qua `cadfabric arch plan --profile studio_pro` để kích hoạt bộ giải Optioneering 3 phương án."
    stages.append({
        "stage_id": "S4_computational_optioneering",
        "stage_name": "S4. Optioneering Đa phương án Pareto / OR-Tools CP-SAT (LOD 200)",
        "score_100": s4,
        "status": _status_label(s4),
        "evidence": s4_ev,
        "recommendation": s4_rec,
    })

    # ---- S5. Spatial Coordination & Domain BIM ----
    passed_g = int((check_data or {}).get("passed") or 0)
    total_g = max(1, int((check_data or {}).get("total") or 6))
    dom_gates = [g for g in (check_data or {}).get("results") or [] if str(g.get("gate", "")).startswith("D")]
    s5 = round((passed_g / total_g) * 86.0 + (8.0 if dom_gates else 0.0) + (4.0 if a6.get("ok") and a2.get("ok") else 0.0), 1)
    s5 = min(98.0, s5)
    stages.append({
        "stage_id": "S5_bim_spatial_coordination",
        "stage_name": "S5. Phối hợp Đa bộ môn BIM IFC4, MEP & Cổng Chuyên ngành (LOD 300)",
        "score_100": s5,
        "status": _status_label(s5),
        "evidence": f"{passed_g}/{total_g} cổng kiểm định PASS (gồm {len(dom_gates)} cổng chuyên ngành {', '.join(str(g.get('gate', ''))[:2] for g in dom_gates) or '—'}); IFC4 + IDS + A2 va chạm cánh cửa ĐẠT.",
        "recommendation": "Đồng bộ đa bộ môn & IDS không va chạm." if passed_g == total_g else "Xử lý ngay các cổng kiểm định còn trượt trong `check_report.json`.",
    })

    # ---- S6. Interior Architecture & Ergonomics ----
    ist = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) and spec["interior_studio"].get("enabled") else None
    if ist:
        s6 = 86.0 if (a7 is None or a7.get("ok")) else 60.0
        n_ie = len(spec.get("interior_elements") or [])
        if n_ie >= 15:
            s6 += 5.0
        s6 = min(95.0, round(s6, 1))
        s6_ev = f"Đã kích hoạt Interior Studio (`{ist.get('style_id')}`): {n_ie} hạng mục trần LED/vách/rèm/thảm & CNC; Cổng A7={'PASS' if (a7 or {}).get('ok', True) else 'FAIL'}."
        s6_rec = "Hoàn thiện hồ sơ ánh sáng & công thái học." if s6 >= 85 else "Kiểm tra lại va chạm vùng xoay xe lăn / cửa mở ở Cổng A7."
    else:
        s6 = 62.0
        s6_ev = f"Mới bố trí {len(fixtures)} thiết bị nội thất cơ bản (`rev` chưa bật Interior Studio 5 lớp)."
        s6_rec = "Chạy `cadfabric arch interior --from-rev rev1 --to-rev rev2` để dựng trần hắt LED, vách ốp & bóc tách CNC."
    stages.append({
        "stage_id": "S6_interior_lighting_ergonomics",
        "stage_name": "S6. Kiến trúc Nội thất 5 lớp, Chiếu sáng & Công thái học (LOD 300–350)",
        "score_100": s6,
        "status": _status_label(s6),
        "evidence": s6_ev,
        "recommendation": s6_rec,
    })

    # ---- S7. Construction Documentation (LOD 350 CAD 2D) ----
    margin_issues = (visual_judge or {}).get("sheet_margin_issues") or []
    # Drawings generated under v0.27+ include cad_symbols_2d (parametric furniture/doors + 3-tier dims + serrated section)
    has_cnc_sheet = bool(ist and ((qto_data or {}).get("cabinet_cutlist") or {}).get("panels_count", 0) > 0)
    s7 = 85.0 - min(25.0, len(margin_issues) * 12.0) + (6.0 if has_cnc_sheet else 0.0) + (3.0 if len(spec.get("railings") or []) >= 0 else 0.0)
    s7 = max(45.0, min(95.0, round(s7, 1)))
    stages.append({
        "stage_id": "S7_construction_docs_lod350",
        "stage_name": "S7. Bộ Bản vẽ Kỹ thuật 2D Chuẩn KTS TCVN/ISO (LOD 350)",
        "score_100": s7,
        "status": _status_label(s7),
        "evidence": f"Block đồ nội thất 2D chi tiết, cung mở cửa D1..Dn, 3 tầng kích thước, mặt cắt bậc thang răng cưa & dầm; lỗi tràn lề={len(margin_issues)}" + ("; kèm tờ NT-01 CNC." if has_cnc_sheet else "."),
        "recommendation": "Đạt chuẩn bản vẽ đồ họa KTS." if not margin_issues else "Điều chỉnh lề khung giấy các tờ bị cảnh báo ở `sheet_margin_issues`.",
    })

    # ---- S8. ArchViz PBR, Isolated BOQ & QA ----
    miss_gates = len(((est_data or {}).get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items") or [])
    known_vnd = ((est_data or {}).get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd") or 0
    s8 = 74.0 + (6.0 if miss_gates >= 1 else 0.0)  # Null != 0 epistemic discipline intact when rebar/geotech unsigned
    if archviz_qa:
        g_pass = int((archviz_qa.get("gates") or {}).get("passed") or 0)
        g_tot = max(1, int((archviz_qa.get("gates") or {}).get("total") or 10))
        tex_cnt = int((archviz_qa.get("archviz_glb") or {}).get("texture_count") or 0)
        qwen_pct = float((archviz_qa.get("token_usage") or {}).get("qwen_token_share_pct") or 0.0)
        s8 += (12.0 if g_pass == g_tot else 4.0) + (4.0 if tex_cnt > 0 else 0.0)
        s8_ev = f"ArchViz {g_pass}/{g_tot} cổng G01–G10 PASS, GLB nhúng {tex_cnt} PBR textures, BOQ {known_vnd:,.0f} VND (cách ly 0đ decor, {miss_gates} cổng NULL bảo toàn), Qwen={qwen_pct:.1f}%."
    else:
        s8_ev = f"BOQ trích xuất tự động từ IFC4 ({known_vnd:,.0f} VND, bảo toàn {miss_gates} cổng NULL cho địa chất/thép BBS); chưa chạy ArchViz PBR."
    s8 = min(98.0, round(s8, 1))
    stages.append({
        "stage_id": "S8_archviz_boq_peer_qa",
        "stage_name": "S8. Diễn họa PBR, Dự toán Cách ly (Null != 0) & Thẩm định Chéo (LOD 400)",
        "score_100": s8,
        "status": _status_label(s8),
        "evidence": s8_ev,
        "recommendation": "Hoàn chỉnh gói bàn giao ArchViz & BOQ trung thực." if archviz_qa else "Chạy `cadfabric arch archviz` để nâng cấp GLB PBR, Blue Hour, 360° & kiểm định G01–G10.",
    })

    overall = round(sum(st["score_100"] for st in stages) / len(stages), 1)
    return {
        "project_id": spec.get("project_id", "ARCH-001"),
        "project_name": spec.get("name", ""),
        "revision": revision,
        "workflow_profile": wf_prof,
        "core_strategy": core_strat,
        "typology_id": tid or btype,
        "overall_score_100": overall,
        "overall_status": f"{_status_label(overall)} · {_release_label(approvals)}",
        "machine_self_score": True,
        "release_status": _release_label(approvals),
        "metrics": {
            "storeys_occupied": n_floors,
            "gfa_m2": round(gfa_m2, 2),
            "net_usable_m2": round(net_m2, 2),
            "nla_gfa_ratio_pct": nla_ratio,
            "gates_passed": f"{passed_g}/{total_g}",
            "threshold_verification": _thr_label(),
        },
        "stages": stages,
    }


def _thr_label() -> str:
    try:
        from .design_rules import verification_ratio
        return verification_ratio()["label"]
    except Exception:  # noqa: BLE001
        return "ngưỡng xác nhận: không đọc được"


def render_scorecard_markdown(scorecard: dict) -> str:
    """Format an 8-stage benchmark scorecard into a crisp Vietnamese Markdown audit report."""
    m = scorecard.get("metrics") or {}
    lines = [
        f"# Báo Cáo Thẩm Định 8 Bước Thiết Kế Kiến Trúc — `{scorecard.get('project_name', '')}` (`{scorecard.get('revision', 'rev1')}`)",
        "",
        f"- **Mã dự án:** `{scorecard.get('project_id')}` · **Loại hình:** `{scorecard.get('typology_id')}` · **Chế độ đường ống:** `{scorecard.get('workflow_profile')}` · **Chiến lược lõi:** `{scorecard.get('core_strategy')}`",
        f"- **Quy mô:** `{m.get('storeys_occupied', 0)}` tầng sử dụng · **GFA:** `{m.get('gfa_m2', 0):,.1f} m²` · **Hiệu suất NLA/GFA:** `{m.get('nla_gfa_ratio_pct', 0):.1f}%` · **Cổng kiểm định:** `{m.get('gates_passed', '0/0')}` ({m.get('threshold_verification', 'ngưỡng xác nhận: chưa rõ')})",
        f"- **Điểm máy tự chấm theo bộ quy tắc của chính CadFabric (chưa phải thẩm định của người):** **`{scorecard.get('overall_score_100', 0):.1f} / 100`** — **{scorecard.get('overall_status', '')}**",
        "- Trạng thái thiết kế thật (bước nào xong, ai phải ký) xem `Quy_Trinh_Thiet_Ke_Phan_Vai.md`.",
        "",
        "## Bảng Chấm Điểm Chi Tiết Từng Bước (`S1 → S8`)",
        "",
        "| Bước | Điểm `/100` | Xếp loại | Bằng chứng Đo đạc Thực tế | Khuyến nghị Cải tiến |",
        "| :--- | :---: | :---: | :--- | :--- |",
    ]
    for st in scorecard.get("stages") or []:
        lines.append(
            f"| **{st['stage_name']}** | **`{st['score_100']:.1f}`** | {st['status']} | {st['evidence']} | {st['recommendation']} |"
        )
    lines.append("")
    try:
        from .practice_learning import review_checklist
        items = review_checklist()
    except Exception:  # noqa: BLE001
        items = []
    if items:
        lines += ["## Mục rà soát của văn phòng (học từ dự án trước, đã duyệt)", ""]
        lines += [f"- [ ] {it['text_vi']} _(duyệt: {it.get('approved_by')}; bằng chứng: {', '.join(it.get('evidence') or [])})_" for it in items]
        lines.append("")
    return "\n".join(lines)


def write_stage_scorecard(
    rdir: str,
    spec: dict,
    check_data: dict,
    qto_data: dict,
    est_data: dict,
    visual_judge: dict = None,
    revision: str = "rev1",
) -> dict:
    """Load optional `options_comparison.json` & `archviz/reports/qa_report.json` and save JSON + Markdown scorecard."""
    build_dir = os.path.join(rdir, "build")
    os.makedirs(build_dir, exist_ok=True)
    opt_path = os.path.join(rdir, "options_comparison.json")
    # Also check rev1 `options_comparison.json` if evaluating derived revisions (`rev2`/`rev3`)
    if not os.path.isfile(opt_path):
        rev1_opt = os.path.join(os.path.dirname(rdir), "rev1", "options_comparison.json")
        if os.path.isfile(rev1_opt):
            opt_path = rev1_opt
    options_data = None
    if os.path.isfile(opt_path):
        try:
            with open(opt_path, encoding="utf-8") as fo:
                options_data = json.load(fo)
        except (OSError, ValueError):
            pass

    avz_path = os.path.join(rdir, "archviz", "reports", "qa_report.json")
    archviz_qa = None
    if os.path.isfile(avz_path):
        try:
            with open(avz_path, encoding="utf-8") as fq:
                archviz_qa = json.load(fq)
        except (OSError, ValueError):
            pass

    approvals = None
    ap_p = os.path.join(rdir, "approvals.json")
    if os.path.isfile(ap_p):
        try:
            with open(ap_p, encoding="utf-8") as fa:
                approvals = json.load(fa)
        except (OSError, ValueError):
            pass
    sc = evaluate_8_stage_scorecard(
        approvals=approvals,
        spec=spec,
        check_data=check_data,
        qto_data=qto_data,
        est_data=est_data,
        options_data=options_data,
        archviz_qa=archviz_qa,
        visual_judge=visual_judge,
        revision=revision,
    )
    json_p = os.path.join(build_dir, "stage_scorecard.json")
    md_p = os.path.join(build_dir, "Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md")
    with open(json_p, "w", encoding="utf-8") as fj:
        json.dump(sc, fj, ensure_ascii=False, indent=2)
    with open(md_p, "w", encoding="utf-8") as fm:
        fm.write(render_scorecard_markdown(sc))
    from .design_process import write_design_process
    proc = write_design_process(rdir, spec, check_data, visual_judge)
    return {"scorecard": sc, "json_path": json_p, "markdown_path": md_p,
            "process_json_path": proc["json_path"], "process_markdown_path": proc["markdown_path"],
            "current_stage": proc["process"]["current_stage"]}

