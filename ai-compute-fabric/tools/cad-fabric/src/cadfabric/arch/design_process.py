"""Professional design process with explicit roles (RACI) and per-step evidence, as a design office runs it.

Stages follow Vietnamese practice (nhiệm vụ TK -> TK sơ bộ -> TK cơ sở -> TK kỹ thuật/bản vẽ thi công -> phát hành),
mapped to RIBA Plan of Work 2020 and AIA phases. Every step names who does it (R), who is accountable and signs (A),
who is consulted (C), what the machine (CadFabric) does for it, the files it must produce and the gates that must pass.

Status is derived from evidence on disk, never asserted:
  THIẾU_DỮ_LIỆU   input that only a human/survey can supply is absent (e.g. geotechnical report)
  THIẾU_ĐẦU_RA    an output file of the step does not exist
  CỔNG_TRƯỢT      a gate of the step failed
  CHỜ_NGƯỜI       a human-only step with no recorded evidence
  MÁY_XONG_CHỜ_KÝ machine work done and gates pass, the accountable professional has not signed this spec hash
  ĐÃ_KÝ           signed in approvals.json for the current spec SHA-256
A stage is only "HOÀN THÀNH" when every step is ĐÃ_KÝ (or machine-complete for steps that need no signature).
"""
import json
import os

ROLES = {
    "CDT": ("Chủ đầu tư", "Client", "human"),
    "CNDA": ("Chủ nhiệm đồ án", "Project Director", "human"),
    "KTS_CT": ("KTS chủ trì", "Lead Architect", "human"),
    "KS_KC": ("KS kết cấu", "Structural Engineer", "human"),
    "KS_ME": ("KS cơ điện (điện/nước/ĐHKK)", "MEP Engineer", "human"),
    "KS_PCCC": ("KS PCCC", "Fire Engineer", "human"),
    "QS": ("KS định giá (QS)", "Quantity Surveyor", "human"),
    "BIM_C": ("Điều phối BIM", "BIM Coordinator", "human"),
    "KCS": ("Kiểm soát chất lượng nội bộ", "Internal QA / Checker", "human"),
    "KHAO_SAT": ("Đơn vị khảo sát", "Surveyor / Geotechnical", "human"),
    "CF": ("CadFabric (máy)", "CadFabric pipeline", "machine"),
}

# approvals.json role keys: the 4 release roles of engine.REQUIRED_APPROVAL_ROLES + optional process roles
SIGN_ROLE = {"KTS_CT": "architect", "KS_KC": "structural", "KS_ME": "mep", "QS": "qs",
             "CDT": "client", "KS_PCCC": "fire", "KCS": "qa_internal", "CNDA": "project_director", "BIM_C": "bim"}

STAGES = [
    ("G0", "Chuẩn bị & Nhiệm vụ thiết kế", "RIBA 0–1 · AIA Pre-design"),
    ("G1", "Thiết kế ý tưởng / sơ bộ", "RIBA 2 · AIA SD"),
    ("G2", "Thiết kế cơ sở (phối hợp bộ môn)", "RIBA 3 · AIA DD"),
    ("G3", "Thiết kế kỹ thuật / bản vẽ thi công", "RIBA 4 · AIA CD"),
    ("G4", "Kiểm soát chất lượng & phát hành", "RIBA 4→5 · AIA CD issue"),
]

# id, stage, name, R, A, C, machine work, outputs (relative to revision dir), gates, evidence key
STEPS = [
    ("S0.1", "G0", "Lập nhiệm vụ thiết kế: công năng, quy mô, ngân sách", "KTS_CT", "CDT", ["CNDA", "QS"],
     "nl_planner: dịch đề bài → DesignSpec (chương trình, số tầng, typology)", ["design_spec.json"], [], "brief"),
    ("S0.2", "G0", "Khảo sát địa hình & địa chất công trình", "KHAO_SAT", "CDT", ["KS_KC"],
     "— (máy không thay được khảo sát; móng chỉ là giả định)", [], [], "geotech"),
    ("S0.3", "G0", "Chỉ giới, khoảng lùi, mật độ (quy hoạch)", "KTS_CT", "CNDA", ["CDT"],
     "Gate A4 khối bao theo quy tắc khu đất", [], ["A4_site_envelope"], None),
    ("S1.1", "G1", "Phân tích khu đất, vi khí hậu, hướng nắng gió", "KTS_CT", "CNDA", [],
     "tropical_climate: hướng, lam, thông gió", [], ["A5_tropical_climate"], None),
    ("S1.2", "G1", "Phương án so sánh (≥ 2 phương án) & chủ đầu tư chọn", "KTS_CT", "CDT", ["QS", "KS_KC"],
     "optioneering: CP-SAT/Pareto các phương án", ["options_comparison.json"], [], "options"),
    ("S1.3", "G1", "Phối cảnh ý tưởng trình chủ đầu tư", "KTS_CT", "CDT", [],
     "Blender Cycles: phối cảnh/video", ["renders"], [], None),
    ("S2.1", "G2", "Mặt bằng công năng, lõi, giao thông đứng, cửa & cầu thang", "KTS_CT", "CNDA", ["KS_PCCC"],
     "Gates A1–A3 (liên thông, khoảng trống, thang)", [], ["A1_topology_and_circulation", "A2_clearance_and_door_swing", "A3_stair_and_headroom"], None),
    ("S2.2", "G2", "Kết cấu sơ bộ: lưới cột, tiết diện theo tải, móng", "KS_KC", "KS_KC", ["KTS_CT"],
     "struct_presize: A=k·N/Rb, dầm L/12, sàn L/35, móng/cọc — GIẢ ĐỊNH", [], ["A8_structural_presize"], None),
    ("S2.3", "G2", "PCCC & an toàn sinh mạng (thoát nạn, thang chữa cháy, sprinkler)", "KS_PCCC", "KS_PCCC", ["KTS_CT", "KS_ME"],
     "life_safety + báo cháy: thang chống khói, thang máy chữa cháy, WC theo số người", [], ["D1_fire_safety_egress", "H1_life_safety_occupancy"], None),
    ("S2.4", "G2", "Cơ điện sơ bộ: cấp thoát nước, điện, chống sét, ĐHKK", "KS_ME", "KS_ME", ["KTS_CT"],
     "mep_router / elec_router / subsystems", [], ["A6_ifc_ids_and_mep_ports", "D2_lightning_and_earthing", "D3_hvac_ventilation", "D4_plumbing_grease_pressure"], None),
    ("S2.5", "G2", "Khái toán / dự toán sơ bộ", "QS", "QS", ["CDT"],
     "qto_engine + cost_vn (Null ≠ 0 cho hạng mục thiếu dữ liệu)", ["cost/estimate.json"], [], None),
    ("S3.1", "G3", "Phối hợp liên bộ môn trên mô hình BIM (va chạm, thông thủy)", "BIM_C", "CNDA", ["KTS_CT", "KS_KC", "KS_ME"],
     "IFC4 + gate C1: cột không xuyên kính/cửa, thông thủy dưới dầm", ["build/design.ifc"], ["C1_cross_discipline_coordination"], None),
    ("S3.2", "G3", "Hồ sơ bản vẽ KT/KC/ME đúng tỷ lệ chuẩn", "KTS_CT", "CNDA", ["KS_KC", "KS_ME"],
     "drawings_2d / drawings_mep_struct: tỷ lệ thật + thước tỷ lệ, lề tờ", ["drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf"], ["SHEETS_MARGIN"], None),
    ("S3.3", "G3", "Chi tiết cấu tạo (STEP/B-rep)", "KTS_CT", "KTS_CT", [],
     "detail_brep: chi tiết thang, lan can, cửa", ["build/details"], [], None),
    ("S3.4", "G3", "Bóc khối lượng & BOQ chi tiết", "QS", "QS", ["KTS_CT"],
     "qto_engine: khối lượng từ IFC, BOQ xlsx", ["cost/boq.xlsx"], [], None),
    ("S4.1", "G4", "Kiểm soát chất lượng nội bộ (KCS) toàn bộ hồ sơ", "KCS", "CNDA", ["KTS_CT", "KS_KC", "KS_ME", "KS_PCCC"],
     "Chạy lại toàn bộ cổng; báo cáo 8 bước", ["build/check_report.json"], ["ALL"], None),
    ("S4.2", "G4", "Ký phát hành hồ sơ thi công (4 chữ ký bắt buộc)", "CNDA", "CNDA", ["CDT"],
     "approvals.json gắn SHA-256 của spec; AI không được ký", [], [], "release"),
]

NO_SIGN_NEEDED = {"S0.3", "S1.1", "S1.3", "S3.3"}  # covered by the stage owner's later signature


def distinct_options(cands: list) -> int:
    """Options count only if their measured outcome differs (an option that only changes its label is not an option)."""
    sigs = set()
    for c in cands or []:
        st = c.get("structure") or {}
        sigs.add((round(float(c.get("gfa_m2") or 0)), round(float(c.get("nla_m2") or 0)),
                  round(float(c.get("front_hall_f1_m2") or 0)), int(c.get("dining_seat_capacity") or 0),
                  int(st.get("columns_per_typical_floor") or 0), round(float(st.get("frame_concrete_m3") or 0))))
    return len(sigs)


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _exists(rdir: str, rel: str) -> bool:
    p = os.path.join(rdir, rel)
    if os.path.isdir(p):
        return any(not n.startswith(".") for n in os.listdir(p))
    return os.path.isfile(p)


def _exists_output(rdir: str, rel: str) -> bool:
    """Check step deliverable in `rdir`, falling back to `rev1` for options comparison on derived revisions."""
    if _exists(rdir, rel):
        return True
    if rel == "options_comparison.json":
        rev1_dir = os.path.join(os.path.dirname(os.path.abspath(rdir)), "rev1")
        if _exists(rev1_dir, rel):
            return True
    return False


def evaluate_design_process(rdir: str, spec: dict, check_data: dict, visual_judge: dict = None, approvals: dict = None) -> dict:
    gates = {g["gate"]: bool(g.get("ok")) for g in (check_data or {}).get("results") or []}
    if visual_judge is not None:
        gates["SHEETS_MARGIN"] = not (visual_judge.get("sheet_margin_issues") or [])
    if approvals is None:
        approvals = _load_json(os.path.join(rdir, "approvals.json")) or {}
    cur_hash = approvals.get("current_spec_sha256")
    signed = {r for r, a in (approvals.get("approvals") or {}).items() if cur_hash and (a or {}).get("spec_sha256") == cur_hash}
    opts = _load_json(os.path.join(rdir, "options_comparison.json")) or _load_json(os.path.join(os.path.dirname(rdir), "rev1", "options_comparison.json"))

    steps = []
    for sid, stg, name, R, A, C, machine, outputs, gate_ids, evidence in STEPS:
        missing_out = [o for o in outputs if not _exists_output(rdir, o)]
        if gate_ids == ["ALL"]:
            relevant = dict(gates)
        else:
            relevant = {g: gates[g] for g in gate_ids if g in gates}
        failed = [g for g, ok in relevant.items() if not ok]
        note = ""
        status = None
        if evidence == "geotech" and not (spec.get("geotech") or spec.get("geotechnical_report")):
            status, note = "THIẾU_DỮ_LIỆU", "Chưa có hồ sơ khảo sát địa chất → móng/cọc chỉ là giả định, cốt thép Null ≠ 0"
        elif evidence == "brief" and not (spec.get("name") and spec.get("storeys")):
            status = "THIẾU_ĐẦU_RA"
        elif evidence == "options":
            cands = (opts or {}).get("candidates") or (opts or {}).get("options") or []
            n_opt = len(cands)
            n_dist = distinct_options(cands)
            if n_dist < 2:
                status = "THIẾU_ĐẦU_RA"
                note = f"{n_opt} phương án nhưng chỉ {n_dist} khác nhau thực sự (cùng NLA/diện tích/chỉ tiêu)"
            else:
                note = f"{n_dist}/{n_opt} phương án khác nhau thực sự"
        elif evidence == "release":
            missing = approvals.get("missing_roles") or ["architect", "structural", "mep", "qs"]
            status = "ĐÃ_KÝ" if approvals.get("is_construction_released") and cur_hash else "CHỜ_NGƯỜI"
            note = "Thiếu chữ ký: " + ", ".join(missing) if status != "ĐÃ_KÝ" else "Đủ 4 chữ ký cho spec hiện tại"
        if status is None:
            if missing_out:
                status, note = "THIẾU_ĐẦU_RA", "Thiếu: " + ", ".join(missing_out)
            elif failed:
                status, note = "CỔNG_TRƯỢT", "Trượt: " + ", ".join(failed)
            elif sid in NO_SIGN_NEEDED:
                status = "MÁY_XONG"
            elif SIGN_ROLE.get(A) in signed:
                status = "ĐÃ_KÝ"
            else:
                status = "MÁY_XONG_CHỜ_KÝ"
                note = note or f"Chờ {ROLES[A][0]} ký (approve --role {SIGN_ROLE.get(A, '?')})"
        steps.append({"id": sid, "stage": stg, "name": name, "R": R, "A": A, "C": C, "machine": machine,
                      "outputs": outputs, "gates": sorted(relevant), "status": status, "note": note})

    stages = []
    current = None
    for gid, gname, std in STAGES:
        sts = [s for s in steps if s["stage"] == gid]
        done = all(s["status"] in ("ĐÃ_KÝ", "MÁY_XONG") for s in sts)
        machine_ready = all(s["status"] in ("ĐÃ_KÝ", "MÁY_XONG", "MÁY_XONG_CHỜ_KÝ") for s in sts)
        st = "HOÀN THÀNH" if done else ("MÁY XONG — CHỜ KÝ DUYỆT" if machine_ready else "CÒN VIỆC")
        if current is None and not done:
            current = gid
        stages.append({"id": gid, "name": gname, "std": std, "status": st,
                       "blockers": [f"{s['id']} {s['status']}" for s in sts if s["status"] not in ("ĐÃ_KÝ", "MÁY_XONG")]})

    todo = {}
    for s in steps:
        if s["status"] in ("ĐÃ_KÝ", "MÁY_XONG"):
            continue
        who = s["A"] if s["status"] == "MÁY_XONG_CHỜ_KÝ" else s["R"]
        todo.setdefault(who, []).append(f"{s['id']} {s['name']} — {s['note'] or s['status']}")
    return {
        "project_id": spec.get("project_id"),
        "spec_sha256": cur_hash,
        "current_stage": current or "DONE",
        "stages": stages,
        "steps": steps,
        "todo_by_role": todo,
        "roles": {k: {"vi": v[0], "en": v[1], "kind": v[2]} for k, v in ROLES.items()},
        "principle": "Máy làm phần lặp & kiểm tra; con người chịu trách nhiệm & ký. Không bước nào được coi là xong khi chưa có chữ ký người có chứng chỉ.",
    }


def render_process_markdown(proc: dict) -> str:
    L = [f"# Quy trình thiết kế & phân vai — {proc.get('project_id')}", "",
         f"> {proc['principle']}", "",
         f"**Giai đoạn hiện tại:** {proc['current_stage']}", "", "## 1. Các giai đoạn", "",
         "| GĐ | Tên | Chuẩn tham chiếu | Trạng thái | Vướng |", "|---|---|---|---|---|"]
    for s in proc["stages"]:
        L.append(f"| {s['id']} | {s['name']} | {s['std']} | {s['status']} | {'; '.join(s['blockers']) or '—'} |")
    L += ["", "## 2. Các bước, vai trò (RACI) & bằng chứng", "",
          "| Bước | Việc | R (làm) | A (chịu trách nhiệm/ký) | C (tham vấn) | Máy làm gì | Trạng thái | Ghi chú |",
          "|---|---|---|---|---|---|---|---|"]
    R = proc["roles"]
    for s in proc["steps"]:
        L.append(f"| {s['id']} | {s['name']} | {R[s['R']]['vi']} | {R[s['A']]['vi']} | {', '.join(R[c]['vi'] for c in s['C']) or '—'} | {s['machine']} | {s['status']} | {s['note'] or '—'} |")
    L += ["", "## 3. Ma trận RACI theo vai", ""]
    keys = [k for k in R if k != "CF"]
    L.append("| Bước | " + " | ".join(R[k]["vi"] for k in keys) + " |")
    L.append("|---|" + "---|" * len(keys))
    for s in proc["steps"]:
        cells = []
        for k in keys:
            v = ("R" if s["R"] == k else "") + ("A" if s["A"] == k else "") + ("C" if k in s["C"] else "")
            cells.append(v or "")
        L.append(f"| {s['id']} | " + " | ".join(cells) + " |")
    L += ["", "## 4. Việc tiếp theo của từng vai", ""]
    for who, items in proc["todo_by_role"].items():
        L.append(f"**{R[who]['vi']}**")
        L += [f"- {it}" for it in items]
        L.append("")
    return "\n".join(L)


def write_design_process(rdir: str, spec: dict, check_data: dict, visual_judge: dict = None) -> dict:
    proc = evaluate_design_process(rdir, spec, check_data, visual_judge)
    bd = os.path.join(rdir, "build")
    os.makedirs(bd, exist_ok=True)
    jp, mp = os.path.join(bd, "quy_trinh_thiet_ke.json"), os.path.join(bd, "Quy_Trinh_Thiet_Ke_Phan_Vai.md")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(proc, f, ensure_ascii=False, indent=2)
    with open(mp, "w", encoding="utf-8") as f:
        f.write(render_process_markdown(proc))
    return {"process": proc, "json_path": jp, "markdown_path": mp}
