"""Professional-grade steps added to the architecture flow: site intake, code check with clause status, drawing register +
design narrative, and the human decision gate. Pure stdlib: they read files of the revision and write one report each.
Rule of this module: the machine PREPARES and CHECKS; it never signs, never declares compliance, never fills a number the
user did not supply (a missing figure is reported as missing, not defaulted)."""
import csv
import datetime
import hashlib
import json
import os
import re

from .. import tunables
from . import data_needs as DN

_STD = re.compile(r"(?:TCVN|QCVN)\s?\d+(?:[.-]\d+)*(?::\d{4})?(?:/[A-Za-zĐđ]+)?(?:\s?SĐ\s?\d+:\d{4})?")


def _rd(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _wr(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _rdir(pd, rev):
    return os.path.join(os.path.abspath(pd), "revisions", rev)


def _spec(pd, rev):
    d = _rd(os.path.join(_rdir(pd, rev), "design_spec.json"))
    if not isinstance(d, dict):
        raise ValueError("không đọc được design_spec.json của " + rev)
    return d


def _area_m2(rect):
    return max(0.0, float(rect[2])) * max(0.0, float(rect[3])) / 1e6


def spec_sha(spec: dict) -> str:
    from . import engine as E
    return E.spec_sha256(spec)


# ================================================================ site
def site_metrics(spec: dict) -> dict:
    """Plot and building figures computed from the spec (the same method is written into the report)."""
    site = spec.get("site") or {}
    w, d = float(site.get("width_mm") or 0), float(site.get("depth_mm") or 0)
    area = w * d / 1e6
    storeys = [s for s in spec.get("storeys") or [] if str(s.get("id")).upper() != "ROOF"]
    ids = [s["id"] for s in storeys]
    slabs = [x for x in spec.get("slabs") or [] if x.get("storey_id") in ids]
    per = {}
    for x in slabs:
        per[x["storey_id"]] = per.get(x["storey_id"], 0.0) + _area_m2(x["rect_mm"])
    ground = min(storeys, key=lambda s: s.get("elevation_mm", 0))["id"] if storeys else None
    foot = per.get(ground, 0.0)
    gfa = sum(per.values())
    gslabs = [x["rect_mm"] for x in slabs if x.get("storey_id") == ground]
    front = min((r[1] for r in gslabs), default=None)
    rear = (d - max(r[1] + r[3] for r in gslabs)) if gslabs else None
    return {"site_area_m2": round(area, 2), "footprint_m2": round(foot, 2), "gfa_m2": round(gfa, 2), "floors": len(storeys),
            "coverage_pct": round(foot / area * 100, 1) if area else None, "far": round(gfa / area, 2) if area else None,
            "front_setback_mm": front, "rear_setback_mm": round(rear) if rear is not None else None,
            "method": "diện tích sàn của các tầng (không kể mái) từ design_spec.slabs; mật độ = sàn tầng thấp nhất / diện tích đất; hệ số sử dụng = tổng sàn / diện tích đất"}


def build_site_intake(pd: str, rev: str) -> dict:
    spec = _spec(pd, rev)
    m = site_metrics(spec)
    pl = DN.load_planning(pd)
    survey = DN._files(pd, "site_survey")
    rows = []

    def row(key, label, actual, limit, kind):
        if limit is None:
            rows.append({"key": key, "label": label, "actual": actual, "limit": None, "result": "chua_co_chi_tieu"})
            return
        ok = (actual is not None) and (actual <= limit if kind == "max" else actual >= limit)
        rows.append({"key": key, "label": label, "actual": actual, "limit": limit, "kind": kind, "result": "dat" if ok else "vuot"})

    row("mat_do", "Mật độ xây dựng (%)", m["coverage_pct"], pl.get("mat_do_xd_max_pct"), "max")
    row("he_so_sd", "Hệ số sử dụng đất (lần)", m["far"], pl.get("he_so_su_dung_max"), "max")
    row("tang_cao", "Số tầng", m["floors"], pl.get("tang_cao_max"), "max")
    row("lui_truoc", "Khoảng lùi trước (mm)", m["front_setback_mm"], pl.get("khoang_lui_truoc_mm"), "min")
    row("lui_sau", "Khoảng lùi sau (mm)", m["rear_setback_mm"], pl.get("khoang_lui_sau_mm"), "min")
    viol = [r for r in rows if r["result"] == "vuot"]
    nolim = [r for r in rows if r["result"] == "chua_co_chi_tieu"]
    site = spec.get("site") or {}
    doc = {"schema": "cadfabric.site_intake.v1", "revision": rev, "spec_sha256": spec_sha(spec),
           "site": {"name": site.get("name"), "width_mm": site.get("width_mm"), "depth_mm": site.get("depth_mm"), "status": site.get("status"),
                    "north_angle_deg": site.get("north_angle_deg")},
           "metrics": m, "planning_source": pl.get("nguon"), "checks": rows, "violations": [r["key"] for r in viol],
           "survey_files": survey,
           "provenance": {"planning": "đã nhập" if pl else "CHƯA CÓ — kiểm ranh/khoảng lùi dùng số mặc định",
                          "survey": "%d tệp" % len(survey) if survey else "CHƯA CÓ — móng/cọc là giả định",
                          "site_status": site.get("status")},
           "verdict": ("VƯỢT CHỈ TIÊU: " + ", ".join(r["label"] for r in viol)) if viol else
                      ("chưa đối chiếu được %d chỉ tiêu (chưa có số quy hoạch)" % len(nolim) if nolim else "đạt toàn bộ chỉ tiêu quy hoạch đã nhập")}
    return doc


def step_site(pd, rev, p, log):
    doc = build_site_intake(pd, rev)
    _wr(os.path.join(_rdir(pd, rev), "site", "site_intake.json"), doc)
    m = doc["metrics"]
    log("📐 đất %.1f m² · sàn tầng 1 %.1f m² · mật độ %s%% · hệ số SD %s · %d tầng" % (m["site_area_m2"], m["footprint_m2"], m["coverage_pct"], m["far"], m["floors"]))
    for r in doc["checks"]:
        if r["result"] == "vuot":
            log("   ✗ %s: %s > chỉ tiêu %s" % (r["label"], r["actual"], r["limit"]) if r["kind"] == "max" else "   ✗ %s: %s < chỉ tiêu %s" % (r["label"], r["actual"], r["limit"]))
    items = DN.for_step(DN.needs(pd, rev), "site")
    for x in items:
        log("📥 cần dữ liệu: %s — %s" % (x["title_vi"], x["detail"]))
    return {"verdict": doc["verdict"], "violations": doc["violations"], "metrics": m, "needs_open": [x["id"] for x in items]}


# ================================================================ codecheck
def build_codecheck(pd: str, rev: str) -> dict:
    rd = _rdir(pd, rev)
    rep = _rd(os.path.join(rd, "build", "check_report.json"))
    if not isinstance(rep, dict) or not isinstance(rep.get("results"), list):
        if isinstance(rep, list):
            rep = {"results": rep}
        else:
            raise ValueError("chưa có build/check_report.json (chạy bước build trước)")
    spec = _spec(pd, rev)
    from .design_rules import load_design_rules
    src = load_design_rules().get("_sources") or {}
    ver = {k for k, (_s, st) in src.items() if str(st).upper() == "VERIFIED"}
    unver = sorted(set(src) - ver)
    rows = []
    for r in rep["results"]:
        title = str(r.get("title") or "")
        rows.append({"gate": r.get("gate"), "title": title, "ok": bool(r.get("ok")), "standards": sorted(set(m.strip() for m in _STD.findall(title))),
                     "issues": list(r.get("issues") or [])[:12], "issues_total": len(r.get("issues") or [])})
    failed = [x for x in rows if not x["ok"]]
    codes = (spec.get("adaptive_brief_summary") or {}).get("applicable_codes_vn") or []
    cited = sorted({s for x in rows for s in x["standards"]})
    if failed:
        verdict = "CÓ %d CỔNG TRƯỢT: %s" % (len(failed), ", ".join(x["gate"] for x in failed))
    elif unver:
        verdict = "Đạt theo ngưỡng CHƯA XÁC NHẬN (%d/%d ngưỡng còn ASSUMED): chưa phải kết luận tuân thủ quy chuẩn" % (len(unver), len(src))
    else:
        verdict = "Đạt theo ngưỡng đã được người xác nhận (VERIFIED); chữ ký người vẫn là điều kiện phát hành"
    return {"schema": "cadfabric.codecheck.v1", "revision": rev, "spec_sha256": spec_sha(spec), "gates_total": len(rows),
            "gates_passed": len(rows) - len(failed), "rows": rows, "applicable_codes_vn": codes, "standards_cited_in_gates": cited,
            "rules": {"total": len(src), "verified": sorted(ver), "unverified": unver}, "threshold_verification": "ngưỡng xác nhận %d/%d" % (len(ver), len(src)),
            "verdict": verdict, "compliant_claim": (not failed and not unver) and "chỉ khi người có chuyên môn ký",
            "note": "Máy không chứng nhận tuân thủ. Số hiệu quy chuẩn lấy từ tiêu đề cổng và hồ sơ loại công trình; người có thẩm quyền kiểm lại phiên bản hiện hành."}


def _codecheck_md(doc):
    L = ["# Rà soát tuân thủ theo cổng kiểm", "", "**Kết luận:** " + doc["verdict"], "",
         "| Cổng | Nội dung | Quy chuẩn nêu trong cổng | Kết quả |", "|---|---|---|---|"]
    for x in doc["rows"]:
        L.append("| %s | %s | %s | %s |" % (x["gate"], x["title"].replace("|", "/"), "; ".join(x["standards"]) or "—", ("đạt theo ngưỡng (%s)" % doc.get("threshold_verification", "?")) if x["ok"] else "TRƯỢT (%d lỗi)" % x["issues_total"]))
    for x in doc["rows"]:
        if not x["ok"]:
            L += ["", "**%s**" % x["gate"]] + ["- " + i for i in x["issues"]]
    L += ["", "Ngưỡng chưa xác nhận (ASSUMED): " + (", ".join(doc["rules"]["unverified"]) or "không"), "", doc["note"], ""]
    return "\n".join(L)


def step_codecheck(pd, rev, p, log):
    doc = build_codecheck(pd, rev)
    rd = _rdir(pd, rev)
    _wr(os.path.join(rd, "build", "codecheck.json"), doc)
    with open(os.path.join(rd, "build", "codecheck.md"), "w", encoding="utf-8") as f:
        f.write(_codecheck_md(doc))
    log("⚖ %d/%d cổng đạt (%s) — %s" % (doc["gates_passed"], doc["gates_total"], doc["threshold_verification"], doc["verdict"]))
    for x in DN.for_step(DN.needs(pd, rev), "codecheck"):
        log("📥 cần dữ liệu: %s — %s" % (x["title_vi"], x["detail"]))
    return {"verdict": doc["verdict"], "gates_passed": doc["gates_passed"], "gates_total": doc["gates_total"], "threshold_verification": doc["threshold_verification"],
            "failed": [x["gate"] for x in doc["rows"] if not x["ok"]], "unverified_rules": len(doc["rules"]["unverified"])}


# ================================================================ documents
def _sha8(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:8]


def drawing_register(pd: str, rev: str) -> list:
    """One row per file in drawings/: number from the file name prefix, size, date, content hash, revision and spec hash."""
    rd = _rdir(pd, rev)
    d = os.path.join(rd, "drawings")
    sh = spec_sha(_spec(pd, rev))[:8]
    rows = []
    if not os.path.isdir(d):
        return rows
    for fn in sorted(os.listdir(d)):
        p = os.path.join(d, fn)
        if not os.path.isfile(p) or fn.startswith("."):
            continue
        stem, ext = os.path.splitext(fn)
        m = re.match(r"^([A-Za-z]{1,3}\d{1,3})_(.+)$", stem)
        num, name = (m.group(1), m.group(2)) if m else ("", stem)
        st = os.stat(p)
        rows.append({"so_hieu": num, "ten": name.replace("_", " "), "tep": "drawings/" + fn, "dinh_dang": ext.lstrip(".").upper(),
                     "revision": rev, "ngay": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"),
                     "kb": round(st.st_size / 1024, 1), "sha256_8": _sha8(p), "spec_sha256_8": sh})
    return rows


def build_narrative(pd: str, rev: str) -> str:
    """Design narrative from the revision's own files; every statement names the file it came from. No model call."""
    rd = _rdir(pd, rev)
    spec = _spec(pd, rev)
    site = _rd(os.path.join(rd, "site", "site_intake.json")) or {}
    chk = _rd(os.path.join(rd, "build", "codecheck.json")) or {}
    est = _rd(os.path.join(rd, "cost", "estimate.json")) or {}
    m = site.get("metrics") or site_metrics(spec)
    pre = spec.get("structural_presize") or {}
    es = spec.get("elec_schedule") or {}
    L = ["# Thuyết minh thiết kế — %s" % (spec.get("name") or spec.get("project_id")), "",
         "_Bản nháp tự sinh từ hồ sơ của %s. Mỗi mục ghi tệp nguồn; kiến trúc sư đọc, sửa và chịu trách nhiệm trước khi trình._" % rev, "",
         "## 1. Khu đất và chỉ tiêu",
         "- Khu đất %s × %s mm (%.1f m²), trạng thái dữ liệu: **%s** — nguồn: design_spec.json › site." % (
             (spec.get("site") or {}).get("width_mm"), (spec.get("site") or {}).get("depth_mm"), m["site_area_m2"], (spec.get("site") or {}).get("status")),
         "- Diện tích sàn tầng thấp nhất %.1f m², tổng sàn %.1f m², %d tầng; mật độ %s%%, hệ số sử dụng %s — nguồn: site/site_intake.json (%s)." % (
             m["footprint_m2"], m["gfa_m2"], m["floors"], m["coverage_pct"], m["far"], "tính từ spec" if not site else "đã chạy bước site")]
    if site:
        L.append("- Đối chiếu quy hoạch: **%s** (nguồn số liệu quy hoạch: %s)." % (site.get("verdict"), site.get("planning_source") or "chưa nhập"))
    L += ["", "## 2. Giải pháp bố cục",
          "- Loại công trình: %s; chiến lược lõi: %s — nguồn: design_spec.json." % (spec.get("typology_id"), spec.get("core_strategy")),
          "- Phương án: %s (%s) — nguồn: design_spec.json › optioneering_summary." % (
              (spec.get("optioneering_summary") or {}).get("winner_strategy", "?"), "người đã chọn" if spec.get("chosen_by") == "user" else "máy xếp hạng đầu, người chưa chọn"),
          "- %d không gian chức năng — nguồn: design_spec.json › spaces." % len(spec.get("spaces") or []), "",
          "## 3. Kết cấu"]
    L.append("- %s" % (pre.get("method") or "chưa có tính kết cấu sơ bộ") + " — nguồn: design_spec.json › structural_presize.")
    L.append("- %d cột, %d dầm, %d móng. **Đây là sơ bộ; kỹ sư kết cấu có chứng chỉ phải tính và ký.**" % (
        len(spec.get("columns") or []), len(spec.get("beams") or []), len(spec.get("footings") or [])))
    L += ["", "## 4. Cơ điện, PCCC",
          "- %d tuyến ống nước, %d thiết bị điện; công suất lắp đặt %s kW, tính toán %s kW — nguồn: design_spec.json › mep_runs, elec_schedule." % (
              len(spec.get("mep_runs") or []), len(spec.get("elec_devices") or []), es.get("total_installed_kw", "?"), es.get("total_calc_kw", "?")),
          "- Hệ thống riêng: %s — nguồn: design_spec.json › subsystems." % (", ".join(str(x.get("id") or x.get("name")) for x in spec.get("subsystems") or []) or "không có"), "",
          "## 5. Tuân thủ"]
    if chk:
        L.append("- %d/%d cổng kiểm đạt (%s). **%s** — nguồn: build/codecheck.json." % (chk["gates_passed"], chk["gates_total"], chk.get("threshold_verification", "ngưỡng xác nhận: chưa rõ"), chk["verdict"]))
        if chk.get("applicable_codes_vn"):
            L.append("- Quy chuẩn áp dụng theo loại công trình: " + "; ".join(chk["applicable_codes_vn"]))
    else:
        L.append("- Chưa chạy bước codecheck.")
    L += ["", "## 6. Chi phí",
          "- Trạng thái dự toán: %s; đơn giá: %s (%s) — nguồn: cost/estimate.json." % (est.get("estimate_status", "chưa có"), est.get("pricebook_source_id", "?"), est.get("pricebook_status", "?"))]
    if str(est.get("pricebook_status", "")).upper() == "DEMO":
        L.append("- **Đơn giá mẫu DEMO: con số dự toán không dùng để chào giá.**")
    L += ["", "## 7. Dữ liệu còn thiếu"]
    open_ = [x for x in DN.needs(pd, rev) if x["status"] != "du"]
    L += ["- %s: %s" % (x["title_vi"], x["detail"]) for x in open_] or ["- không"]
    return "\n".join(L) + "\n"


def step_documents(pd, rev, p, log):
    rows = drawing_register(pd, rev)
    out = os.path.join(_rdir(pd, rev), "documents")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "danh_muc_ban_ve.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["so_hieu", "ten", "tep", "dinh_dang", "revision", "ngay", "kb", "sha256_8", "spec_sha256_8"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out, "thuyet_minh.md"), "w", encoding="utf-8") as f:
        f.write(build_narrative(pd, rev))
    log("📑 danh mục %d tệp bản vẽ + thuyết minh nháp" % len(rows))
    sched = _ifc_schedule(pd, rev, out, log)
    return {"drawings": len(rows), "numbered": sum(1 for r in rows if r["so_hieu"]), "ifc_schedule": sched}


def _ifc_schedule(pd, rev, out, log):
    """Quantity schedule from build/design.ifc (architecture Python). Missing IFC/Python is reported, never faked."""
    import subprocess
    from . import sandbox
    from ..process_env import NOWIN
    ifc = os.path.join(_rdir(pd, rev), "build", "design.ifc")
    if not os.path.isfile(ifc):
        return {"status": "chua_co_ifc"}
    try:
        py = sandbox.local_arch_python()
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
        r = subprocess.run([py, "-m", "ai_architect_backend.arch.ifc_schedule", ifc, os.path.join(out, "bang_thong_ke_ifc.csv"), os.path.join(out, "bang_thong_ke_ifc.json")],
                           capture_output=True, text=True, timeout=tunables.get("arch.ifc_schedule_timeout_s", pd), env=env, **NOWIN)
    except Exception as e:  # noqa: BLE001
        log("⚠ bảng thống kê IFC không chạy được: %s" % str(e)[:200])
        return {"status": "khong_chay_duoc", "error": str(e)[:200]}
    ok = r.returncode == 0
    log("📊 bảng thống kê IFC: %s" % ("khớp mô hình" if ok else "KHÔNG khớp mô hình: " + (r.stderr or r.stdout)[-200:]))
    return {"status": "khop" if ok else "lech_hoac_loi"}


# ================================================================ decisions
def build_decisions(pd: str, rev: str) -> dict:
    """What a person must still decide or sign before release. Never signs; reads approvals.json as written by `arch approve`."""
    rd = _rdir(pd, rev)
    spec = _spec(pd, rev)
    sha = spec_sha(spec)
    ap = (_rd(os.path.join(rd, "approvals.json")) or {}).get("approvals") or {}
    reg = DN.load_signers(pd)
    roles = {}
    for r in DN.SIGNER_ROLES:
        a = ap.get(r) or {}
        valid = a.get("spec_sha256") == sha and bool(a)
        roles[r] = {"signed_current_design": valid, "stale_signature": bool(a) and not valid, "approver": a.get("approver_name"),
                    "license_id": a.get("license_id"), "registered_signer": reg.get(r)}
    chk = _rd(os.path.join(rd, "build", "codecheck.json")) or {}
    needs_ = DN.needs(pd, rev)
    blockers = []
    if spec.get("chosen_by") != "user":
        blockers.append("Chưa có người chọn phương án (đang dùng phương án máy xếp hạng đầu)")
    for r, x in roles.items():
        if not x["signed_current_design"]:
            blockers.append("Vai %s chưa ký đúng bản thiết kế hiện tại%s" % (r, " (chữ ký cũ lệch bản)" if x["stale_signature"] else ""))
        elif not x.get("license_id"):
            blockers.append("Vai %s đã ký nhưng thiếu số chứng chỉ" % r)
    if not chk:
        blockers.append("Chưa chạy codecheck")
    elif chk.get("gates_passed") != chk.get("gates_total"):
        blockers.append("Còn cổng trượt: " + ", ".join(x["gate"] for x in chk["rows"] if not x["ok"]))
    for x in needs_:
        if x["blocking"] and x["status"] != "du":
            blockers.append("Thiếu dữ liệu: " + x["title_vi"])
    from . import check_actions as CA
    waive = CA.active_and_stale_waivers(pd, rev)
    if waive["stale"]:
        blockers.append("Có %d ghi chú bỏ qua đã CŨ (spec đã đổi): %s" % (
            len(waive["stale"]), ", ".join(sorted(waive["stale"])[:5])))
    return {"schema": "cadfabric.decisions.v1", "revision": rev, "spec_sha256": sha,
            "option": {"winner": (spec.get("optioneering_summary") or {}).get("winner_strategy"), "chosen_by": spec.get("chosen_by") or "máy"},
            "roles": roles, "blockers": blockers, "release_ready": not blockers,
            "waivers": list(waive["active"].values()),
            "stale_waivers": list(waive["stale"].values()),
            "note": "Bước này chỉ tổng hợp. Chữ ký do người thực hiện bằng `cadfabric arch approve --role …`."}


def step_decisions(pd, rev, p, log):
    doc = build_decisions(pd, rev)
    _wr(os.path.join(_rdir(pd, rev), "decisions.json"), doc)
    log("🖊 %s" % ("đủ điều kiện phát hành" if doc["release_ready"] else "chưa đủ điều kiện phát hành (%d việc)" % len(doc["blockers"])))
    for b in doc["blockers"]:
        log("   • " + b)
    return {"release_ready": doc["release_ready"], "blockers": doc["blockers"]}


# ================================================================ coordination
def step_coordination(pd, rev, p, log):
    """3D clash report KT–KC–MEP on build/design.ifc. Runs in the architecture Python (ifcopenshell + OCP), so it works from any host venv."""
    import subprocess
    import sys
    import tempfile
    from . import sandbox
    from ..process_env import NOWIN
    from .lib_store import load_clash_rules
    rd = _rdir(pd, rev)
    ifc = os.path.join(rd, "build", "design.ifc")
    if not os.path.isfile(ifc):
        raise RuntimeError("chưa có build/design.ifc: chạy bước build trước")
    py = sandbox.local_arch_python()
    out = os.path.join(rd, "build")
    rules = load_clash_rules(spec=_spec(pd, rev))
    rules["max_reported"] = max(int(rules.get("max_reported", 0)), int(tunables.get("arch.clash_report_max", pd)))   # triage needs the whole list, not the first 500
    with tempfile.TemporaryDirectory(prefix="cf-clash-") as t:
        rp = os.path.join(t, "rules.json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(rules, f)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
        extra = []                                     # other disciplines' IFC files of the same project: inputs/data/federated_models/federation.json
        fed = _rd(os.path.join(os.path.abspath(pd), "inputs", "data", "federated_models", "federation.json")) or {}
        for md in fed.get("models") or []:
            fp = os.path.join(os.path.abspath(pd), "inputs", "data", "federated_models", os.path.basename(str(md.get("file") or "")))
            if os.path.isfile(fp):
                extra += ["--model", "%s:%s:%s" % (str(md.get("label") or os.path.splitext(os.path.basename(fp))[0]).replace(":", "_"), md.get("discipline") or "-", fp)]
            else:
                log("⚠ federation.json nêu tệp không có: %s" % md.get("file"))
        r = subprocess.run([py, "-m", "ai_architect_backend.arch.clash3d", ifc, out, "--rules", rp, "--name", str(_spec(pd, rev).get("project_id") or "cadfabric")] + extra,
                           capture_output=True, text=True, timeout=tunables.get("arch.clash_timeout_s", pd), env=env, **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("kiểm va chạm lỗi (%s): %s" % (py, (r.stderr or r.stdout)[-600:]))
    rep = _rd(os.path.join(out, "clash_report.json")) or {}
    c = rep.get("counts") or {}
    log("💥 va chạm 3D: %s cứng (hard), %s thiết bị gắn bề mặt (soft), %s chưa chứng minh được (unverified: lưới không kín), %s cấu kiện, %ss" % (c.get("hard"), c.get("soft"), c.get("unverified", 0), c.get("elements"), rep.get("seconds")))
    tri = {}
    try:
        from . import clash_triage
        tri = clash_triage.triage(rep.get("clashes") or [])
        tri["partial"] = len(rep.get("clashes") or []) < int(c.get("total") or 0)
        _wr(os.path.join(out, "clash_triage.json"), tri)
        log("🧭 phân loại: " + ", ".join("%s %d" % (k, v) for k, v in sorted(tri["by_verdict"].items())) + (" (CHỈ MỘT PHẦN: báo cáo bị cắt)" if tri["partial"] else ""))
    except Exception as e:  # noqa: BLE001 - triage must never fail the clash step
        log("⚠ không phân loại được va chạm: %s" % str(e)[:200])
    return {"hard": c.get("hard"), "soft": c.get("soft"), "unverified": c.get("unverified", 0), "total": c.get("total"), "by_pair": c.get("by_pair"), "elements": c.get("elements"), "seconds": rep.get("seconds"),
            "triage": tri.get("by_verdict")}


def step_sun(pd, rev, p, log):
    """Sun study (arch/sun_study.py) in the architecture Python: direct-sun hours per exterior opening with self-shading."""
    import subprocess
    import tempfile
    from . import sandbox
    from ..process_env import NOWIN
    from .lib_store import load_sun_rules
    rd = _rdir(pd, rev)
    spec = _spec(pd, rev)
    py = sandbox.local_arch_python()
    out = os.path.join(rd, "build", "sun_study.json")
    ifc = os.path.join(rd, "build", "design.ifc")
    with tempfile.TemporaryDirectory(prefix="cf-sun-") as t:
        rp = os.path.join(t, "rules.json"); sp = os.path.join(t, "spec.json")
        loc = DN.load_location(pd)                       # what the user typed beats IFC-derived or guessed coordinates
        if loc:
            spec = json.loads(json.dumps(spec))
            site_ = spec.setdefault("site", {})
            site_["latitude_deg"], site_["longitude_deg"] = loc["latitude_deg"], loc["longitude_deg"]
            site_["location_source"] = "USER: " + loc["nguon"]
            if "utc_offset_h" in loc:
                site_["utc_offset_h"] = loc["utc_offset_h"]
            else:
                site_.pop("utc_offset_h", None)
        cx = DN.load_context(pd)                         # neighbours the user entered shade the openings; none entered = labelled upper bound
        if cx:
            spec = json.loads(json.dumps(spec))
            spec["site_context"] = cx
        json.dump(load_sun_rules(spec=spec), open(rp, "w", encoding="utf-8")); json.dump(spec, open(sp, "w", encoding="utf-8"))
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
        r = subprocess.run([py, "-m", "ai_architect_backend.arch.sun_study", sp, ifc, out, "--rules", rp], capture_output=True, text=True,
                           timeout=tunables.get("arch.sun_timeout_s", pd), env=env, **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("phân tích nắng lỗi (%s): %s" % (py, (r.stderr or r.stdout)[-600:]))
    rep = _rd(out) or {}
    loc = rep.get("location") or {}
    log("☀️ nắng: %d cửa ngoài, vị trí %s (%s), %s cảnh báo nắng chiều" % (len(rep.get("openings") or []), loc.get("name"), loc.get("status"), len(rep.get("west_sun_warnings") or [])))
    return {"openings": len(rep.get("openings") or []), "location": loc.get("name"), "location_status": loc.get("status"), "west_sun_warnings": len(rep.get("west_sun_warnings") or []), "context_status": rep.get("context_status")}


# ================================================================ structure + permit
def step_structure(pd, rev, p, log):
    """Compare a structural engineer's results (inputs/data/structure_calc) with the model. Waits for data; never certifies."""
    from . import struct_import as SI
    from .lib_store import load_engineering_rules
    spec = _spec(pd, rev)
    rep = SI.build_report(pd, rev, spec, load_engineering_rules(spec=spec)["structure_import"], DN.load_signers(pd))
    out = os.path.join(_rdir(pd, rev), "build", "structure_check.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    log("🏗️ kết cấu: %s — %s" % (rep["status"], rep.get("message")))
    return {"status": rep["status"], "counts": rep.get("counts")}


def step_permit(pd, rev, p, log):
    """Permit pack folder documents/ho_so_xin_phep/ with INDEX.md: what exists, what is missing, what waits for a person."""
    from . import permit_pack as PP
    from .lib_store import load_permit_requirements
    spec = _spec(pd, rev)
    ap = (_rd(os.path.join(_rdir(pd, rev), "approvals.json")) or {}).get("approvals") or {}
    rep = PP.assess(pd, rev, load_permit_requirements(spec=spec), DN.needs(pd, rev), ap, spec_sha(spec), DN.load_signers(pd))
    out = os.path.join(_rdir(pd, rev), "documents")
    os.makedirs(out, exist_ok=True)
    b = PP.build(pd, rev, rep, os.path.join(out, "ho_so_xin_phep"))
    with open(os.path.join(out, "ho_so_xin_phep.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    log("📋 hồ sơ xin phép: %s; sẵn sàng nộp: %s; chép %d tệp" % (rep["counts"], "CÓ" if rep["ready_to_submit"] else "CHƯA", b["copied"]))
    return {"counts": rep["counts"], "ready_to_submit": rep["ready_to_submit"], "copied": b["copied"]}


FUNCS = {"site": step_site, "structure": step_structure, "permit": step_permit, "codecheck": step_codecheck, "coordination": step_coordination, "sun": step_sun, "documents": step_documents, "decisions": step_decisions}
