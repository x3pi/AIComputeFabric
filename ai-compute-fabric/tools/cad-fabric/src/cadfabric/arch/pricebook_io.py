"""Easy, checked entry of the company price book (<project>/pricebook.json): a table of exactly the codes this revision needs,
an Excel/CSV template to fill and upload, tolerant number/date parsing, and errors that name the row. Never invents a price:
the demo price is shown only as an orientation column and is never copied into the saved book."""
import csv
import datetime
import io
import json
import os
import re

DEMO_RE = re.compile(r"demo|not.?official|mẫu|mau\b", re.I)
HEAD_CODE = ("ma", "mã", "code", "work_code", "ma cong viec", "mã công việc")
HEAD_PRICE = ("gia", "giá", "don gia", "đơn giá", "price", "price_vnd", "gia vnd", "đơn giá (vnd)")
SUSPECT_RATIO = 4.0          # a price this many times above/below the demo reference is flagged (not refused): likely a unit slip (m2 vs m3, nghìn vs đồng)


def parse_price(v):
    """'1.680.000', '1,680,000', '1680000đ', '1 680 000 VND', 1680000.0 -> 1680000. Raises ValueError with a readable reason. Blank -> None."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError("không phải số")
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        t = re.sub(r"(?i)\s*(vnd|vnđ|đ|d|đồng)\s*$", "", str(v).strip())
        t = t.replace(" ", "").replace(" ", "")
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):                       # thousands separators
            t = re.sub(r"[.,]", "", t)
        elif re.fullmatch(r"\d+[.,]\d{1,2}", t):                           # decimal point (rare for VND)
            t = t.replace(",", ".")
        elif not re.fullmatch(r"\d+", t):
            raise ValueError("không đọc được số %r (ví dụ đúng: 1.680.000)" % str(v))
        x = float(t)
    if x <= 0:
        raise ValueError("giá phải lớn hơn 0 (để trống nếu chưa có giá)")
    if x != int(x):
        raise ValueError("giá VND phải là số nguyên")
    return int(x)


def parse_date(v) -> str:
    """'2026-10-01' or '01/10/2026' or '1-10-2026' or a date -> ISO; ValueError otherwise."""
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.strftime("%Y-%m-%d")
    t = str(v or "").strip()
    for pat, order in ((r"^(\d{4})-(\d{1,2})-(\d{1,2})$", "ymd"), (r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", "dmy")):
        m = re.match(pat, t)
        if m:
            a, b, c = (int(x) for x in m.groups())
            y, mo, d = (a, b, c) if order == "ymd" else (c, b, a)
            try:
                return datetime.date(y, mo, d).isoformat()
            except ValueError:
                break
    raise ValueError("ngày %r không hợp lệ (ví dụ: 01/10/2026 hoặc 2026-10-01)" % t)


def _reference():
    """code -> (unit, name, demo price) from the shipped demo book + catalog: ORIENTATION ONLY."""
    from .lib_store import load_catalog, load_norms_and_prices
    n = load_norms_and_prices()
    out = {}
    for k, v in (n.get("work_rates_vnd") or {}).items():
        out[k] = (v.get("unit"), v.get("name") or k, v.get("price_vnd"))
    for k, v in (n.get("wall_assemblies") or {}).items():
        out[k] = ("m2", v.get("name") or k, v.get("work_unit_price_vnd_m2"))
    for k, v in (load_catalog()["items"] or {}).items():
        out.setdefault(k, (v.get("unit", "bộ"), v.get("name") or k, v.get("price_vnd_demo")))
    return out


def book_path(pd: str) -> str:
    return os.path.join(os.path.abspath(pd), "pricebook.json")


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load_book(pd: str) -> dict:
    return _read(book_path(pd))


def office_book_path() -> str:
    """<office standards>/pricebook.json, or '' when the machine has no office folder."""
    from .lib_store import office_dir
    d = office_dir()
    return os.path.join(d, "pricebook.json") if d else ""


def effective_book(pd: str) -> dict:
    """The book the estimate really uses: the office book, with the project's own prices on top (per code). Each row remembers where it came
    from; meta names both sources (never one source for prices that came from two), and the date is the OLDER of the two."""
    off = _read(office_book_path()) if office_book_path() else {}
    prj = load_book(pd)

    def rates(b):
        return {k: v for k, v in (b.get("work_rates_vnd") or {}).items() if isinstance(v, dict) and v.get("price_vnd") is not None}
    ro, rp = rates(off), rates(prj)
    merged = dict(ro)
    merged.update(rp)
    srcs = [x for x in ((off.get("source_id") if ro else None), (prj.get("source_id") if rp else None)) if x]
    effs = [x for x in ((off.get("effective_from") if ro else None), (prj.get("effective_from") if rp else None)) if x]
    return {"source_id": " + ".join(srcs) if srcs else None, "effective_from": min(effs) if effs else None, "status": "COMPANY_PRICES" if merged else None,
            "vat_included": bool(prj.get("vat_included") if rp else off.get("vat_included")), "work_rates_vnd": merged,
            "_origin": {**{k: "office" for k in ro}, **{k: "project" for k in rp}}}


def write_effective(pd: str) -> str:
    """Write the merged book to <project>/.cache/pricebook.effective.json and return its path ('' when there is nothing to merge). Called by
    the engine before every estimate; the file is derived, never edited by hand."""
    off = office_book_path()
    if not (off and os.path.isfile(off)):
        return ""
    b = effective_book(pd)
    if not b["work_rates_vnd"]:
        return ""
    out = {k: v for k, v in b.items() if not k.startswith("_")}
    p = os.path.join(os.path.abspath(pd), ".cache", "pricebook.effective.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return p


def table(pd: str, rev: str = "") -> dict:
    """Rows = every work code the revision's estimate uses (else every code of the demo book), with unit, name, quantity in this
    project, the user's current price, and the demo price as orientation. Engineer-only items (no quantity yet) are listed apart."""
    ref = _reference()
    est = None
    if rev:
        p = os.path.join(os.path.abspath(pd), "revisions", rev, "cost", "estimate.json")
        try:
            with open(p, encoding="utf-8") as pf:
                est = json.load(pf)
        except (OSError, ValueError):
            est = None
    book = effective_book(pd)
    origin = book["_origin"]
    mine = {k: v.get("price_vnd") for k, v in (book.get("work_rates_vnd") or {}).items() if isinstance(v, dict)}
    used, engineer = {}, {}
    if est:
        for ln in est.get("boq_lines") or []:
            wc = ln["work_code"]
            if ln.get("qty") is None or wc.endswith("_UNSPECIFIED"):
                engineer[wc] = ln.get("unit")
                continue
            u = used.setdefault(wc, {"qty": 0.0, "unit": ln.get("unit")})
            u["qty"] += float(ln.get("qty") or 0)
    else:
        used = {k: {"qty": None, "unit": v[0]} for k, v in ref.items()}
    rows = []
    for wc in sorted(used):
        r = ref.get(wc, (used[wc]["unit"], wc, None))
        rows.append({"code": wc, "name": r[1], "unit": used[wc]["unit"] or r[0], "qty": None if used[wc]["qty"] is None else round(used[wc]["qty"], 2),
                     "price_vnd": mine.get(wc), "demo_price_vnd": r[2], "origin": origin.get(wc, "")})
    prj_meta = load_book(pd)
    return {"meta": {"source_id": prj_meta.get("source_id") or "", "effective_from": prj_meta.get("effective_from") or "", "vat_included": prj_meta.get("vat_included")},
            "office": {"exists": bool(office_book_path() and os.path.isfile(office_book_path())), "priced": sum(1 for v in origin.values() if v == "office"),
                       "source_id": _read(office_book_path()).get("source_id") if office_book_path() else None},
            "rows": rows, "engineer_items": sorted(engineer), "from_estimate": bool(est),
            "priced": sum(1 for r in rows if r["price_vnd"]), "total": len(rows)}


def validate(meta: dict, prices: dict, known: set = None) -> dict:
    """-> {errors:[{field,row,msg}], warnings:[...], clean:{code: int}}. Errors block saving; warnings do not."""
    errors, warnings, clean = [], [], {}
    src = str((meta or {}).get("source_id") or "").strip()
    if not src:
        errors.append({"field": "source_id", "msg": "Ghi nguồn giá (tên báo giá/hợp đồng/đơn giá công ty, số, ngày)"})
    elif DEMO_RE.search(src):
        errors.append({"field": "source_id", "msg": "Nguồn giá có chữ DEMO/mẫu: hãy ghi nguồn thật"})
    try:
        eff = parse_date((meta or {}).get("effective_from"))
        if eff > (datetime.date.today() + datetime.timedelta(days=366)).isoformat():
            warnings.append({"field": "effective_from", "msg": "Ngày hiệu lực ở rất xa trong tương lai: kiểm tra lại"})
    except ValueError as e:
        errors.append({"field": "effective_from", "msg": str(e)})
    ref = _reference()
    for code, v in (prices or {}).items():
        if known is not None and code not in known:
            errors.append({"row": code, "msg": "mã %s không có trong dự án này" % code})
            continue
        try:
            p = parse_price(v)
        except ValueError as e:
            errors.append({"row": code, "msg": str(e)})
            continue
        if p is None:
            continue
        clean[code] = p
        d = (ref.get(code) or (None, None, None))[2]
        if d and (p > d * SUSPECT_RATIO or p * SUSPECT_RATIO < d):
            warnings.append({"row": code, "msg": "%s: %s khác xa giá mẫu %s — kiểm tra đơn vị (m2/m3, nghìn đồng/đồng)" % (code, format(p, ",").replace(",", "."), format(d, ",").replace(",", "."))})
    if not clean:
        errors.append({"field": "prices", "msg": "Chưa nhập giá nào"})
    return {"errors": errors, "warnings": warnings, "clean": clean}


def save(pd: str, rev: str, meta: dict, prices: dict, scope: str = "project") -> dict:
    """Validate, then write the book (atomic): <project>/pricebook.json, or with scope="office" the shared <office>/pricebook.json that every
    project inherits. Existing prices not in `prices` are kept; a blank cell removes nothing."""
    t = table(pd, rev)
    known = {r["code"] for r in t["rows"]} | ({k for k in _reference()} if scope == "office" else set())
    res = validate(meta, prices, known or None)
    if res["errors"]:
        raise ValueError(json.dumps(res["errors"], ensure_ascii=False))
    if scope == "office":
        from .lib_store import office_dir
        od = office_dir(create=True)
        if not od:
            raise ValueError(json.dumps([{"msg": "máy này chưa có thư mục tiêu chuẩn văn phòng để lưu bảng giá chung"}], ensure_ascii=False))
        target = os.path.join(od, "pricebook.json")
        book = _read(target)
    else:
        target = book_path(pd)
        book = load_book(pd)
    rates = {k: v for k, v in (book.get("work_rates_vnd") or {}).items() if isinstance(v, dict)}
    ref = _reference()
    for code, p in res["clean"].items():
        old = rates.get(code, {})
        rates[code] = {"unit": old.get("unit") or (ref.get(code) or (None,))[0] or next((r["unit"] for r in t["rows"] if r["code"] == code), "-"),
                       "price_vnd": p, "scope": old.get("scope") or "work_installed", "name": old.get("name") or (ref.get(code) or (0, code))[1]}
    out = {"source_id": str(meta["source_id"]).strip(), "status": "COMPANY_PRICES", "effective_from": parse_date(meta["effective_from"]),
           "vat_included": bool(meta.get("vat_included")), "work_rates_vnd": rates, "saved_at": datetime.datetime.now().isoformat(timespec="seconds")}
    p = target
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p):
        import shutil
        shutil.copy2(p, p + ".bak-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return {"saved": True, "priced": len(rates), "scope": scope, "warnings": res["warnings"]}


def template_csv(pd: str, rev: str) -> bytes:
    """CSV (UTF-8 BOM, opens in Excel with Vietnamese intact): code, name, unit, qty, demo price (reference), YOUR price (blank)."""
    t = table(pd, rev)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ma_cong_viec", "ten", "don_vi", "khoi_luong_trong_du_an", "gia_mau_tham_khao_DEMO_khong_dung_de_chao", "don_gia_cua_ban_VND"])
    for r in t["rows"]:
        w.writerow([r["code"], r["name"], r["unit"], r["qty"] if r["qty"] is not None else "", r["demo_price_vnd"] or "", r["price_vnd"] or ""])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def read_upload(name: str, data: bytes) -> dict:
    """Read a filled CSV/XLSX: the code column and the price column are found by header (VN or EN). -> {prices:{code:raw}, problems:[...]}"""
    name = (name or "").lower()
    rows = []
    if name.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    elif name.endswith((".csv", ".txt")):
        txt = data.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(txt[:2000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(txt), dialect))
    else:
        raise ValueError("chỉ nhận .xlsx hoặc .csv")
    if not rows:
        raise ValueError("tệp rỗng")
    head = [str(c or "").strip().lower() for c in rows[0]]

    def col(names, fuzzy):
        ok = [i for i, h in enumerate(head) if not re.search(r"demo|mau|mẫu|tham_khao|tham khảo|khoi_luong|khối lượng", h)]   # never read the orientation/quantity columns as prices
        for i in ok:
            if head[i] in names:
                return i
        for i in ok:
            if any(head[i].startswith(f) or f in head[i] for f in fuzzy):
                return i
        return None
    ci = col(HEAD_CODE, ("ma_", "mã", "code"))
    pi = col(HEAD_PRICE, ("cua_ban", "của bạn", "đơn giá", "don gia", "gia", "price"))
    if ci is None or pi is None:
        raise ValueError("không thấy cột mã và cột đơn giá ở dòng đầu (cần tiêu đề như 'ma_cong_viec' và 'don_gia_cua_ban_VND'): hãy dùng tệp mẫu tải từ trang này")
    prices, problems = {}, []
    for n, r in enumerate(rows[1:], 2):
        if ci >= len(r) or not str(r[ci] or "").strip():
            continue
        code = str(r[ci]).strip()
        raw = r[pi] if pi < len(r) else None
        if raw is None or str(raw).strip() == "":
            continue
        if code in prices:
            problems.append({"row": code, "msg": "dòng %d: mã %s xuất hiện lần thứ hai, lấy dòng sau" % (n, code)})
        prices[code] = raw
    return {"prices": prices, "problems": problems}
