"""Data the flow cannot invent: what a step needs from the user, where to put it, and whether it is there.

Each need names the step that wants it, the file the user supplies, and a check that reads that file (never a guess).
Status: "du" (supplied and valid) | "thieu" (absent) | "gia_dinh" (a default is in use, labelled ASSUMED) | "loi" (supplied but invalid).
`blocking` = without it the result must not be called professional-grade; it never stops a run (the run just says so).
Drop folder for attachments: <project>/inputs/data/<need id>/ (surveys, certificates, calculation notes)."""
import datetime
import json
import os
import re
import shutil
import threading

DATA_DIR = os.path.join("inputs", "data")
ATTACH_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".dwg", ".dxf", ".csv", ".xlsx", ".txt", ".json", ".md", ".docx")
ATTACH_MAX = 5_000_000   # web upload is capped by the request limit; bigger files go straight into the folder
PLANNING_KEYS = {
    "mat_do_xd_max_pct": "Mật độ xây dựng tối đa (%)",
    "he_so_su_dung_max": "Hệ số sử dụng đất tối đa (lần)",
    "tang_cao_max": "Số tầng tối đa",
    "khoang_lui_truoc_mm": "Khoảng lùi phía trước tối thiểu (mm)",
    "khoang_lui_sau_mm": "Khoảng lùi phía sau tối thiểu (mm)",
    "nguon": "Nguồn (tên giấy tờ, số, ngày, cơ quan cấp)",
}
LOCATION_KEYS = {
    "latitude_deg": "Vĩ độ của lô đất (độ, Bắc là dương, ví dụ 21.03)",
    "longitude_deg": "Kinh độ của lô đất (độ, Đông là dương, ví dụ 105.85)",
    "utc_offset_h": "Múi giờ (giờ so với UTC; bỏ trống để máy tự suy từ kinh độ)",
    "nguon": "Nguồn toạ độ (bản đồ, sổ đỏ, khảo sát… ghi rõ)",
}
LOCAL_KEYS = {
    "dia_phuong": "Địa phương nộp hồ sơ (tỉnh/thành, quận/huyện)",
    "nguon_danh_muc": "Văn bản/danh mục thủ tục địa phương đã đối chiếu (tên, số, ngày)",
    "nguoi_doi_chieu": "Họ tên người đối chiếu danh mục với thủ tục địa phương",
    "chung_chi": "Số chứng chỉ/chức danh của người đối chiếu",
}
SIGNER_ROLES = ("architect", "structural", "mep", "qs")
SIGNER_LABELS = {"architect": "Kiến trúc", "structural": "Kết cấu", "mep": "Cơ điện", "qs": "Dự toán (định giá)"}
ATTACH_NEEDS = ("planning_cert", "site_survey", "structure_calc", "permit_local", "site_context", "peer_package")
_FORM_FILES = ("planning.json", "signers.json", "location.json", "local.json", "context.json")   # written by the forms, not attachments


STEP_INPUT_DIRS = {"site": ("planning_cert", "site_survey"), "build": ("structure_calc",), "sun": ("site_location", "site_context"),
                   "permit": ("permit_local",), "decisions": ("signers",)}   # which drop folders (inputs/data/<id>) a step reads
STEP_INPUT_FILES = {"build": ("pricebook.json",)}


def step_input_mtime(pd: str, step_id: str):
    """(mtime, path) of the newest human-supplied input of a step, or (None, ""): lets the dashboard call a step's output OLD once its inputs changed."""
    best, where = None, ""
    root = os.path.abspath(pd)
    for need in STEP_INPUT_DIRS.get(step_id, ()):
        for dp, _dn, fn in os.walk(os.path.join(root, DATA_DIR, need)):
            for f in fn:
                if f.startswith(".") or ".corrupt-" in f:
                    continue
                m = os.path.getmtime(os.path.join(dp, f))
                if best is None or m > best:
                    best, where = m, os.path.relpath(os.path.join(dp, f), root)
    for f in STEP_INPUT_FILES.get(step_id, ()):
        p = os.path.join(root, f)
        if os.path.isfile(p) and (best is None or os.path.getmtime(p) > best):
            best, where = os.path.getmtime(p), f
    return best, where


def _drop(pd: str, need_id: str) -> str:
    return os.path.join(os.path.abspath(pd), DATA_DIR, need_id)


def _files(pd: str, need_id: str) -> list:
    d = _drop(pd, need_id)
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d) if not f.startswith(".") and f not in _FORM_FILES and os.path.isfile(os.path.join(d, f)))


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_LOCK = threading.RLock()   # two browser tabs saving the same form must not lose each other's update


def _is_corrupt(path: str) -> bool:
    """File exists but is not valid JSON (hand-edited or half-written)."""
    return os.path.isfile(path) and _json(path) is None


def _backup_if_corrupt(path: str) -> None:
    if _is_corrupt(path):
        shutil.copy2(path, path + ".corrupt-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))


def planning_path(pd: str) -> str:
    return os.path.join(_drop(pd, "planning_cert"), "planning.json")


def signers_path(pd: str) -> str:
    return os.path.join(_drop(pd, "signers"), "signers.json")


def load_planning(pd: str) -> dict:
    """The planning figures the user typed (only keys in PLANNING_KEYS, numbers as numbers); {} when absent/invalid."""
    d = _json(planning_path(pd))
    if not isinstance(d, dict):
        return {}
    out = {}
    for k in PLANNING_KEYS:
        v = d.get(k)
        if k == "nguon":
            if isinstance(v, str) and v.strip():
                out[k] = v.strip()[:300]
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
            out[k] = v
    return out


def location_path(pd: str) -> str:
    return os.path.join(_drop(pd, "site_location"), "location.json")


def load_location(pd: str) -> dict:
    """The site coordinates the user typed: {latitude_deg, longitude_deg, [utc_offset_h], nguon}; {} unless latitude, longitude and source are all valid."""
    d = _json(location_path(pd))
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, lo, hi in (("latitude_deg", -90.0, 90.0), ("longitude_deg", -180.0, 180.0), ("utc_offset_h", -12.0, 14.0)):
        v = d.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi:
            out[k] = float(v)
    if isinstance(d.get("nguon"), str) and d["nguon"].strip():
        out["nguon"] = d["nguon"].strip()[:300]
    return out if ("latitude_deg" in out and "longitude_deg" in out and "nguon" in out) else {}


def local_path(pd: str) -> str:
    return os.path.join(_drop(pd, "permit_local"), "local.json")


def load_local(pd: str) -> dict:
    """Who matched the permit checklist against the local procedure: {} unless all LOCAL_KEYS are non-empty strings."""
    d = _json(local_path(pd))
    if not isinstance(d, dict):
        return {}
    out = {k: str(d[k]).strip()[:300] for k in LOCAL_KEYS if isinstance(d.get(k), str) and d[k].strip()}
    if len(out) != len(LOCAL_KEYS):
        return {}
    if isinstance(d.get("saved_at"), str):
        out["saved_at"] = d["saved_at"]
    return out


def context_path(pd: str) -> str:
    return os.path.join(_drop(pd, "site_context"), "context.json")


def load_context(pd: str) -> dict:
    """Neighbouring masses the user entered: {nguon, blocks:[{id, rect_mm:[x0,y0,x1,y1], height_mm, z0_mm}], none:bool}.
    {} unless a source is named AND (at least one valid block OR the user declared 'no neighbours')."""
    d = _json(context_path(pd))
    if not isinstance(d, dict) or not (isinstance(d.get("nguon"), str) and d["nguon"].strip()):
        return {}
    blocks = []
    for i, b in enumerate(d.get("blocks") or []):
        try:
            r = [float(v) for v in b["rect_mm"]]
            h = float(b["height_mm"])
            z0 = float(b.get("z0_mm", 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        if len(r) == 4 and r[2] > r[0] and r[3] > r[1] and h > 0:
            blocks.append({"id": str(b.get("id") or "N%d" % (i + 1))[:40], "rect_mm": r, "height_mm": h, "z0_mm": z0})
    none = d.get("none") is True
    if not blocks and not none:
        return {}
    return {"nguon": d["nguon"].strip()[:300], "blocks": blocks, "none": none and not blocks}


def load_signers(pd: str) -> dict:
    d = _json(signers_path(pd))
    out = {}
    if isinstance(d, dict):
        for r in SIGNER_ROLES:
            x = d.get(r)
            if isinstance(x, dict) and str(x.get("name") or "").strip() and str(x.get("cert_no") or "").strip():
                out[r] = {"name": str(x["name"]).strip()[:120], "cert_no": str(x["cert_no"]).strip()[:60]}
    return out


def office_signers_path() -> str:
    from .lib_store import office_dir
    d = office_dir()
    return os.path.join(d, "signers.json") if d else ""


def office_signers() -> dict:
    """{role: [{name, cert_no}]}: people the office has entered before, offered as choices (never auto-assigned to a project)."""
    d = _json(office_signers_path()) if office_signers_path() else None
    out = {}
    if isinstance(d, dict):
        for r in SIGNER_ROLES:
            for x in (d.get(r) or []):
                if isinstance(x, dict) and str(x.get("name") or "").strip() and str(x.get("cert_no") or "").strip():
                    out.setdefault(r, []).append({"name": str(x["name"]).strip()[:120], "cert_no": str(x["cert_no"]).strip()[:60]})
    return out


def remember_signers(values: dict) -> dict:
    """Add the given {role:{name,cert_no}} to <office>/signers.json (dedupe by name+cert). Only entries a person typed; refuses half entries."""
    from .lib_store import office_dir
    d = office_dir(create=True)
    if not d:
        raise ValueError("máy này chưa có thư mục tiêu chuẩn văn phòng để lưu danh bạ")
    with _LOCK:
        cur = office_signers()
        for r, x in (values or {}).items():
            if r not in SIGNER_ROLES or not isinstance(x, dict):
                continue
            name, cert = str(x.get("name") or "").strip(), str(x.get("cert_no") or "").strip()
            if not name or not cert:
                continue
            if not any(y["name"] == name and y["cert_no"] == cert for y in cur.get(r, [])):
                cur.setdefault(r, []).append({"name": name[:120], "cert_no": cert[:60]})
        p = os.path.join(d, "signers.json")
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    return {"directory_saved": True}


def _need(id_, step, title, why, how, status, detail="", blocking=True, put_in="", accepts=""):
    return {"id": id_, "step": step, "title_vi": title, "why_vi": why, "how_vi": how, "status": status, "detail": detail,
            "blocking": blocking, "put_in": put_in, "accepts": accepts, "files": []}


def _pricebook_state(pd: str) -> tuple:
    from . import pricebook_io
    pj, off = os.path.join(os.path.abspath(pd), "pricebook.json"), pricebook_io.office_book_path()
    if os.path.isfile(pj) and not isinstance(_json(pj), dict):
        return "loi", "pricebook.json không đọc được"
    if os.path.isfile(pj):
        d = _json(pj)
        n0 = sum(1 for v in (d.get("work_rates_vnd") or {}).values() if isinstance(v, dict) and v.get("price_vnd") is not None)
        miss0 = [k for k in ("source_id", "effective_from") if not d.get(k)]
        if n0 and miss0:
            return "loi", "thiếu " + ", ".join(miss0) + " (giá phải có nguồn và ngày hiệu lực)"
    if off and os.path.isfile(off):
        d = _json(off)
        n1 = sum(1 for v in ((d or {}).get("work_rates_vnd") or {}).values() if isinstance(v, dict) and v.get("price_vnd") is not None)
        miss1 = [k for k in ("source_id", "effective_from") if not (d or {}).get(k)]
        if n1 and miss1:
            return "loi", "bảng giá văn phòng thiếu " + ", ".join(miss1)
    b = pricebook_io.effective_book(pd)
    rates = b["work_rates_vnd"]
    if not rates:
        return "thieu", "chưa có giá nào (dự án hay văn phòng): dự toán đang dùng đơn giá mẫu nhãn DEMO"
    if re.search(r"demo|not.?official", str(b.get("source_id")), re.I):
        return "gia_dinh", "source_id vẫn mang nhãn DEMO"
    org = collections_count(b["_origin"])
    return "du", "%d đơn giá (%s), nguồn %s, hiệu lực %s" % (len(rates), ", ".join("%d từ %s" % (v, "văn phòng" if k == "office" else "dự án") for k, v in org.items()), b["source_id"], b["effective_from"])


def collections_count(d: dict) -> dict:
    out = {}
    for v in d.values():
        out[v] = out.get(v, 0) + 1
    return out


def needs(project_dir: str, rev: str = "", compare: bool = False) -> list:
    """All data needs of the architecture flow with their current status (reads files only). `compare` adds the optional peer_package need."""
    pd = os.path.abspath(project_dir)
    spec = None
    if rev:
        spec = _json(os.path.join(pd, "revisions", rev, "design_spec.json"))
    spec = spec if isinstance(spec, dict) else {}
    out = []

    # 1. planning certificate -> checked against the design by step `site`
    pl = load_planning(pd)
    missing = [k for k in PLANNING_KEYS if k not in pl]
    st = "du" if not missing else ("gia_dinh" if (spec.get("site") or {}).get("status") == "ASSUMED" and not pl else "thieu")
    if pl and missing:
        st = "thieu"
    bad_pl = _is_corrupt(planning_path(pd))
    if bad_pl:
        st = "loi"
    n = _need("planning_cert", "site", "Chỉ tiêu quy hoạch của khu đất",
              "Mật độ xây dựng, hệ số sử dụng đất, số tầng, khoảng lùi phải lấy từ giấy tờ quy hoạch, không phải số mặc định. Bước `site` đối chiếu thiết kế với các số này.",
              "Nhập các số bên dưới (kèm tên giấy tờ) hoặc đính kèm giấy tờ quy hoạch.", st,
              ("planning.json bị hỏng (không đọc được): sửa hoặc xóa tệp rồi nhập lại" if bad_pl else
               ("còn thiếu: " + ", ".join(PLANNING_KEYS[k] for k in missing)) if missing else "đủ " + str(len(PLANNING_KEYS)) + " mục, nguồn: " + pl.get("nguon", "")),
              put_in=os.path.join(DATA_DIR, "planning_cert", "planning.json"), accepts="planning.json + PDF/ảnh giấy tờ")
    n["fields"] = [{"key": k, "label": v, "value": pl.get(k)} for k, v in PLANNING_KEYS.items()]
    n["files"] = _files(pd, "planning_cert")
    out.append(n)

    # 1b. site coordinates -> sun study (step `sun`) uses them instead of guessing a city
    loc = load_location(pd)
    bad_loc = _is_corrupt(location_path(pd))
    site_ = spec.get("site") or {}
    if bad_loc:
        lst, ldet = "loi", "location.json bị hỏng (không đọc được): sửa hoặc xóa tệp rồi nhập lại"
    elif loc:
        lst, ldet = "du", "%.5f, %.5f — nguồn: %s" % (loc["latitude_deg"], loc["longitude_deg"], loc["nguon"])
    elif site_.get("latitude_deg") is not None and site_.get("longitude_deg") is not None:
        lst, ldet = "gia_dinh", "đang dùng toạ độ có sẵn trong thiết kế/IFC nhập (%s, %s), chưa ai xác nhận" % (site_["latitude_deg"], site_["longitude_deg"])
    else:
        lst, ldet = "thieu", "chưa có toạ độ: phân tích nắng đang đoán theo tên dự án (ghi 'giả định')"
    n = _need("site_location", "sun", "Vị trí lô đất (vĩ độ, kinh độ)",
              "Hướng và độ cao mặt trời phụ thuộc vĩ độ/kinh độ; không có thì phân tích nắng chỉ minh họa.",
              "Nhập vĩ độ, kinh độ và ghi nguồn lấy toạ độ (bản đồ số, sổ đỏ, khảo sát).", lst, ldet, blocking=False,
              put_in=os.path.join(DATA_DIR, "site_location", "location.json"), accepts="location.json")
    n["fields"] = [{"key": k, "label": v, "value": (loc or {}).get(k)} for k, v in LOCATION_KEYS.items()]
    out.append(n)

    # 2. ground survey -> foundations are only assumptions without it (S0.2)
    f = _files(pd, "site_survey")
    n = _need("site_survey", "site", "Khảo sát địa chất & địa hình",
              "Không có báo cáo địa chất thì móng/cọc chỉ là giả định; không có đo đạc thì kích thước khu đất chưa xác thực (S0.2).",
              "Đính kèm báo cáo khảo sát địa chất công trình và bản đo đạc hiện trạng (PDF, ảnh, DWG/DXF, bảng).",
              "du" if f else "thieu", ("%d tệp" % len(f)) if f else "chưa có tệp; móng/cọc và ranh đất đang là giả định",
              put_in=os.path.join(DATA_DIR, "site_survey") + "/", accepts="PDF, ảnh, DWG/DXF, CSV/XLSX")
    n["files"] = f
    out.append(n)

    # 3. norms text -> rules marked ASSUMED stay ASSUMED until a person verifies them against the clause
    try:
        from .design_rules import load_design_rules
        src = load_design_rules().get("_sources") or {}
    except Exception:  # noqa: BLE001 - report instead of crash
        src = {}
    unv = sorted(k for k, (_s, st_) in src.items() if str(st_).upper() != "VERIFIED")
    try:
        vals = {k: v for k, v in load_design_rules().items() if k != "_sources"}
    except Exception:  # noqa: BLE001
        vals = {}
    n = _need("norm_verification", "codecheck", "Xác nhận ngưỡng quy chuẩn theo điều khoản",
              "Các cổng kiểm đang dùng ngưỡng đánh dấu ASSUMED (thông lệ, chưa đối chiếu điều khoản). Kết quả 'đạt' chỉ có nghĩa đạt theo ngưỡng đó, đến khi một người có chuyên môn xác nhận từng ngưỡng.",
              "Mở 'Xác nhận từng ngưỡng' bên dưới: với mỗi ngưỡng ghi họ tên, số chứng chỉ và điều khoản gốc rồi bấm Xác nhận. Chỉ người có chuyên môn làm việc này; làm một lần dùng cho mọi dự án của văn phòng.",
              "du" if src and not unv else "gia_dinh", "%d/%d ngưỡng đã xác nhận" % (len(src) - len(unv), len(src)),
              put_in="<thư mục văn phòng>/design_rules.json", accepts="JSON: {rules:{tên:{status:VERIFIED, source:'điều khoản…'}}}")
    n["unverified"] = unv
    n["rules"] = [{"name": k, "value": vals.get(k), "source": src[k][0], "status": str(src[k][1]).upper()} for k in sorted(src)]
    out.append(n)

    # 4. unit prices -> engine.project_pricebook reads <project>/pricebook.json
    st, det = _pricebook_state(pd)
    n = _need("unit_prices", "build", "Đơn giá có nguồn và ngày hiệu lực",
              "Dự toán chỉ dùng được để chào giá khi đơn giá lấy từ nguồn công bố có ngày hiệu lực; bộ mẫu hiện nhãn DEMO.",
              "Nhập giá vào bảng bên dưới (hoặc tải mẫu Excel, điền cột đơn giá, rồi nhập lại). Ghi nguồn giá và ngày hiệu lực.",
              st, det, put_in="pricebook.json (tự tạo khi bạn bấm Lưu)", accepts="bảng nhập trên trang, hoặc tệp .xlsx/.csv theo mẫu")
    try:
        from . import pricebook_io
        n["table"] = pricebook_io.table(pd, rev)
        t_ = n["table"]
        if st == "du" and t_["from_estimate"] and t_["priced"] < t_["total"]:
            n["status"] = "gia_dinh"
            n["detail"] = "%s; mới %d/%d mã có giá của bạn, %d mã còn lại dùng giá mẫu DEMO (dự toán chưa chốt được)" % (det, t_["priced"], t_["total"], t_["total"] - t_["priced"])
    except Exception:  # noqa: BLE001 - the panel must still open
        n["table"] = None
    out.append(n)

    # 5. structural calculation by a licensed engineer (the machine only pre-sizes)
    f = _files(pd, "structure_calc")
    assumed_load = _assumed_load_text(spec) if not f else ""
    n = _need("structure_calc", "build", "Kết quả tính kết cấu của kỹ sư",
              "Kết cấu trong luồng chỉ là sơ bộ theo tải (giả định). Tiết diện, thép, móng cuối cùng do kỹ sư kết cấu có chứng chỉ tính và ký.",
              "Đính kèm bản tính/kết quả mô hình kết cấu (PDF, bảng) khi có.", "du" if f else "thieu",
              ("%d tệp" % len(f)) if f else ("chưa có; kết cấu vẫn là sơ bộ" + (" — " + assumed_load if assumed_load else "")), blocking=True,
              put_in=os.path.join(DATA_DIR, "structure_calc") + "/", accepts="PDF, XLSX, CSV")
    n["files"] = f
    n["assumed_load"] = assumed_load
    out.append(n)

    # 5b. local permit procedure -> `permit` may never say "ready to submit" until a named person matched the checklist to it
    lc = load_local(pd)
    lf = _files(pd, "permit_local")
    bad = _is_corrupt(local_path(pd))
    n = _need("permit_local", "permit", "Thủ tục hồ sơ của địa phương nộp",
              "Danh mục hồ sơ trong luồng là bản tham khảo chung của công ty, không phải thủ tục của cơ quan cấp phép nơi bạn nộp. Chưa đối chiếu thì hồ sơ không được ghi 'sẵn sàng nộp'.",
              "Ghi địa phương, văn bản/danh mục thủ tục đã dùng, và người đã đối chiếu (kèm số chứng chỉ); đính kèm danh mục của địa phương nếu có.",
              "loi" if bad else ("du" if lc else "thieu"),
              "local.json bị hỏng (không đọc được): sửa hoặc xóa tệp rồi nhập lại" if bad else
              (("%s — đối chiếu bởi %s (%s), lưu %s" % (lc["dia_phuong"], lc["nguoi_doi_chieu"], lc["chung_chi"], lc.get("saved_at", "?"))) if lc
               else "chưa đối chiếu: danh mục hồ sơ đang là bản tham khảo chung"),
              put_in=os.path.join(DATA_DIR, "permit_local", "local.json"), accepts="local.json + PDF/ảnh danh mục thủ tục")
    n["fields"] = [{"key": k, "label": v, "value": lc.get(k)} for k, v in LOCAL_KEYS.items()]
    n["files"] = lf
    out.append(n)

    # 5c. neighbouring buildings / trees -> sun study treats them as shading masses when present
    cx = load_context(pd)
    bad = _is_corrupt(context_path(pd))
    if bad:
        cst, cdet = "loi", "context.json bị hỏng (không đọc được): sửa hoặc xóa tệp rồi nhập lại"
    elif cx:
        cst = "du"
        cdet = ("khai báo KHÔNG có công trình lân cận — nguồn: " + cx["nguon"]) if cx["none"] else ("%d khối lân cận — nguồn: %s" % (len(cx["blocks"]), cx["nguon"]))
    else:
        cst, cdet = "thieu", "chưa có: phân tích nắng là cận trên, chưa xét bối cảnh (nhà bên cạnh/đối diện, cây)"
    n = _need("site_context", "sun", "Nhà bên cạnh, đối diện và cây",
              "Công trình lân cận và cây che nắng; không có thì số giờ nắng chỉ là cận trên.",
              "Nhập từng khối (hình chữ nhật trong toạ độ mô hình, mm, và chiều cao) kèm nguồn, hoặc xác nhận không có công trình lân cận.",
              cst, cdet, blocking=False, put_in=os.path.join(DATA_DIR, "site_context", "context.json"), accepts="context.json + ảnh/bản đồ hiện trạng")
    n["blocks"] = cx.get("blocks", [])
    n["files"] = _files(pd, "site_context")
    out.append(n)

    # 6. who signs (name + licence number): the machine never signs
    sg = load_signers(pd)
    miss = [r for r in SIGNER_ROLES if r not in sg]
    n = _need("signers", "decisions", "Người ký và số chứng chỉ hành nghề",
              "Chữ ký phát hành phải gắn một người cụ thể có chứng chỉ; máy chỉ ghi lại, không ký thay.",
              "Nhập tên và số chứng chỉ cho 4 vai: kiến trúc, kết cấu, cơ điện, định giá.",
              "loi" if _is_corrupt(signers_path(pd)) else ("du" if not miss else "thieu"),
              "signers.json bị hỏng (không đọc được): sửa hoặc xóa tệp rồi nhập lại" if _is_corrupt(signers_path(pd)) else
              (("còn thiếu: " + ", ".join(miss)) if miss else "đủ 4 vai"),
              put_in=os.path.join(DATA_DIR, "signers", "signers.json"), accepts="signers.json")
    n["fields"] = [{"key": r, "label": SIGNER_LABELS[r], "value": sg.get(r)} for r in SIGNER_ROLES]
    n["directory"] = office_signers()
    out.append(n)

    if compare:
        pf = _files(pd, "peer_package")
        n = _need("peer_package", "compare", "Bản của người làm cho cùng đề bài (để so)",
                  "Chế độ so máy–người cần bản của người thật (KTS/đơn vị thiết kế) cho cùng đề bài. Không có thì không có phép so.",
                  "Đính kèm bộ hồ sơ của người làm (PDF, ảnh, bảng).", "du" if pf else "thieu",
                  ("%d tệp" % len(pf)) if pf else "chưa có bản của người làm", blocking=False,
                  put_in=os.path.join(DATA_DIR, "peer_package") + "/", accepts="PDF, ảnh, DWG/DXF, XLSX")
        n["files"] = pf
        n["optional"] = True
        out.append(n)
    for x in out:   # who/when/which bytes: attachments are fingerprinted so a silent swap shows
        x["file_hashes"] = {f: _sha8(os.path.join(_drop(pd, x["id"]), f)) for f in x.get("files", [])}
    return out


def _sha8(path: str) -> str:
    import hashlib
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:8]
    except OSError:
        return ""


def _assumed_load_text(spec: dict) -> str:
    """The floor load the structure presize assumes when no engineer's calculation is attached (visible, not buried in code)."""
    try:
        from .struct_presize import _S, _q_floor, floor_use, floor_use_matched
        S = _S(spec or {})
        use = floor_use(spec or {})
        q = _q_floor(S, use)
        txt = "GIẢ ĐỊNH tải sàn %g kN/m² (loại %s%s)" % (q, use, "" if floor_use_matched(spec or {}) else ", không nhận ra loại công trình nên dùng mặc định")
        return txt + (": số kho là giá trị tạm, chưa có nguồn" if use == "warehouse" else "")
    except Exception:  # noqa: BLE001 - never break the panel
        return ""


def summary(items: list) -> dict:
    c = {"du": 0, "thieu": 0, "gia_dinh": 0, "loi": 0}
    for x in items:
        c[x["status"]] = c.get(x["status"], 0) + 1
    blocking = [x["id"] for x in items if x["blocking"] and x["status"] != "du"]
    return {"counts": c, "total": len(items), "blocking_open": blocking, "professional_grade": not blocking}


def for_step(items: list, step_id: str) -> list:
    return [x for x in items if x["step"] == step_id and x["status"] != "du"]


def save_planning(project_dir: str, values: dict) -> dict:
    """Store the planning figures the user typed. Unknown keys are refused; numbers must be >= 0."""
    clean = {}
    for k, v in (values or {}).items():
        if k not in PLANNING_KEYS:
            raise ValueError("khóa không hợp lệ: %r" % k)
        if k == "nguon":
            if not str(v or "").strip():
                raise ValueError("nguồn không được để trống: phải ghi giấy tờ nào")
            clean[k] = str(v).strip()[:300]
        else:
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError("%s phải là số" % PLANNING_KEYS[k])
            if x < 0:
                raise ValueError("%s không được âm" % PLANNING_KEYS[k])
            clean[k] = int(x) if x == int(x) else x
    with _LOCK:
        p = planning_path(project_dir)
        _backup_if_corrupt(p)
        cur = load_planning(project_dir)
        cur.update(clean)
        cur["saved_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    return {"saved": True}


def save_location(project_dir: str, values: dict) -> dict:
    """Store the site coordinates the user typed. Latitude -90..90, longitude -180..180, offset -12..14 h; the source must be named."""
    rng = {"latitude_deg": (-90.0, 90.0), "longitude_deg": (-180.0, 180.0), "utc_offset_h": (-12.0, 14.0)}
    clean = {}
    for k, v in (values or {}).items():
        if k not in LOCATION_KEYS:
            raise ValueError("khóa không hợp lệ: %r" % k)
        if k == "nguon":
            if not str(v or "").strip():
                raise ValueError("nguồn toạ độ không được để trống: phải ghi lấy từ đâu")
            clean[k] = str(v).strip()[:300]
        else:
            if v is None or str(v).strip() == "":
                if k == "utc_offset_h":
                    clean[k] = None                      # clear: let the machine derive it from longitude
                    continue
                raise ValueError("%s không được để trống" % LOCATION_KEYS[k])
            try:
                x = float(str(v).replace(",", "."))
            except (TypeError, ValueError):
                raise ValueError("%s phải là số" % LOCATION_KEYS[k])
            if not (rng[k][0] <= x <= rng[k][1]):
                raise ValueError("%s ngoài khoảng %g đến %g" % (LOCATION_KEYS[k], rng[k][0], rng[k][1]))
            clean[k] = x
    with _LOCK:
        p = location_path(project_dir)
        _backup_if_corrupt(p)
        cur = _json(p) if isinstance(_json(p), dict) else {}
        cur = {k: v for k, v in cur.items() if k in LOCATION_KEYS and v is not None}
        for k, v in clean.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        cur["saved_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    return {"saved": True}


def _write_form(p: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def save_local(project_dir: str, values: dict) -> dict:
    """Store who matched the checklist to the local procedure. All four fields are required together; none may be blank."""
    clean = {}
    for k, v in (values or {}).items():
        if k not in LOCAL_KEYS:
            raise ValueError("khóa không hợp lệ: %r" % k)
        if not str(v or "").strip():
            raise ValueError("%s không được để trống" % LOCAL_KEYS[k])
        clean[k] = str(v).strip()[:300]
    with _LOCK:
        p = local_path(project_dir)
        _backup_if_corrupt(p)
        cur = {k: v for k, v in (_json(p) if isinstance(_json(p), dict) else {}).items() if k in LOCAL_KEYS}
        cur.update(clean)
        cur["saved_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        _write_form(p, cur)
    return {"saved": True}


SIDES = {"front": "phía trước (mặt tiền)", "rear": "phía sau", "left": "bên trái", "right": "bên phải"}


def neighbour_rect(side: str, gap_mm: float, depth_mm: float, site_w_mm: float, site_d_mm: float) -> list:
    """Rectangle [x0,y0,x1,y1] (model mm) of a building on `side` of the lot, `gap_mm` from the boundary and `depth_mm` thick,
    as wide as the lot edge it faces. Model convention: the lot is [0,W]x[0,D]; the front (street) side is y<0."""
    if side not in SIDES:
        raise ValueError("phía không hợp lệ: %r (front, rear, left, right)" % side)
    W, D = float(site_w_mm), float(site_d_mm)
    if side == "front":
        return [0.0, -(gap_mm + depth_mm), W, -gap_mm]
    if side == "rear":
        return [0.0, D + gap_mm, W, D + gap_mm + depth_mm]
    if side == "left":
        return [-(gap_mm + depth_mm), 0.0, -gap_mm, D]
    return [W + gap_mm, 0.0, W + gap_mm + depth_mm, D]


def save_context(project_dir: str, values: dict, site: dict = None) -> dict:
    """Store neighbouring masses: {nguon, none?, blocks:[{id?, rect_mm:[x0,y0,x1,y1], height_mm, z0_mm?}]}. The source must be named."""
    v = values or {}
    if not str(v.get("nguon") or "").strip():
        raise ValueError("nguồn không được để trống: phải ghi lấy số liệu từ đâu")
    blocks = []
    for i, b in enumerate(v.get("blocks") or []):
        try:
            if "side" in b:                                            # easy form: which side, how far, how tall, how thick
                if not (site and site.get("width_mm") and site.get("depth_mm")):
                    raise ValueError("chưa biết kích thước lô đất của thiết kế để đặt khối theo phía")
                try:
                    gap = float(str(b["gap_m"]).replace(",", ".")) * 1000.0
                    dep = float(str(b.get("depth_m") or 8).replace(",", ".")) * 1000.0
                    hgt = float(str(b["height_m"]).replace(",", ".")) * 1000.0
                except ValueError:
                    raise ValueError("khoảng cách, bề dày và chiều cao phải là số (mét, ví dụ 6 hoặc 6,5)")
                if gap < 0 or dep <= 0 or hgt <= 0:
                    raise ValueError("khoảng cách phải >= 0, bề dày và chiều cao phải > 0")
                b = dict(b, rect_mm=neighbour_rect(b["side"], gap, dep, site["width_mm"], site["depth_mm"]), height_mm=hgt)
            r = [float(x) for x in b["rect_mm"]]
            h = float(b["height_mm"])
            z0 = float(b.get("z0_mm", 0.0))
        except (KeyError, TypeError) as e:
            raise ValueError("khối %d: thiếu hoặc sai %s (cần phía + khoảng cách + chiều cao, hoặc rect_mm + height_mm)" % (i + 1, e))
        except ValueError as e:
            raise ValueError("khối %d: %s" % (i + 1, e))
        if len(r) != 4 or r[2] <= r[0] or r[3] <= r[1] or h <= 0:
            raise ValueError("khối %d: kích thước không hợp lệ (x1>x0, y1>y0, chiều cao>0)" % (i + 1))
        blocks.append({"id": str(b.get("id") or "N%d" % (i + 1))[:40], "rect_mm": r, "height_mm": h, "z0_mm": z0})
    none = v.get("none") is True
    if not blocks and not none:
        raise ValueError("cần ít nhất một khối, hoặc xác nhận không có công trình lân cận (none=true)")
    if blocks and none:
        raise ValueError("không thể vừa có khối lân cận vừa khai báo không có")
    with _LOCK:
        p = context_path(project_dir)
        _backup_if_corrupt(p)
        _write_form(p, {"nguon": str(v["nguon"]).strip()[:300], "none": none, "blocks": blocks, "saved_at": datetime.datetime.now().isoformat(timespec="seconds")})
    return {"saved": True}


def parse_coordinates(text: str) -> dict:
    """Pull latitude/longitude out of what people actually copy: '21.03, 105.85', '21.03N 105.85E', '21°01'48"N 105°51'E',
    a Google Maps link (.../@21.03,105.85,17z or ?q=21.03,105.85). Refuses when it cannot find exactly one plausible pair."""
    import re
    t = str(text or "")
    m = re.search(r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", t) or re.search(r"[?&](?:q|ll|query)=(-?\d+(?:\.\d+)?)(?:,|%2C)(-?\d+(?:\.\d+)?)", t)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
    else:
        dms = re.findall(r"(\d{1,3})\s*[°º]\s*(\d{1,2})?\s*['′]?\s*(\d{1,2}(?:\.\d+)?)?\s*[\"″]?\s*([NSEWnsewĐB])?", t)
        parts = [d for d in dms if d[0] and (d[1] or d[3])]
        if len(parts) == 2:
            def one(d):
                v = float(d[0]) + float(d[1] or 0) / 60 + float(d[2] or 0) / 3600
                return -v if d[3].upper() in ("S", "W") else v
            lat, lon = one(parts[0]), one(parts[1])
        else:
            hemi = re.findall(r"(-?\d+(?:[.,]\d+)?)\s*°?\s*([NSEWnsew])\b", t)
            if len(hemi) == 2:
                v = {h[1].upper(): float(h[0].replace(",", ".")) * (-1 if h[1].upper() in "SW" else 1) for h in hemi}
                if "N" in v or "S" in v:
                    lat, lon = v.get("N", v.get("S")), v.get("E", v.get("W"))
                else:
                    raise ValueError("không tìm thấy vĩ độ (N/S)")
            else:
                nums = re.findall(r"-?\d+(?:[.,]\d+)?", t)
                if len(nums) != 2:
                    raise ValueError("không tìm thấy đúng hai số (vĩ độ, kinh độ) trong: %r. Ví dụ: 21.03, 105.85 hoặc dán liên kết Google Maps" % t[:60])
                lat, lon = (float(x.replace(",", ".")) for x in nums)
    if lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("toạ độ ngoài khoảng hợp lệ (vĩ độ -90..90, kinh độ -180..180)")
    return {"latitude_deg": round(lat, 6), "longitude_deg": round(lon, 6)}


def save_signers(project_dir: str, values: dict) -> dict:
    with _LOCK:
        return _save_signers(project_dir, values)


def _save_signers(project_dir: str, values: dict) -> dict:
    _backup_if_corrupt(signers_path(project_dir))
    cur = load_signers(project_dir)
    for r, x in (values or {}).items():
        if r not in SIGNER_ROLES:
            raise ValueError("vai không hợp lệ: %r" % r)
        if not isinstance(x, dict):
            raise ValueError("vai %s: cần {name, cert_no}" % r)
        name, cert = str(x.get("name") or "").strip(), str(x.get("cert_no") or "").strip()
        if bool(name) != bool(cert):
            raise ValueError("vai %s: phải điền cả tên và số chứng chỉ" % r)
        if name:
            cur[r] = {"name": name[:120], "cert_no": cert[:60]}
        else:
            cur.pop(r, None)
    p = signers_path(project_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return {"saved": True}


_NAME = re.compile(r"^[^\W_][\w. -]{0,100}$")   # unicode letters/digits (Vietnamese names), no slashes, no leading dot/space


def save_attachment(project_dir: str, need_id: str, name: str, data: bytes) -> dict:
    if need_id not in ATTACH_NEEDS:
        raise ValueError("mục này không nhận tệp đính kèm")
    name = str(name or "")
    if name in _FORM_FILES:
        raise ValueError("tên tệp này dành cho biểu mẫu")
    if name != os.path.basename(name) or "\\" in name or not _NAME.match(name) or not name.lower().endswith(ATTACH_EXT):
        raise ValueError("tên/định dạng tệp không hợp lệ (nhận: %s)" % " ".join(ATTACH_EXT))
    if not data or len(data) > ATTACH_MAX:
        raise ValueError("tệp rỗng hoặc lớn hơn %d MB (tệp lớn hơn: chép thẳng vào thư mục)" % (ATTACH_MAX // 1_000_000))
    d = _drop(project_dir, need_id)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    tmp = p + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)
    return {"saved": name, "bytes": len(data)}


def remove_attachment(project_dir: str, need_id: str, name: str) -> dict:
    if need_id not in ATTACH_NEEDS:
        raise ValueError("mục này không có tệp đính kèm")
    name = str(name or "")
    p = os.path.join(_drop(project_dir, need_id), name)
    if not name or name in _FORM_FILES or name != os.path.basename(name) or "\\" in name or name.startswith(".") or not os.path.isfile(p):
        raise ValueError("không có tệp " + name)
    os.remove(p)
    return {"removed": name}
