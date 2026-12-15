"""Requirement matrix: the brief, line by line, against what the design actually holds.

Idea taken from the MIT skill `architectural-concept-design` (references/briefing.md): one row per requirement with a
source and a status, kept up to date after every check; never invent site facts; never settle a conflict silently.

Split of work:
  * a model (the outside advisor, Claude by default) only SPLITS the brief into rows, each with a verbatim quote and at most
    one check chosen from the menu in `requirement_checks.json`. The split is cached per brief + menu (no cost on reruns).
  * code evaluates every row against the revision's own files (design_spec, check_report, qa_report, outputs). A row
    without a usable check stays in the matrix as "chưa kiểm" with the reason. Nothing is dropped.
  * site facts the brief does not state (north, setbacks...) are listed as "giả định tạm" with the value the machine used.
"""
import fnmatch, glob, hashlib, json, os, re, unicodedata

LIB_NAME = "requirement_checks.json"
CACHE = os.path.join("inputs", "requirement_rows.json")
OUT = os.path.join("reports", "requirement_matrix.json")


def load_rules(company_dir: str = None) -> dict:
    from .lib_store import _base_dir, _deep_merge, office_dir
    with open(os.path.join(_base_dir(), "norms_materials", LIB_NAME), encoding="utf-8") as f:
        rules = json.load(f)
    od = office_dir(company_dir)
    p = os.path.join(od, LIB_NAME) if od else ""
    if p and os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    return rules


def norm(s) -> str:
    """lowercase, no Vietnamese marks, single spaces: 'Bánh Cuốn' == 'banh cuon'."""
    s = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[\s_\-]+", " ", s).strip()


# ------------------------------------------------------------------ brief
def read_brief(project_dir: str, spec: dict = None) -> tuple:
    """(text, source). Order: inputs/brief.txt|md written by a person, then the request that started the project."""
    for name in ("brief.txt", "brief.md"):
        p = os.path.join(project_dir, "inputs", name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return f.read().strip(), "inputs/" + name
    p = os.path.join(project_dir, "inputs", "auto_finish.json")
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                t = str(json.load(f).get("asked_in") or "").strip()
            if t:
                cut = " — CÓ THỂ BỊ CẮT (bản cũ chỉ lưu 300 ký tự; đặt đề đầy đủ vào inputs/brief.txt)" if len(t) >= 300 else ""
                return t, "inputs/auto_finish.json (yêu cầu ban đầu trong khung chat)" + cut
        except (OSError, ValueError):
            pass
    return "", ""


def vocabulary(spec: dict, qa: dict, rules: dict, gates=None) -> dict:
    """What the design calls things, so the split can name terms the evaluator will find (it may still name absent ones)."""
    voc = {}
    for c in rules.get("collections") or []:
        seen = []
        for it in spec.get(c) or []:
            if isinstance(it, dict):
                v = " / ".join(str(it[k]) for k in ("kind", "sku", "style", "layout") if it.get(k))
                if v and v not in seen:
                    seen.append(v)
        voc[c] = seen[:60]
    voc["storeys"] = [f"{i + 1}: {s.get('name')}" for i, s in enumerate(x for x in spec.get("storeys") or [] if not x.get("is_roof"))]
    voc["stair_layouts"] = sorted({str(s.get("layout")) for s in spec.get("stairs") or [] if s.get("layout")})
    voc["color_zones"] = sorted({str(r.get("zone_id")) for r in ((qa or {}).get("paint_fidelity") or [])
                                 + (((qa or {}).get("scene_g12") or {}).get("scene_colors") or []) if r.get("zone_id")})
    voc["gates"] = list(gates or [])
    voc["spec_paths"] = ["signboard_text", "open_kitchen.applied", "elderly_friendly", "has_wc_vestibule"]
    return voc


PROMPT = """Bạn tách ĐỀ BÀI thiết kế kiến trúc thành ma trận yêu cầu. Không thiết kế, không chấm điểm.
Mỗi yêu cầu riêng biệt trong đề = một dòng. Trả về DUY NHẤT một JSON:
{"rows":[{"id":"R1","quote":"<trích NGUYÊN VĂN một đoạn ngắn của đề>","type":"<một trong types>","requirement":"<diễn đạt ngắn>",
          "check":{"kind":"<một trong kinds>", ...tham số} | null, "why_no_check":"<nếu check null>"}],
 "conflicts":[{"rows":["R2","R5"],"why":"<hai yêu cầu không thể cùng đạt>"}]}
Quy tắc:
- quote phải chép đúng từng chữ trong đề (để người đọc tìm lại được). Không gộp hai yêu cầu vào một dòng.
- Chỉ dùng kind trong danh mục. Không có kind phù hợp -> check null + why_no_check. Đừng ép.
- Dữ kiện khu đất (rộng, sâu, lùi trước/sau, hướng bắc) CHỈ ghi khi đề nói rõ con số; đề không nói thì KHÔNG tạo dòng.
  "mặt tiền 5 m" là chiều rộng lô (width_mm), không phải khoảng lùi.
- storey là số tầng 1,2,3... theo đề. terms viết tiếng Việt và/hoặc theo từ vựng hồ sơ dưới đây; nếu hồ sơ không có thứ đề đòi,
  vẫn viết terms theo lời đề (máy sẽ báo chưa đạt).
- conflicts chỉ khi hai yêu cầu THỰC SỰ loại trừ nhau; không có thì [].
DANH MỤC PHÉP KIỂM: {kinds}
types: {types}
collections: {collections}; site_facts.key: {site_keys}; deliverables: {deliverables}
TỪ VỰNG HỒ SƠ HIỆN CÓ: {vocab}
ĐỀ BÀI:
<<<
{brief}
>>>"""


def _cache_key(brief: str, rules: dict, voc: dict) -> str:
    h = hashlib.sha256()
    for part in (brief, json.dumps(rules.get("kinds"), sort_keys=True), json.dumps(voc, sort_keys=True, ensure_ascii=False)):
        h.update(part.encode("utf-8"))
    return h.hexdigest()[:16]


def split_brief(project_dir: str, brief: str, rules: dict, voc: dict, cfg: dict = None, chat=None) -> dict:
    """Rows from the model, cached in <project>/inputs/requirement_rows.json. `chat(system, user) -> text` is injectable."""
    key = _cache_key(brief, rules, voc)
    cp = os.path.join(project_dir, CACHE)
    try:
        with open(cp, encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("key") == key and isinstance(cached.get("rows"), list):
            return dict(cached, cached=True)
    except (OSError, ValueError):
        pass
    user = (PROMPT.replace("{kinds}", json.dumps(rules.get("kinds"), ensure_ascii=False))
            .replace("{types}", json.dumps(rules.get("types"), ensure_ascii=False))
            .replace("{collections}", ", ".join(rules.get("collections") or []))
            .replace("{site_keys}", ", ".join(x["key"] for x in rules.get("site_facts") or []))
            .replace("{deliverables}", ", ".join(rules.get("deliverables") or {}))
            .replace("{vocab}", json.dumps(voc, ensure_ascii=False))
            .replace("{brief}", brief))
    if chat is None:
        chat = _default_chat(cfg, rules)
    text, model = chat("Bạn là trợ lý lập ma trận yêu cầu cho văn phòng kiến trúc. Chỉ trả JSON.", user)
    from .archviz.qa import _extract_json_obj
    obj = _extract_json_obj(text) or {}
    doc = {"key": key, "model": model, "rows": obj.get("rows") if isinstance(obj.get("rows"), list) else [],
           "conflicts": obj.get("conflicts") if isinstance(obj.get("conflicts"), list) else []}
    if not doc["rows"]:
        raise ValueError("mô hình không trả dòng yêu cầu nào: " + str(text)[:300])
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return dict(doc, cached=False)


def _default_chat(cfg, rules):
    from .. import advisors, config
    from ..llm import LLM
    c = cfg or config.load()
    ext_id, ext_mod, ext_eff, _vis, ext_lbl = advisors.resolve_external_reviewer(c, "qwen")
    use_id = ext_id or "claude"
    m = rules.get("model") or {}

    def chat(system, user):
        reply, _u = advisors.chat_model(c, use_id, LLM(c, timeout=int(m.get("timeout_s") or 240)), system, user,
                                        timeout=int(m.get("timeout_s") or 240), max_tokens=int(m.get("max_tokens") or 6000),
                                        temperature=float(m.get("temperature") or 0.1), submodel=ext_mod or None, effort=ext_eff or None)
        return reply, ext_lbl or use_id
    return chat


# ------------------------------------------------------------------ evaluation (code only)
def validate_check(chk, rules: dict) -> str:
    """'' when usable, else the reason it is not."""
    if not isinstance(chk, dict):
        return "không có phép kiểm phù hợp"
    k = chk.get("kind")
    spec = (rules.get("kinds") or {}).get(k)
    if not spec:
        return f"loại phép kiểm {k!r} không có trong danh mục"
    miss = [p for p in spec.get("required") or [] if chk.get(p) in (None, "", [])]
    if miss:
        return f"phép kiểm {k} thiếu tham số {', '.join(miss)}"
    if k == "element" and chk.get("collection") not in (rules.get("collections") or []):
        return f"nhóm {chk.get('collection')!r} không có trong hồ sơ"
    if k == "site_dim" and chk.get("key") not in [x["key"] for x in rules.get("site_facts") or []]:
        return f"dữ kiện đất {chk.get('key')!r} không có"
    if k == "deliverable" and chk.get("item") not in (rules.get("deliverables") or {}):
        return f"hồ sơ {chk.get('item')!r} không có trong danh mục"
    return ""


def _terms(v) -> list:
    return [norm(t) for t in (v if isinstance(v, list) else [v]) if norm(t)]


def _storey_id(spec, n):
    if n in (None, "", 0):
        return None
    try:
        i = int(n)
    except (TypeError, ValueError):
        return str(n)
    used = [s for s in spec.get("storeys") or [] if not s.get("is_roof")]
    return used[i - 1]["id"] if 1 <= i <= len(used) else f"#{i}"


def _text_of(it: dict, fields) -> str:
    return norm(" ".join(str(it.get(f) or "") for f in fields))


class Ctx:
    def __init__(self, project_dir, rev, rdir, spec, qa, checks, rules, slots=None):
        self.pd, self.rev, self.rdir, self.spec, self.qa, self.checks, self.rules = project_dir, rev, rdir, spec, qa, checks, rules
        self.slots = slots          # {fixture id: MẪU_THẬT | KHỐI_VẼ | ...} from the last render, None when not rendered


def _r(status, evidence):
    return {"status": status, "evidence": evidence}


def ev_site_dim(c, ctx):
    fact = next(x for x in ctx.rules["site_facts"] if x["key"] == c["key"])
    have = (ctx.spec.get("site") or {}).get(c["key"])
    if have is None:
        return _r("unchecked", f"hồ sơ không ghi {fact['label']}")
    try:
        want = float(c["value"])
    except (TypeError, ValueError):
        return _r("unchecked", f"giá trị đề {c['value']!r} không phải số")
    ok = abs(float(have) - want) <= float(fact.get("tol") or 0)
    return _r("met" if ok else "conflict", f"đề {want:g} {fact['unit']}, hồ sơ {float(have):g} {fact['unit']}")


def ev_storey_count(c, ctx):
    st = ctx.spec.get("storeys") or []
    used, roof = [s for s in st if not s.get("is_roof")], [s for s in st if s.get("is_roof")]
    ok = len(used) == int(c["count"]) and (not c.get("roof_level") or bool(roof))
    ev = f"hồ sơ {len(used)} tầng sử dụng" + (f" + {len(roof)} tầng mái" if roof else "")
    return _r("met" if ok else "not_met", ev)


def _find(items, terms, fields, storey, room_names=None):
    """Items whose own words hold a term. The room an item sits in is taken out of its name first: 'Trần ... (Phòng ăn
    tầng 2 rèm voan)' is a ceiling, not a curtain (12-10: the curtain row matched 4 ceilings/walls of that room)."""
    out = []
    for it in items or []:
        if not isinstance(it, dict) or (storey and it.get("storey_id") != storey):
            continue
        t = _text_of(it, fields)
        room = norm((room_names or {}).get(it.get("space_id")) or it.get("space_name") or "")
        if room and "space_id" in it:
            t = t.replace(room, " ")
            # names are often cut short: drop any tail of the item name that is the start of the room name
            t = re.sub(r"\(\s*" + re.escape(room[:12]) + r"[^)]*\)?", " ", t) if len(room) >= 12 else t
        if any(x in t for x in terms):
            out.append(it)
    return out


def ev_space(c, ctx):
    sid = _storey_id(ctx.spec, c.get("storey"))
    hit = _find(ctx.spec.get("spaces"), _terms(c["terms"]), ["name", "kind", "id"], sid)
    where = f" ở {sid}" if sid else ""
    if hit:
        return _r("met", f"{len(hit)} không gian{where}: " + "; ".join(str(h.get("name")) for h in hit[:3]))
    return _r("not_met", f"không thấy không gian nào khớp {c['terms']}{where}")


def ev_element(c, ctx):
    sid = _storey_id(ctx.spec, c.get("storey"))
    rooms = {sp.get("id"): sp.get("name") for sp in ctx.spec.get("spaces") or []}
    hit = _find(ctx.spec.get(c["collection"]), _terms(c["terms"]), ctx.rules.get("search_fields") or ["name"], sid, rooms)
    n_min = int(c.get("min_count") or 1)
    where = f" ở {sid}" if sid else ""
    if len(hit) < n_min:
        return _r("not_met", f"{len(hit)}/{n_min} {c['collection']} khớp {c['terms']}{where}")
    ev = f"{len(hit)} món{where}: " + "; ".join(str(h.get("name") or h.get("sku") or h.get("id"))[:60] for h in hit[:2])
    if not c.get("need_real_model"):
        return _r("met", ev)
    if c["collection"] != "fixtures":     # facade/interior/railing pieces are built from their parameters, never swapped for a model
        return _r("met", ev + " — dựng theo thông số trong hồ sơ (không phải mẫu 3D tải về)")
    if ctx.slots is None:
        return _r("unchecked", ev + " — chưa có báo cáo diễn họa để biết món có mẫu 3D thật trong ảnh không")
    mine = [ctx.slots[h.get("id")] for h in hit if h.get("id") in ctx.slots]
    if not mine:
        return _r("unchecked", ev + " — diễn họa không ghi món này")
    drawn = [m for m in mine if m != "MẪU_THẬT"]
    if not drawn:
        return _r("met", ev + f" — {len(mine)} món có mẫu 3D thật trong ảnh")
    return _r("not_met", ev + f" — trong ảnh {len(drawn)}/{len(mine)} món còn khối tự vẽ")


def ev_stair(c, ctx):
    st = ctx.spec.get("stairs") or []
    want = norm(c["layout"])
    lay = [norm(s.get("layout") or "") for s in st]
    # one staircase = one flight per storey pair, stacked: count staircases as the most flights leaving any one storey
    per = {}
    for s in st:
        per[s.get("storey_id")] = per.get(s.get("storey_id"), 0) + 1
    n = max(per.values()) if per else 0
    ok = bool(st) and all(want.split()[0] in x for x in lay) and (not c.get("count") or n == int(c["count"]))
    return _r("met" if ok else "not_met", f"{n} thang ({len(st)} vế qua {len(per)} tầng), kiểu {sorted(set(s.get('layout') for s in st))}")


def ev_spec_value(c, ctx):
    cur = ctx.spec
    for p in str(c["path"]).split("."):
        cur = cur.get(p) if isinstance(cur, dict) else None
    if cur is None:
        return _r("not_met", f"hồ sơ không có {c['path']}")
    ok = norm(cur) == norm(c["equals"]) or (isinstance(cur, bool) and norm(c["equals"]) == norm(str(cur)))
    return _r("met" if ok else "not_met", f"hồ sơ {c['path']} = {str(cur)[:60]!r}")


def ev_color(c, ctx):
    q = ctx.qa or {}
    rows = (q.get("paint_fidelity") or []) + (((q.get("scene_g12") or {}).get("scene_colors")) or [])
    if not rows:
        return _r("unchecked", "chưa có báo cáo đo màu ảnh")
    terms = _terms(c["zones"])
    hit = [r for r in rows if any(t in norm(r.get("zone_id")) for t in terms)]
    if not hit:
        return _r("unchecked", f"không có vùng đo màu nào khớp {c['zones']} (máy chưa đo màu thứ này)")
    worst = "FAIL" if any(r.get("status") == "FAIL" for r in hit) else ("WARN" if any(r.get("status") == "WARN" for r in hit) else "PASS")
    ev = "; ".join(f"{r.get('zone_id')}@{str(r.get('shot'))[:14]} đo {r.get('mean_hex')} vs {r.get('albedo_hex')} ({r.get('status')})" for r in hit[:3])
    if worst == "FAIL":
        return _r("not_met", ev)
    return _r("met_warn" if worst == "WARN" else "met", ev)


def ev_gate(c, ctx):
    g = norm(c["gate"]).split()[0]
    for res in ctx.checks:
        if norm(res.get("gate") or res.get("name")).startswith(g):
            st = res.get("status") or ("PASS" if res.get("ok") else "FAIL")
            m = {"PASS": "met", "FAIL": "not_met"}.get(st, "unchecked")
            return _r(m, f"{res.get('gate') or res.get('name')}: {st}")
    return _r("unchecked", f"không tìm thấy cổng {c['gate']}")


def ev_deliverable(c, ctx):
    d = ctx.rules["deliverables"][c["item"]]
    files = sorted({f for g in d.get("globs") or [] for f in glob.glob(os.path.join(ctx.rdir, g))})
    files = [f for f in files if not any(norm(x) in norm(os.path.basename(f)) for x in d.get("exclude_terms") or [])]
    return _r("met" if files else "not_met", f"{len(files)} tệp {d['label']}" + (f": {', '.join(os.path.basename(f) for f in files[:3])}" if files else ""))


EVALUATORS = {"site_dim": ev_site_dim, "storey_count": ev_storey_count, "space": ev_space, "element": ev_element,
              "stair": ev_stair, "spec_value": ev_spec_value, "color": ev_color, "gate": ev_gate, "deliverable": ev_deliverable}


def evaluate(split: dict, brief: str, ctx: Ctx) -> dict:
    rules = ctx.rules
    nb = norm(brief)
    rows, stated = [], set()
    for i, r in enumerate(split.get("rows") or []):
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or f"R{i + 1}")
        quote = str(r.get("quote") or "").strip()
        row = {"id": rid, "quote": quote, "type": r.get("type") or "", "requirement": r.get("requirement") or quote,
               "source": "đề bài" if quote and norm(quote) in nb else "KHÔNG khớp nguyên văn đề — kiểm lại", "check": r.get("check")}
        why = validate_check(r.get("check"), rules)
        if why:
            row.update(status="unchecked", evidence=(r.get("why_no_check") or why))
        else:
            if r["check"]["kind"] == "site_dim":
                stated.add(r["check"]["key"])
            try:
                row.update(EVALUATORS[r["check"]["kind"]](r["check"], ctx))
            except Exception as exc:  # noqa: BLE001 - one bad row never sinks the matrix
                row.update(status="unchecked", evidence=f"lỗi khi kiểm: {str(exc)[:160]}")
        rows.append(row)
    ids = {x["id"] for x in rows}
    conflicts = []
    for cf in split.get("conflicts") or []:
        if isinstance(cf, dict) and [x for x in cf.get("rows") or [] if x in ids]:
            conflicts.append({"rows": [x for x in cf["rows"] if x in ids], "why": str(cf.get("why") or ""), "by": "AI nêu khi tách đề"})
    for x in rows:
        if x["status"] == "conflict":
            conflicts.append({"rows": [x["id"]], "why": "đề và hồ sơ khác nhau: " + x["evidence"], "by": "máy đo"})
    site = ctx.spec.get("site") or {}
    assumed = []
    for f in rules.get("site_facts") or []:
        if f["key"] not in stated:
            v = site.get(f["key"])
            assumed.append({"key": f["key"], "label": f["label"], "value": v, "unit": f["unit"], "status": "assumed",
                            "evidence": f"đề không nói; máy đặt {v if v is not None else '(trống)'} {f['unit']}"})
    counts = {}
    for x in rows:
        counts[x["status"]] = counts.get(x["status"], 0) + 1
    counts["assumed"] = len(assumed)
    label = (ctx.spec.get("site") or {}).get("status")
    return {"rev": ctx.rev, "rows": rows, "conflicts": conflicts, "site_assumed": assumed, "counts": counts,
            "site_label_in_spec": label, "statuses": rules.get("statuses"),
            "note": "AI chỉ tách đề thành dòng; đạt/chưa đạt do code đọc hồ sơ của chính bản này."}


def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def build(project_dir: str, rev: str, cfg: dict = None, chat=None) -> dict:
    """Split (cached) + evaluate + write <rev>/reports/requirement_matrix.json."""
    from . import engine as E
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _load(os.path.join(rdir, "design_spec.json"), {}) or {}
    qa = _load(os.path.join(rdir, "archviz", "reports", "qa_report.json"), {}) or {}
    chk = _load(os.path.join(rdir, "build", "check_report.json"), {}) or {}
    checks = list(chk.get("results") or []) + list(((qa.get("gates") or {}).get("gates")) or [])
    rules = load_rules()
    brief, src = read_brief(project_dir, spec)
    if not brief:
        doc = {"rev": rev, "rows": [], "conflicts": [], "site_assumed": [], "counts": {}, "brief_source": "",
               "error": "không tìm thấy đề bài (inputs/brief.txt hoặc yêu cầu ban đầu)"}
    else:
        voc = vocabulary(spec, qa, rules, [str(x.get("gate") or x.get("name")) for x in checks])
        split = split_brief(project_dir, brief, rules, voc, cfg=cfg, chat=chat)
        slots = None
        if qa:
            try:
                from . import dashboard as D
                slots = {f.get("id"): f.get("status") for f in D.asset_slots(project_dir, rev).get("fixtures") or []}
            except Exception:  # noqa: BLE001 - no slots = "chưa kiểm", never a wrong "đạt"
                slots = None
        doc = evaluate(split, brief, Ctx(project_dir, rev, rdir, spec, qa, checks, rules, slots))
        doc.update(brief_source=src, split_model=split.get("model"), split_cached=split.get("cached"), brief=brief)
    out = os.path.join(rdir, OUT)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    doc["path"] = out
    return doc


def summary_line(doc: dict) -> str:
    c, st = doc.get("counts") or {}, doc.get("statuses") or load_rules().get("statuses") or {}
    n = len(doc.get("rows") or [])
    parts = [f"{c[k]} {st.get(k, k)}" for k in ("met", "met_warn", "not_met", "conflict", "unchecked") if c.get(k)]
    return f"{n} yêu cầu: " + ", ".join(parts) + (f"; {c['assumed']} dữ kiện đất giả định tạm" if c.get("assumed") else "")


def as_text(doc: dict) -> str:
    st = doc.get("statuses") or load_rules().get("statuses") or {}
    L = ["MA TRẬN YÊU CẦU ĐỀ BÀI — bản " + str(doc.get("rev") or ""),
         "Mỗi dòng: câu trích nguyên văn từ đề -> phép kiểm -> kết quả đo trên hồ sơ của chính bản này.",
         "AI chỉ tách đề thành dòng; đạt / chưa đạt do code đọc hồ sơ. Dòng 'chưa kiểm' = máy chưa có cách đo, cần người xem.",
         "Nguồn đề bài: " + str(doc.get("brief_source") or "(không có)"), ""]
    if doc.get("error"):
        return "\n".join(L + ["LỖI: " + doc["error"]]) + "\n"
    L.append("Tóm tắt: " + summary_line(doc))
    L.append("")
    for x in doc.get("rows") or []:
        L.append(f"[{st.get(x['status'], x['status']).upper()}] {x['id']} ({x.get('type')}) {x.get('requirement')}")
        L.append(f"    đề: \"{x.get('quote')}\"" + ("" if x.get("source") == "đề bài" else f"  ⚠ {x.get('source')}"))
        L.append(f"    đo: {x.get('evidence')}")
    if doc.get("site_assumed"):
        L += ["", "DỮ KIỆN KHU ĐẤT ĐỀ KHÔNG NÓI — máy tự đặt, cần chủ đầu tư xác nhận:"]
        for a in doc["site_assumed"]:
            L.append(f"  - {a['label']}: {a['evidence']}")
        if doc.get("site_label_in_spec") == "USER_CONFIRMED":
            L.append("  (Lưu ý: hồ sơ gắn nhãn khu đất 'USER_CONFIRMED' cho cả khối; nhãn đó chỉ đúng với các số đề có ghi.)")
    if doc.get("conflicts"):
        L += ["", "XUNG ĐỘT — không tự giải quyết, cần người quyết:"]
        for cf in doc["conflicts"]:
            L.append(f"  - {', '.join(cf['rows'])}: {cf['why']} ({cf['by']})")
    return "\n".join(L) + "\n"
