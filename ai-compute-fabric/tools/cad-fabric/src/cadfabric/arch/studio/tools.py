"""Whitelisted studio tools. A pipeline step can only call a tool registered here, with parameters checked against
its schema, so editing the pipeline (UI or JSON) never runs arbitrary code.

Every tool reads the revision on disk and returns markups (phiếu góp ý):
  {"severity": BLOCKER|MAJOR|MINOR|INFO, "title_vi", "evidence", "gate", "targets": [element ids],
   "needs": "machine"|"human", "proposed_patch": {"operations": [...]} | None}
Tools never invent engineering values: a machine patch only comes from an existing deterministic proposer.
"""
import json
import os

SEVERITIES = ("BLOCKER", "MAJOR", "MINOR", "INFO")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def role_owned_gates(pipeline: dict, role: str, all_gates: list) -> list:
    """Gates a role answers for: explicit `owned_gates` in the pipeline role, else the R role of the design-process
    steps. The chair also takes every gate nobody in this pipeline owns, so no failed gate is lost."""
    from ..design_process import STEPS
    roles = {r["id"]: r for r in pipeline.get("roles") or []}

    def owned(rid):
        if isinstance(roles.get(rid, {}).get("owned_gates"), list):
            return list(roles[rid]["owned_gates"])
        return sorted({g for s in STEPS if s[3] == rid for g in s[8] if g != "ALL"})

    mine = set(owned(role))
    if role == (pipeline.get("arbitration") or {}).get("chair"):
        claimed = {g for rid in roles for g in owned(rid)}
        mine |= {g for g in all_gates if g not in claimed}
    return sorted(mine)


def t_gate_review(ctx, params):
    chk = _load(os.path.join(ctx["rdir"], "build", "check_report.json"))
    if not chk:
        return [{"severity": "BLOCKER", "title_vi": "Chưa có check_report.json — revision chưa được build/kiểm tra", "needs": "machine",
                 "evidence": "build/check_report.json không tồn tại", "gate": None, "targets": []}]
    results = chk.get("results") or []
    all_g = [r.get("gate") for r in results]
    gates = params.get("gates", "owned")
    want = role_owned_gates(ctx["pipeline"], ctx["role"], all_g) if gates == "owned" else ([gates] if isinstance(gates, str) else list(gates))
    sev = params.get("severity", "MAJOR")
    out = []
    for r in results:
        if r.get("gate") in want and not r.get("ok"):
            iss = r.get("issues") or []
            out.append({"severity": sev, "gate": r["gate"], "needs": "human",
                        "title_vi": f"{r['gate']} trượt: {r.get('summary') or r.get('title') or ''}"[:300],
                        "evidence": "; ".join(str(i) for i in iss[:6])[:600], "targets": []})
    missing = [g for g in want if g not in all_g]
    if missing and gates != "owned":
        out.append({"severity": "MINOR", "gate": None, "needs": "machine", "targets": [],
                    "title_vi": f"Cổng không có trong báo cáo: {', '.join(missing)}", "evidence": "check_report.json"})
    return out


def t_wc_core_proposal(ctx, params):
    p = _load(os.path.join(ctx["rdir"], "build", "de_xuat_mo_rong_wc_patch.json"))
    info = _load(os.path.join(ctx["rdir"], "build", "de_xuat_mo_rong_wc.json")) or {}
    ops = (p or {}).get("operations") or []
    if not ops:
        return []
    targets = sorted({str(o.get("target_id")) for o in ops if o.get("target_id")})
    return [{"severity": "BLOCKER", "gate": "H1_life_safety_occupancy", "needs": "machine",
             "title_vi": f"Đề xuất nới lõi WC ({len(ops)} thao tác) để đủ xí theo số người",
             "evidence": json.dumps({k: info.get(k) for k in ("status", "storeys") if k in info}, ensure_ascii=False)[:600],
             "targets": targets, "proposed_patch": {"operations": ops}}]


def t_missing_inputs(ctx, params):
    out = []
    spec = ctx["spec"]
    for what in params.get("inputs") or []:
        if what == "geotech" and not (spec.get("geotech") or spec.get("geotechnical_report")):
            out.append({"severity": "MAJOR", "gate": None, "needs": "human", "targets": [],
                        "title_vi": "Chưa có báo cáo khảo sát địa chất — móng/cọc chỉ là giả định",
                        "evidence": "Nhập bằng: cadfabric arch geotech --template ... rồi --file ... (KHAO_SAT ký)"})
        elif what == "pricebook":
            pb = _load(os.path.join(ctx["project_dir"], "pricebook.json"))
            if not pb or not pb.get("source_id"):
                out.append({"severity": "MAJOR", "gate": None, "needs": "human", "targets": [],
                            "title_vi": "Chưa có bảng giá công ty có nguồn & ngày hiệu lực",
                            "evidence": "Tạo mẫu: cadfabric arch prices-template --project ... --rev ..."})
    return out


def t_null_cost_items(ctx, params):
    est = _load(os.path.join(ctx["rdir"], "cost", "estimate.json"))
    if not est:
        return [{"severity": "MAJOR", "gate": None, "needs": "machine", "targets": [], "title_vi": "Chưa có dự toán estimate.json",
                 "evidence": "cost/estimate.json không tồn tại"}]
    items = ((est.get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items")) or []
    if not items:
        return []
    by_code = {}
    for it in items:
        by_code.setdefault(it.get("work_code") or "?", []).append(it.get("element_id"))
    n = int(params.get("max_items", 30))
    cov = est.get("coverage") or {}
    return [{"severity": "MAJOR", "gate": None, "needs": "human", "targets": [],
             "title_vi": f"{len(by_code)} mã công việc chưa có giá ({len(items)} dòng; phủ giá {cov.get('coverage_pct')}%) — tổng dự toán chưa khép",
             "evidence": ", ".join(sorted(by_code))[:600] if len(by_code) <= n else ", ".join(sorted(by_code)[:n]) + " …"}]


def t_archviz_review(ctx, params):
    qa = _load(os.path.join(ctx["rdir"], "archviz", "reports", "qa_report.json"))
    if not qa:
        return [{"severity": "INFO", "gate": None, "needs": "machine", "targets": [], "title_vi": "Chưa chạy diễn họa ArchViz cho revision này",
                 "evidence": "cadfabric arch archviz --project ... --rev ... --shots 01_,04,05_interior"}]
    out = []
    for g in (qa.get("gates") or {}).get("gates") or []:
        st = g.get("status") or ("PASS" if g.get("ok") else "FAIL")
        if st != "PASS":
            out.append({"severity": "MAJOR" if st == "FAIL" else "MINOR", "gate": g["gate"], "needs": "machine" if st == "FAIL" else "human",
                        "title_vi": f"{g['gate']} {st}: {g.get('summary', '')}"[:300], "evidence": "; ".join(map(str, (g.get("issues") or [])[:5]))[:500], "targets": []})
    cov = qa.get("asset_coverage") or _load(os.path.join(ctx["rdir"], "archviz", "reports", "asset_coverage.json")) or {}
    for cat in cov.get("blocked") or []:
        out.append({"severity": "MINOR", "gate": None, "needs": "human", "targets": [],
                    "title_vi": f"Thư viện thiếu nhóm asset '{cat}' có giấy phép — cần duyệt nguồn", "evidence": "reports/asset_coverage.json"})
    crit = qa.get("visual_critic_100pt") or {}
    if crit.get("total_score_100") is not None and not crit.get("meets_target"):
        out.append({"severity": "MINOR", "gate": None, "needs": "machine", "targets": [],
                    "title_vi": f"Điểm critic {crit.get('total_score_100')}/100 < mục tiêu {crit.get('target_score_100')}",
                    "evidence": "; ".join((crit.get("remaining_limitations_vi") or [])[:4])[:500]})
    return out


def t_office_checklist(ctx, params):
    from ..practice_learning import review_checklist
    return [{"severity": "INFO", "gate": it.get("topic"), "needs": "human", "targets": [],
             "title_vi": f"Mục rà soát văn phòng: {it['text_vi']}", "evidence": f"duyệt bởi {it.get('approved_by')}"} for it in review_checklist()]


def t_process_status(ctx, params):
    proc = _load(os.path.join(ctx["rdir"], "build", "quy_trinh_thiet_ke.json"))
    if not proc:
        from ..design_process import evaluate_design_process
        proc = evaluate_design_process(ctx["rdir"], ctx["spec"], _load(os.path.join(ctx["rdir"], "build", "check_report.json")) or {})
    out = []
    for s in proc.get("steps") or []:
        if s["status"] not in ("ĐÃ_KÝ", "MÁY_XONG"):
            out.append({"severity": "INFO", "gate": None, "needs": "human", "targets": [],
                        "title_vi": f"{s['id']} {s['name']} — {s['status']}", "evidence": s.get("note") or "", "assignee": s["A"] if s["status"] == "MÁY_XONG_CHỜ_KÝ" else s["R"]})
    return out


# id -> (function, param schema {name: (type, default, description)}, description)
REGISTRY = {
    "gate_review": (t_gate_review, {"gates": ((str, list), "owned", "'owned' hoặc danh sách cổng"), "severity": (str, "MAJOR", "mức độ khi trượt")},
                    "Đọc check_report.json, ra phiếu cho các cổng vai này phụ trách bị trượt"),
    "wc_core_proposal": (t_wc_core_proposal, {}, "Đưa đề xuất nới lõi WC (SpecPatch do máy tính) vào họp"),
    "missing_inputs": (t_missing_inputs, {"inputs": (list, [], "geotech | pricebook")}, "Báo dữ liệu chỉ người cung cấp được còn thiếu"),
    "null_cost_items": (t_null_cost_items, {"max_items": (int, 30, "số mã liệt kê tối đa")}, "Hạng mục dự toán chưa có giá (Null ≠ 0)"),
    "archviz_review": (t_archviz_review, {}, "Cổng G01–G10, thư viện asset & điểm critic của diễn họa"),
    "office_checklist": (t_office_checklist, {}, "Mục rà soát văn phòng đã duyệt (học từ dự án trước)"),
    "process_status": (t_process_status, {}, "Bước nào trong quy trình đang chờ người ký / thiếu dữ liệu"),
}


def describe() -> dict:
    return {tid: {"description_vi": d, "params": {k: {"type": ([t.__name__ for t in v[0]] if isinstance(v[0], tuple) else v[0].__name__), "default": v[1], "description_vi": v[2]}
                                                   for k, v in schema.items()}} for tid, (_fn, schema, d) in REGISTRY.items()}
