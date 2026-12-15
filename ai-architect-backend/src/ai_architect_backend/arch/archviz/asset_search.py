"""Find a real asset before drawing a procedural stand-in: search the approved local registry and licensed online
catalogs (Poly Haven, ambientCG), import a chosen result, and keep per-project choices (which asset stands for which
planned element). Sources, synonyms and SKU -> category rules are data (`arch_libraries/norms_materials/asset_search.json`,
office override `<office_dir>/asset_search.json`).

Rules kept from the registry: only a provider with a reviewed license record (`archviz_asset_catalog.license_by_provider`)
can be imported; every import and every choice records the person who made it; a choice only changes the picture
(BOQ / IFC keep the SKU).
"""
from ... import tunables as _tn
import datetime
import json
import os
import re
import time
import unicodedata
import urllib.parse

from ... import config
from . import registry

USER_AGENT = registry.USER_AGENT


# ---------------------------------------------------------------- rules (data)
def _base_rules_path() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "arch_libraries", "norms_materials", "asset_search.json")


def load_rules(company_dir: str = None) -> dict:
    """Base rules <- office `asset_search.json` (top-level keys merged one level deep)."""
    from ..lib_store import office_dir
    with open(_base_rules_path(), encoding="utf-8") as f:
        doc = json.load(f)
    od = office_dir(company_dir)
    p = os.path.join(od, "asset_search.json") if od else ""
    if p and os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            extra = json.load(f)
        for k, v in extra.items():
            if isinstance(v, dict) and isinstance(doc.get(k), dict):
                doc[k] = {**doc[k], **v}
            else:
                doc[k] = v
    return doc


def category_for_sku(sku: str, rules: dict = None) -> str:
    rules = rules or load_rules()
    for r in ((rules.get("sku_category") or {}).get("rules") or []):
        if r.get("sku_contains") and r["sku_contains"] in str(sku or ""):
            return r.get("category") or ""
    return ""


# ---------------------------------------------------------------- query expansion
def _fold(s: str) -> str:
    """Lower case, Vietnamese accents kept (synonym keys are accented) and a second, accent-free form for matching."""
    return " ".join(str(s or "").lower().split())


def _strip_accents(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def expand_query(query: str, category: str = "", rules: dict = None) -> list:
    """-> list of English/Vietnamese terms: longest Vietnamese phrases first, plus the category's search terms."""
    rules = rules or load_rules()
    q = _fold(query)
    vi = rules.get("vi_en") or {}
    terms = []
    rest = q
    for key in sorted(vi, key=len, reverse=True):
        k = _fold(key)
        if k and re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", rest):
            terms += vi[key]
            rest = re.sub(r"(?<!\w)" + re.escape(k) + r"(?!\w)", " ", rest)
    terms += [t for t in re.split(r"[\s,;/]+", rest) if len(t) > 1]
    if category:
        terms += ((rules.get("category_terms") or {}).get(category) or {}).get("terms") or []
    out, seen = [], set()
    for t in terms:
        t = _fold(t)
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _score(terms: list, name: str, tags: list, cats: list, desc: str = "", want_cats: list = None) -> float:
    hay_name = _fold(name)
    tagset = {_fold(t) for t in tags or []}
    catset = {_fold(c) for c in cats or []}
    hay = " ".join([hay_name, " ".join(tagset), " ".join(catset), _fold(desc)])
    hay_na = _strip_accents(hay)
    s = 0.0
    for t in terms:
        if t in tagset or t in catset:
            s += 3
        elif t in hay_name:
            s += 2.5
        elif re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", hay) or re.search(r"(?<!\w)" + re.escape(_strip_accents(t)) + r"(?!\w)", hay_na):
            s += 1
    if want_cats and catset & {_fold(c) for c in want_cats}:
        s += 2
    return s


def _head_hit(terms: list, name: str, tags: list, cats: list) -> bool:
    """Every word of the category's head term (terms[0], e.g. 'round table') appears in the name/tags/categories,
    in any order: 'Round Wooden Table' is a round table, 'Chinese Console Table' is not."""
    if not terms:
        return False
    words = re.findall(r"\w+", _strip_accents(_fold(" ".join([name or ""] + list(tags or []) + list(cats or [])))))
    have = set(words) | {w[:-1] for w in words if w.endswith("s")}
    return all(w in have for w in re.findall(r"\w+", _strip_accents(_fold(terms[0]))))


# ---------------------------------------------------------------- online indexes (cached)
def _http_json(url: str, timeout: int = 20):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _index_dir(cfg: dict = None) -> str:
    d = os.path.join(registry.archviz_cache_dir(cfg), "online_index")
    os.makedirs(d, exist_ok=True)
    return d


def polyhaven_index(kind: str = "model_3d", cfg: dict = None, rules: dict = None, offline: bool = False) -> dict:
    """{asset_id: info} for one Poly Haven type, cached on disk (refreshed after index_max_age_hours)."""
    rules = rules or load_rules()
    ph = (rules.get("providers") or {}).get("polyhaven") or {}
    t = (ph.get("kinds") or {}).get(kind)
    if not t:
        return {}
    p = os.path.join(_index_dir(cfg), f"polyhaven_{t}.json")
    max_age = float(ph.get("index_max_age_hours") or 24) * 3600
    fresh = os.path.isfile(p) and (time.time() - os.path.getmtime(p)) < max_age
    if not fresh and not offline:
        try:
            data = _http_json(f"https://api.polyhaven.com/assets?t={urllib.parse.quote(t)}")
            if isinstance(data, dict) and data:
                tmp = p + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                os.replace(tmp, p)
        except Exception:  # noqa: BLE001  (offline / API down: use the last index if any)
            pass
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _search_polyhaven(terms, kind, category, rules, cfg, offline, limit):
    idx = polyhaven_index(kind, cfg, rules, offline)
    want = ((rules.get("category_terms") or {}).get(category) or {}).get("polyhaven_categories") or []
    rows = []
    for pid, a in idx.items():
        s = _score(terms, a.get("name") or pid, a.get("tags") or [], a.get("categories") or [], a.get("description") or "", want)
        if terms and s <= 0:
            continue
        dims = a.get("dimensions")
        rows.append({"source": "polyhaven", "provider": "polyhaven", "provider_id": pid, "kind": kind, "name": a.get("name") or pid,
                     "thumbnail_url": a.get("thumbnail_url") or f"https://cdn.polyhaven.com/asset_img/thumbs/{pid}.png?width=256&height=256",
                     "dimensions_mm": [round(float(v)) for v in dims] if isinstance(dims, list) and len(dims) == 3 else None,
                     "tags": a.get("tags") or [], "provider_categories": a.get("categories") or [], "polycount": a.get("polycount"),
                     "page_url": f"https://polyhaven.com/a/{pid}", "score": s + min(2.0, float(a.get("download_count") or 0) / 200000.0),
                     "match": _score(terms, a.get("name") or pid, a.get("tags") or [], a.get("categories") or [], a.get("description") or ""),
                     "head": _head_hit(terms, a.get("name") or pid, a.get("tags") or [], a.get("categories") or [])})
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    return rows[:limit]


def _search_ambientcg(terms, kind, category, rules, cfg, offline, limit):
    ac = (rules.get("providers") or {}).get("ambientcg") or {}
    t = (ac.get("kinds") or {}).get(kind)
    if not t or offline or not terms:
        return []
    q = " ".join(terms[:4])
    url = ("https://ambientcg.com/api/v2/full_json?type=%s&q=%s&limit=%d&include=previewData,tagData,displayData"
           % (urllib.parse.quote(t), urllib.parse.quote(q), int(ac.get("limit") or limit)))
    try:
        data = _http_json(url)
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for a in data.get("foundAssets") or []:
        pid = a.get("assetId")
        if not pid:
            continue
        prev = a.get("previewImage") or {}
        rows.append({"source": "ambientcg", "provider": "ambientcg", "provider_id": pid, "kind": kind, "name": a.get("displayName") or pid,
                     "thumbnail_url": prev.get("256-PNG") or prev.get("128-PNG") or "", "dimensions_mm": None,
                     "tags": a.get("tags") or [], "provider_categories": [a.get("displayCategory") or ""],
                     "page_url": f"https://ambientcg.com/view?id={pid}",
                     "score": _score(terms, a.get("displayName") or pid, a.get("tags") or [], [a.get("displayCategory") or ""])})
        rows[-1]["match"] = rows[-1]["score"]
        rows[-1]["head"] = _head_hit(terms, rows[-1]["name"], rows[-1]["tags"], rows[-1]["provider_categories"])
    rows.sort(key=lambda r: -r["score"])
    return rows[:limit]


def _bk_query(text: str, rules: dict, cfg: dict = None, offline: bool = False, page_size: int = None) -> list:
    """One BlenderKit search (free models only), cached on disk for query_max_age_hours (be gentle with the API)."""
    import hashlib
    bk = (rules.get("providers") or {}).get("blenderkit") or {}
    n = int(page_size or bk.get("page_size") or 40)
    q = f"asset_type:model order:-score is_free:true {text}".strip()
    p = os.path.join(_index_dir(cfg), "blenderkit_" + hashlib.sha256(f"{q}|{n}".encode()).hexdigest()[:24] + ".json")
    fresh = os.path.isfile(p) and (time.time() - os.path.getmtime(p)) < float(bk.get("query_max_age_hours", 24)) * 3600
    if fresh or (offline and os.path.isfile(p)):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    if offline:
        return []
    data = _http_json(str(bk.get("api") or "https://www.blenderkit.com/api/v1").rstrip("/") + "/search/?query="
                      + urllib.parse.quote(q) + f"&page_size={n}")
    res = list((data or {}).get("results") or [])
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    os.replace(tmp, p)
    return res


def _bk_usable(a: dict, bk: dict) -> str:
    """'' when a BlenderKit record may be imported automatically, else the reason (licence, style, size of mesh...)."""
    dp = a.get("dictParameters") or {}
    if not a.get("isFree") or a.get("canDownload") is False:
        return "không miễn phí"
    if a.get("license") not in set(bk.get("licenses") or ["royalty_free", "cc_zero"]):
        return f"giấy phép {a.get('license')}"
    if bk.get("model_styles") and dp.get("modelStyle") not in bk["model_styles"]:
        return f"kiểu {dp.get('modelStyle')}"
    if bk.get("production_levels") and dp.get("productionLevel") not in bk["production_levels"]:
        return f"mức hoàn thiện {dp.get('productionLevel')}"
    if float(dp.get("faceCount") or 0) > float(bk.get("max_faces") or 4e5):
        return f"{dp.get('faceCount')} mặt"
    if not any(f.get("fileType") == "gltf" and f.get("downloadUrl") for f in a.get("files") or []):
        return "không có bản glTF"
    return ""


def _bk_dims_mm(a: dict):
    dp = a.get("dictParameters") or {}
    try:
        d = [float(dp.get(k) or 0) * 1000.0 for k in ("dimensionX", "dimensionY", "dimensionZ")]
    except (TypeError, ValueError):
        return None
    return [round(v) for v in d] if min(d) > 0 else None


def _search_blenderkit(terms, kind, category, rules, cfg, offline, limit):
    if kind != "model_3d" or not terms:
        return []
    bk = (rules.get("providers") or {}).get("blenderkit") or {}
    raw = _bk_query(terms[0], rules, cfg, offline)
    rows = []
    for a in raw:
        pid = str(a.get("assetBaseId") or "")
        if not pid or _bk_usable(a, bk):
            continue
        name, tags = a.get("name") or pid, list(a.get("tags") or [])
        cats = [str(a.get("category") or "")]
        rows.append({"source": "blenderkit", "provider": "blenderkit", "provider_id": pid, "kind": kind, "name": name,
                     "thumbnail_url": a.get("thumbnailMiddleUrl") or a.get("thumbnailSmallUrl") or "",
                     "dimensions_mm": _bk_dims_mm(a), "tags": tags, "provider_categories": cats,
                     "polycount": (a.get("dictParameters") or {}).get("faceCount"), "source_license": a.get("license"),
                     "page_url": f"https://www.blenderkit.com/asset-gallery-detail/{a.get('id')}/",
                     "score": _score(terms, name, tags, cats, a.get("description") or ""),
                     "match": _score(terms, name, tags, cats, a.get("description") or ""),
                     "head": _head_hit(terms, name, tags, cats)})
    rows = [r for r in rows if r["score"] > 0]
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    return rows[:limit]


def _bk_record(pid: str, cfg: dict = None) -> dict:
    """The live API record of one BlenderKit asset (by its base id), checked against the same rules as search."""
    rules = load_rules()
    bk = (rules.get("providers") or {}).get("blenderkit") or {}
    data = _http_json(str(bk.get("api") or "https://www.blenderkit.com/api/v1").rstrip("/") + "/search/?query="
                      + urllib.parse.quote(f"asset_base_id:{pid}") + "&page_size=1")
    res = [a for a in ((data or {}).get("results") or []) if str(a.get("assetBaseId")) == pid]
    if not res:
        raise ValueError(f"BlenderKit không có mẫu {pid}")
    why = _bk_usable(res[0], bk)
    if why:
        raise ValueError(f"BlenderKit {pid}: không nhập tự động ({why})")
    return res[0]


def _search_local(terms, kind, category, cfg, limit):
    reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    rows = []
    for aid, rec in reg.items():
        if kind and rec.get("kind") != kind:
            continue
        cat_ok = bool(category) and str(rec.get("category") or "").startswith(category)
        if category and not cat_ok:
            continue                                     # a slot asks for one kind of thing: other local assets are noise
        s = _score(terms, aid + " " + str(rec.get("provider_id") or ""), rec.get("tags") or [], [rec.get("category") or ""])
        if cat_ok:
            s += 4
        if terms and s <= 0 and not cat_ok:
            continue
        meta = rec.get("meta") or {}
        rows.append({"source": "local", "asset_id": aid, "provider": rec.get("provider"), "provider_id": rec.get("provider_id"), "kind": rec.get("kind"),
                     "name": aid, "category": rec.get("category"), "thumbnail_url": meta.get("thumbnail_url") or _known_thumb(rec),
                     "dimensions_mm": meta.get("dimensions_mm"), "tags": rec.get("tags") or [], "license_id": rec.get("license_id"),
                     "render_only": not rec.get("redistribute_model"), "score": s + 1.0,
                     "match": s - (4 if cat_ok else 0) + (3 if cat_ok else 0), "head": cat_ok})   # filed under this exact category = relevant
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    return rows[:limit]


def _known_thumb(rec: dict) -> str:
    if rec.get("provider") == "polyhaven" and rec.get("provider_id"):
        return f"https://cdn.polyhaven.com/asset_img/thumbs/{rec['provider_id']}.png?width=256&height=256"
    thumb = os.path.join(rec.get("local_dir") or "", "thumbnail.png")
    return "file:" + thumb if os.path.isfile(thumb) else ""


def fixture_limits(category: str = "", rules: dict = None) -> dict:
    """min/max footprint and height ratios for a real model standing in for a design element of `category`."""
    fc = (rules or load_rules()).get("fixture_choice") or {}
    out = {k: float(fc[k]) for k in ("min_footprint_ratio", "max_footprint_ratio", "min_height_ratio", "max_height_ratio") if fc.get(k) is not None}
    by = {k: v for k, v in (fc.get("by_category") or {}).items() if not k.startswith("_") and isinstance(v, dict)}
    for k in sorted(by, key=len):
        if category and str(category).startswith(k):
            out.update({kk: float(vv) for kk, vv in by[k].items() if kk in ("min_footprint_ratio", "max_footprint_ratio", "min_height_ratio", "max_height_ratio")})
            if by[k].get("fit"):
                out["fit"] = str(by[k]["fit"])
            if isinstance(by[k].get("scale_range"), list):
                out["scale_range"] = [float(x) for x in by[k]["scale_range"][:2]]
    return out


def scale_within(fp: float, hr: float, lim: dict):
    """fit = "scale_within" (decor whose size the SKU fixes, e.g. pendant lamps): the largest uniform scale that keeps the
    footprint ≤ 1.0 x the design and the height ≤ max_height_ratio; None when it falls outside scale_range."""
    s = min(1.0 / fp if fp > 0 else 1.0, (lim.get("max_height_ratio", 99) / hr) if hr > 0 else 99.0)
    lo, hi = (lim.get("scale_range") or [0.4, 1.6])[:2]
    return round(s, 4) if lo <= s <= hi else None


def size_fit(dims_mm, target_mm, rules: dict = None, category: str = "") -> dict | None:
    """How a real-size model compares with the design's element (catalog bbox): same limits the render uses
    (asset_search.fixture_choice, capped by gate G13). None when either size is unknown."""
    if not (isinstance(dims_mm, (list, tuple)) and len(dims_mm) == 3 and isinstance(target_mm, (list, tuple)) and len(target_mm) == 3):
        return None
    lim = fixture_limits(category, rules)
    try:
        dw, dd, dh = [float(v) for v in dims_mm]
        tw, td, th = [float(v) for v in target_mm]
    except (TypeError, ValueError):
        return None
    if min(tw, td, th) <= 0:
        return None
    fp = max(dw, dd) / max(tw, td)
    hr = dh / th
    sc = 1.0
    if lim.get("fit") == "scale_within":
        sc = scale_within(fp, hr, lim)
        if sc is None:
            return {"footprint_ratio": round(fp, 2), "height_ratio": round(hr, 2), "fits": False, "scale": None}
        fp, hr = fp * sc, hr * sc
    ok = (lim.get("min_footprint_ratio", 0) <= fp + 1e-9 and fp <= lim.get("max_footprint_ratio", 9) + 1e-9
          and lim.get("min_height_ratio", 0) <= hr + 1e-9 and hr <= lim.get("max_height_ratio", 99) + 1e-9)
    return {"footprint_ratio": round(fp, 2), "height_ratio": round(hr, 2), "fits": bool(ok), "scale": round(sc, 4)}


def search(query: str = "", kind: str = "model_3d", category: str = "", limit: int = 40, online: bool = True, cfg: dict = None,
           target_mm: list = None) -> dict:
    """Local approved assets first, then online catalogs. Results already in the registry are marked `in_registry`.
    `target_mm` (the design element's size): each model gets `fit`; models that fit are listed first within a source."""
    rules = load_rules()
    terms = expand_query(query, category, rules)
    prov = rules.get("providers") or {}
    out, errors = [], []
    local = _search_local(terms, kind, category, cfg, limit)
    have = {(r.get("provider"), r.get("provider_id")): r.get("asset_id") for r in local}
    reg_all = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    have.update({(r.get("provider"), r.get("provider_id")): a for a, r in reg_all.items()})
    for src in prov.get("order") or ["local"]:
        if src == "local":
            out += local
            continue
        if not online or not (prov.get(src) or {}).get("enabled", True):
            continue
        fn = {"polyhaven": _search_polyhaven, "ambientcg": _search_ambientcg, "blenderkit": _search_blenderkit}.get(src)
        if not fn:
            continue
        try:
            rows = fn(terms, kind, category, rules, cfg, False, limit)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{src}: {str(e)[:160]}")
            continue
        for r in rows:
            r["in_registry"] = have.get((r["provider"], r["provider_id"])) or ""
        out += [r for r in rows if not r["in_registry"]]
    out = [r for r in out if r["source"] == "local" or not excluded_by_name(r.get("name") or "", category, rules)]
    if target_mm:
        for r in out:
            r["fit"] = size_fit(r.get("dimensions_mm"), target_mm, rules, category)
        order = {s: i for i, s in enumerate(prov.get("order") or ["local"])}
        out.sort(key=lambda r: (order.get(r["source"], 9), -(r.get("score", 0) + (4 if (r.get("fit") or {}).get("fits") else 0))))
    lic = registry.load_asset_catalog_doc().get("license_by_provider") or {}
    for r in out:
        if r["source"] != "local":
            L = lic.get(r["provider"]) or {}
            r["license_id"] = L.get("id")
            r["importable"] = bool(L.get("id")) and L.get("commercial_render") is not None
    return {"query": query, "terms": terms, "kind": kind, "category": category, "target_mm": target_mm, "results": out, "errors": errors,
            "suggestion": suggestion(out, rules) if target_mm else None}


def excluded_by_name(name: str, category: str = "", rules: dict = None) -> str:
    """The exclusion word found in an online model's name ('' = fine): fixture_choice.exclude_name_terms for every
    category plus category_terms[category].exclude_terms (data)."""
    rules = rules or load_rules()
    words = list((rules.get("fixture_choice") or {}).get("exclude_name_terms") or [])
    words += list(((rules.get("category_terms") or {}).get(category) or {}).get("exclude_terms") or [])
    hay = _strip_accents(_fold(name))
    for w in words:
        if re.search(r"(?<!\w)" + re.escape(_strip_accents(_fold(w))) + r"s?(?!\w)", hay):
            return w
    return ""


def suggestion(results: list, rules: dict = None) -> dict:
    """The one asset the dashboard proposes without being asked: it must fit the design size AND be about the
    same thing (a search-term hit in its name/tags, `suggest_min_match`), never just a same-size object from a
    broad provider category (2026-12-09: an outdoor aircon unit was proposed for a steamer counter)."""
    ok = suggestions(results, rules)
    return ok[0] if ok else None


def suggestions(results: list, rules: dict = None) -> list:
    """Every result that `suggestion` would accept, in order (auto_choose falls back to the next one when a download fails)."""
    fc = (rules or load_rules()).get("fixture_choice") or {}
    need, head = float(fc.get("suggest_min_match", 2.5)), bool(fc.get("suggest_needs_head_term", True))
    return [r for r in results if (r.get("fit") or {}).get("fits") and float(r.get("match") or 0) >= need and (r.get("head") or not head)
            and (r["source"] == "local" or r.get("importable"))]


# ---------------------------------------------------------------- import one online result
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", _strip_accents(str(s or "")).lower()).strip("_")[:60]


def import_online(provider: str, provider_id: str, kind: str, category: str, approved_by: str, tags: list = None,
                  asset_id: str = None, cfg: dict = None, res_tier: str = "1k") -> dict:
    """Download one asset from a licensed provider into the registry (same downloader, size cap and hash checks as the
    curated sync). The person who chose it is recorded; real dimensions come from the provider's own record."""
    if not str(approved_by or "").strip():
        raise ValueError("cần tên người chọn mẫu (approved_by)")
    if not re.match(r"^[a-z]+(\.[a-z0-9_]+)?\.?$", str(category or "")):
        raise ValueError("nhóm mẫu không hợp lệ (vd furniture.dining_table)")
    if not re.match(r"^[A-Za-z0-9_\-.]{1,80}$", str(provider_id or "")):
        raise ValueError("mã mẫu không hợp lệ")
    syncer = registry.PROVIDER_SYNCERS.get(provider)
    if not syncer:
        raise ValueError(f"không có bộ tải cho nguồn {provider!r}")
    lic = (registry.load_asset_catalog_doc().get("license_by_provider") or {}).get(provider)
    if not lic:
        raise ValueError(f"nguồn {provider} chưa có bản ghi giấy phép đã duyệt")
    info = {}
    if provider == "polyhaven":
        info = _http_json(f"https://api.polyhaven.com/info/{urllib.parse.quote(provider_id)}")
        if not isinstance(info, dict) or not info.get("name"):
            raise ValueError(f"Poly Haven không có mẫu {provider_id}")
    if provider == "blenderkit":
        a = _bk_record(provider_id, cfg)
        gl = next(f for f in a.get("files") or [] if f.get("fileType") == "gltf" and f.get("downloadUrl"))
        info = {"name": a.get("name"), "tags": list(a.get("tags") or []), "thumbnail_url": a.get("thumbnailMiddleUrl") or "",
                "bk": {"bk_gltf_download": gl["downloadUrl"], "source_license": a.get("license"), "bk_asset_id": a.get("id"),
                       "author": " ".join(x for x in [(a.get("author") or {}).get("firstName"), (a.get("author") or {}).get("lastName")] if x)}}
        dmm = _bk_dims_mm(a)
        info["dimensions"] = dmm
        if not asset_id:
            asset_id = "mod_bk_" + _slug(a.get("name") or "")[:40] + "_" + provider_id.replace("-", "")[:8]
    aid = asset_id or ("%s_%s" % ({"model_3d": "mod", "pbr_texture": "pbr", "hdri_sky": "hdri"}.get(kind, "ast"), _slug(provider_id)))
    if not re.match(r"^[a-z0-9_]{3,80}$", aid):
        raise ValueError("asset_id không hợp lệ")
    dims = info.get("dimensions")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    item = {"asset_id": aid, "provider": provider, "provider_id": provider_id, "kind": kind, "category": category,
            "tags": list(dict.fromkeys((tags or []) + list(info.get("tags") or []))),
            "imported_by": approved_by.strip(), "imported_at": now, "verified_via": f"{provider} API {now[:10]}",
            "thumbnail_url": info.get("thumbnail_url") or "", "source_name": info.get("name") or provider_id, **(info.get("bk") or {})}
    if kind == "model_3d":
        if not (isinstance(dims, list) and len(dims) == 3):
            raise ValueError("nguồn không cho kích thước thật của mẫu: không nhập (mẫu cần kích thước thật để không scale méo)")
        item["dimensions_mm"] = [round(float(v)) for v in dims]
    cdir = registry.archviz_cache_dir(cfg)
    rec = syncer(item, cdir, res_tier=res_tier)
    conn = registry.init_registry_db(cdir)
    try:
        registry.upsert_record(conn, rec)
    finally:
        conn.close()
    _log_event(cfg, {"ts": now, "event": "import", "asset_id": aid, "provider": provider, "provider_id": provider_id,
                     "category": category, "by": approved_by.strip(), "license": rec["license"]["id"]})
    return {"asset_id": aid, "category": category, "license_id": rec["license"]["id"], "review_status": rec["license"]["review_status"],
            "dimensions_mm": item.get("dimensions_mm"), "entry_file": rec["entry_file"]}


def _log_event(cfg, ev: dict):
    try:
        with open(os.path.join(registry.archviz_cache_dir(cfg), "asset_events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- thumbnails (served by the local app: the page's CSP allows only 'self')
def thumbnail(url: str, cfg: dict = None) -> tuple:
    """-> (bytes, content_type) of a provider thumbnail, cached on disk. Only hosts listed in providers.thumbnail_hosts;
    a local thumbnail ('file:<path>') must sit inside the asset cache or the studio vault."""
    import hashlib
    import urllib.request
    rules = load_rules()
    prov = rules.get("providers") or {}
    if str(url).startswith("file:"):
        p = os.path.realpath(url[5:])
        roots = [os.path.realpath(registry.archviz_cache_dir(cfg))]
        try:
            from . import vault
            roots.append(os.path.realpath(vault.vault_dir(cfg)))
        except Exception:  # noqa: BLE001
            pass
        if not any(p.startswith(r + os.sep) for r in roots) or not os.path.isfile(p):
            raise ValueError("ảnh không nằm trong kho mẫu")
        with open(p, "rb") as f:
            return f.read(), "image/png" if p.lower().endswith(".png") else "image/jpeg"
    u = urllib.parse.urlparse(str(url or ""))
    if u.scheme != "https" or u.hostname not in set(prov.get("thumbnail_hosts") or []):
        raise ValueError("nguồn ảnh không được phép")
    d = os.path.join(registry.archviz_cache_dir(cfg), "thumbs")
    os.makedirs(d, exist_ok=True)
    fp = os.path.join(d, hashlib.sha256(url.encode()).hexdigest()[:32])
    if not os.path.isfile(fp):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        cap = int(prov.get("thumbnail_max_kb") or 600) * 1024
        with urllib.request.urlopen(req, timeout=_tn.get("arch.archviz.asset_search.thumbnail.timeout_s")) as r:
            data = r.read(cap + 1)
        if len(data) > cap:
            raise ValueError("ảnh quá lớn")
        if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or data[:4] == b"RIFF"):
            raise ValueError("không phải ảnh")
        with open(fp + ".tmp", "wb") as f:
            f.write(data)
        os.replace(fp + ".tmp", fp)
    with open(fp, "rb") as f:
        data = f.read()
    ct = "image/png" if data[:4] == b"\x89PNG" else ("image/webp" if data[:4] == b"RIFF" else "image/jpeg")
    return data, ct


# ---------------------------------------------------------------- per-project choices
CHOICES_REL = os.path.join("inputs", "asset_choices.json")
_KEY = re.compile(r"^(el|sku|obj):[A-Za-z0-9_.\-]{1,120}$")


def load_choices(project_dir: str) -> dict:
    p = os.path.join(project_dir or "", CHOICES_REL)
    if project_dir and os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}
    return {}


def set_choice(project_dir: str, key: str, by: str, asset_id: str = None, yaw_deg: float = None,
               keep_procedural: bool = False, remove: bool = False, clear: bool = False, note: str = "", cfg: dict = None) -> dict:
    """Record what stands for one planned element (`el:<id>`), all elements of a SKU (`sku:<SKU>`) or one dressing object
    (`obj:<object_id>`). clear=True removes the choice (the pipeline's own rules apply again)."""
    if not _KEY.match(str(key or "")):
        raise ValueError("khoá không hợp lệ (el:<id> | sku:<SKU> | obj:<object_id>)")
    if not str(by or "").strip():
        raise ValueError("cần tên người chọn")
    doc = load_choices(project_dir)
    ch = doc.setdefault("choices", {})
    hist = doc.setdefault("history", [])
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if clear:
        old = ch.pop(key, None)
        hist.append({"ts": now, "key": key, "by": by.strip(), "action": "clear", "old": old})
    else:
        entry = {"by": by.strip(), "ts": now}
        if asset_id:
            reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
            if asset_id not in reg:
                raise ValueError(f"mẫu {asset_id} chưa có trong kho đã duyệt")
            entry["asset_id"] = asset_id
        if yaw_deg is not None:
            entry["yaw_deg"] = float(yaw_deg) % 360.0
        if keep_procedural:
            entry["keep_procedural"] = True
        if remove:
            if not key.startswith("obj:"):
                raise ValueError("chỉ gỡ được đồ trang trí (obj:)")
            entry["remove"] = True
        if note:
            entry["note"] = str(note)[:300]
        if not (asset_id or keep_procedural or remove or yaw_deg is not None):
            raise ValueError("chưa chọn gì (asset_id / keep_procedural / remove / yaw_deg)")
        ch[key] = entry
        hist.append({"ts": now, "key": key, "action": "set", **entry})
    doc["history"] = hist[-500:]
    p = os.path.join(project_dir, CHOICES_REL)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return ch.get(key) or {"cleared": key}


def choice_for(choices: dict, element_id: str = "", sku: str = "", object_id: str = "") -> tuple:
    """-> (key, entry) of the most specific choice: element > SKU (> none). object_id only matches obj: keys."""
    ch = (choices or {}).get("choices") or {}
    if object_id and f"obj:{object_id}" in ch:
        return f"obj:{object_id}", ch[f"obj:{object_id}"]
    if element_id and f"el:{element_id}" in ch:
        return f"el:{element_id}", ch[f"el:{element_id}"]
    if sku and f"sku:{sku}" in ch:
        return f"sku:{sku}", ch[f"sku:{sku}"]
    return "", None


# ---------------------------------------------------------------- download before drawing
AUTO_BY = "máy tự chọn"


def measured_slots(project_dir: str, rev: str) -> dict:
    """What the last render of this revision measured for each SKU's drawn block (the size Blender checks a model
    against) and whether the stand-in was refused: {sku: {"slot_mm": [w, d, h], "refused": "<reason>" | ""}}.
    2026-12-10: the catalog said 390x700 for a toilet, the drawn block was 380x600, so a 727 mm deep model passed the
    choice and was refused at render time."""
    p = os.path.join(project_dir, "revisions", rev, "archviz", "reports", "qa_report.json")
    try:
        with open(p, encoding="utf-8") as f:
            reps = ((json.load(f).get("instancing_stats") or {}).get("group_replacements") or [])
    except (OSError, ValueError):
        return {}
    out = {}
    for r in reps:
        sku = r.get("stands_in_for_sku")
        if sku and isinstance(r.get("slot_m"), list) and len(r["slot_m"]) == 3 and sku not in out:
            out[sku] = {"slot_mm": [round(float(v) * 1000) for v in r["slot_m"]],
                        "refused": r.get("reason") or "" if r.get("status") != "REPLACED" else ""}
    return out


def auto_choose(project_dir: str, rev: str, cfg: dict = None, online: bool = True, log=None) -> dict:
    """Prefer a real model over the drawn block: for every furniture/plant/lamp SKU that nobody has chosen for yet,
    take the same suggestion the dashboard offers (fits the design size AND matches the category's head term),
    download it if needed and record it as this SKU's choice, by AUTO_BY. A person's choice (asset, keep the drawn
    block, element-level pick) is never touched; an earlier automatic pick is kept so renders stay stable.
    No suggestion = the drawn block stays and the reason is listed. Turned off by fixture_choice.auto_choose=false."""
    log = log or (lambda *_a: None)
    rules = load_rules()
    fc = rules.get("fixture_choice") or {}
    out = {"enabled": bool(fc.get("auto_choose", True)), "chosen": [], "kept": [], "none": [], "errors": []}
    if not out["enabled"]:
        return out
    from .. import dashboard as D
    slots = D.asset_slots(project_dir, rev, cfg)
    ch = (load_choices(project_dir).get("choices") or {})
    by_sku = {}
    for f in slots.get("fixtures") or []:
        if f.get("sku") and f.get("search_category") and len(f.get("bbox_mm") or []) == 3:
            by_sku.setdefault(f["sku"], []).append(f)
    measured = measured_slots(project_dir, rev)
    for sku, fs in sorted(by_sku.items()):
        f = fs[0]
        m = measured.get(sku) or {}
        mine = ch.get(f"sku:{sku}") or {}
        if mine.get("by") == AUTO_BY and m.get("refused"):   # the render refused the machine's own pick: choose again
            set_choice(project_dir, f"sku:{sku}", AUTO_BY, clear=True, cfg=cfg)
            out.setdefault("redone", []).append({"sku": sku, "old": mine.get("asset_id"), "why": m["refused"][:160]})
            ch.pop(f"sku:{sku}", None)
        if f"sku:{sku}" in ch or any(f"el:{x.get('id')}" in ch for x in fs):
            out["kept"].append({"sku": sku, "by": (ch.get(f"sku:{sku}") or {}).get("by", "người chọn theo phần tử")})
            continue
        try:
            target = m.get("slot_mm") or [float(v) for v in f["bbox_mm"]]   # what the render will check, when known
            res = search("", kind="model_3d", category=f["search_category"], online=online, cfg=cfg, target_mm=[float(v) for v in target])
            cands = suggestions(res.get("results") or [], rules) or ([res["suggestion"]] if res.get("suggestion") else [])
            cands = cands[:max(1, int(fc.get("auto_try_max", 3)))]
            if not cands:
                out["none"].append({"sku": sku, "category": f["search_category"], "name": f.get("name", "")[:80]})
                continue
            best, aid, tried = None, "", []
            for c in cands:
                try:
                    aid = c.get("asset_id") or c.get("in_registry") or \
                        import_online(c["provider"], c["provider_id"], "model_3d", f["search_category"], AUTO_BY, cfg=cfg)["asset_id"]
                    best = c
                    break
                except Exception as e:  # noqa: BLE001 - try the next fitting model
                    tried.append(f"{c.get('name', c.get('provider_id'))}: {str(e)[:120]}")
            if not best:
                out["errors"].append({"sku": sku, "error": " | ".join(tried)[:400]})
                continue
            set_choice(project_dir, f"sku:{sku}", AUTO_BY, asset_id=aid, cfg=cfg,
                       note="tự chọn: vừa kích thước và khớp từ khóa; đổi hoặc giữ khối vẽ ở bảng điều khiển")
            out["chosen"].append({"sku": sku, "asset_id": aid, "name": best.get("name", ""), "items": len(fs), "source": best.get("source")})
            log(f"🪑 {sku}: dùng mẫu {best.get('name', aid)} ({len(fs)} món)")
        except Exception as e:  # noqa: BLE001 - one bad download never stops the render
            out["errors"].append({"sku": sku, "error": str(e)[:200]})
    return out


# ---------------------------------------------------------------- fill categories the rules ask for
def wanted_categories(av_rules: dict, typology_id: str = "") -> list:
    """(category, source, exclude_tags, dim, dims_m) for every item the data rules place in the scene
    (archviz_rules.street_dressing / street_life) - what auto_fill_categories has to find a model for."""
    out = []
    for key in ("street_dressing", "street_life"):
        blk = av_rules.get(key) or {}
        if not blk.get("enabled") or typology_id in (blk.get("typology_not_in") or []):
            continue
        for it in blk.get("items") or []:
            if it.get("category"):
                out.append({"category": it["category"], "source": key, "dim": it.get("dim"), "dims_m": it.get("dims_m"),
                            "n": max(1, min(int(it.get("max_models", 3)), len(it.get("slots") or [1]))),
                            "exclude_tags": {str(t).lower() for t in (list(blk.get("exclude_tags") or []) + list(it.get("exclude_tags") or []))}})
    return out


def _fits_dims(rec: dict, want: dict) -> bool:
    lo_hi, dim = want.get("dims_m"), want.get("dim") or "height"
    if not lo_hi:
        return True
    d = rec.get("dimensions_mm")
    if not (isinstance(d, (list, tuple)) and len(d) == 3):
        return False
    v = float(d[2]) / 1000.0 if dim == "height" else max(float(d[0]), float(d[1])) / 1000.0
    return float(lo_hi[0]) <= v <= float(lo_hi[1])


def auto_fill_categories(av_rules: dict, typology_id: str = "", cfg: dict = None, online: bool = True, log=None) -> dict:
    """Download a model for every category the rules place (street trees / lamps, people, motorbikes) that has no
    approved model yet. Candidates are filtered by name terms (category_terms.exclude_terms, fixture_choice.exclude_name_terms),
    tags (exclude_tags) and REAL size (dims_m), so animated characters and scooter accessories never come in. The first
    candidate that downloads wins; none = the category stays in the gap register (never faked)."""
    log = log or (lambda *_: None)
    rules = load_rules()
    cf = rules.get("category_fill") or {}
    out = {"enabled": bool(cf.get("enabled", True)), "filled": [], "have": [], "none": [], "errors": []}
    if not out["enabled"] or not online:
        out["skipped"] = "tắt" if not out["enabled"] else "offline"
        return out
    reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    done = set()
    for w in wanted_categories(av_rules, typology_id):
        cat = w["category"]
        if cat in done:
            continue
        done.add(cat)
        have_n = sum(1 for r in reg.values() if r.get("kind") == "model_3d" and str(r.get("category") or "").startswith(cat)
                     and not w["exclude_tags"] & {str(t).lower() for t in (r.get("tags") or [])}
                     and not excluded_by_name((r.get("meta") or {}).get("source_name") or "", cat, rules)
                     and _fits_dims({"dimensions_mm": (r.get("meta") or {}).get("dimensions_mm")}, w))
        if have_n >= w["n"]:
            out["have"].append(cat)
            continue
        try:
            pc = (cf.get("per_category") or {}).get(cat) or {}
            queries = pc.get("queries") or [""]
            seen, cands = set(), []
            for q in queries:
                res = search(q, kind="model_3d", category=cat, online=online, cfg=cfg)
                for r in res.get("results") or []:
                    key = (r.get("provider"), r.get("provider_id"))
                    if key in seen or r.get("source") == "local" or not r.get("importable") or r.get("in_registry"):
                        continue
                    seen.add(key)
                    tags = {str(t).lower() for t in (r.get("tags") or [])}
                    if w["exclude_tags"] & tags or not _fits_dims(r, w):
                        continue
                    need = {str(t).lower() for t in (pc.get("require_tags_any") or [])}
                    if need and not need & tags:
                        continue
                    if not r.get("head") and float(r.get("match") or 0) < float(((rules.get("fixture_choice") or {}).get("suggest_min_match", 2.5))):
                        continue
                    cands.append(r)
            cands.sort(key=lambda r: -float(r.get("score") or 0))
            tried = []
            got, need_n = 0, w["n"] - have_n
            for c in cands[:max(1, int(cf.get("try_max", 4)))]:
                if got >= need_n:
                    break
                try:
                    imp = import_online(c["provider"], c["provider_id"], "model_3d", cat, cf.get("by") or AUTO_BY, tags=list(c.get("tags") or []), cfg=cfg)
                    out["filled"].append({"category": cat, "asset_id": imp["asset_id"], "name": c.get("name", ""), "source": c.get("source"),
                                          "dimensions_mm": imp.get("dimensions_mm")})
                    log(f"🧩 {cat}: nhập mẫu {c.get('name', imp['asset_id'])}")
                    got += 1
                except Exception as e:  # noqa: BLE001 - try the next candidate
                    tried.append(f"{c.get('name', c.get('provider_id'))}: {str(e)[:100]}")
            if got == 0:
                (out["errors"] if tried else out["none"]).append({"category": cat, "error": " | ".join(tried)[:400]} if tried else {"category": cat})
        except Exception as e:  # noqa: BLE001 - one bad category never stops the render
            out["errors"].append({"category": cat, "error": str(e)[:200]})
    return out
