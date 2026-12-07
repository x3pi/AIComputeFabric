"""Structured access to the 4 Architectural Libraries (`AL1..AL4`) with `base/` + `company/` override support."""
import json
import os


def _base_dir():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries")


def load_catalog(company_dir=None):
    path = os.path.join(_base_dir(), "catalog", "base_catalog.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = dict(data.get("items") or {})
    if company_dir:
        cpath = os.path.join(company_dir, "catalog.json")
        if os.path.isfile(cpath):
            with open(cpath, encoding="utf-8") as f:
                cdata = json.load(f)
            items.update(cdata.get("items") or {})
    return {"source_id": data.get("source_id", "AL1"), "items": items}


def load_templates():
    tdir = os.path.join(_base_dir(), "templates")
    with open(os.path.join(tdir, "dxf_layers.json"), encoding="utf-8") as f:
        layers = json.load(f)
    with open(os.path.join(tdir, "themes.json"), encoding="utf-8") as f:
        themes = json.load(f)
    ids_path = os.path.join(tdir, "arch_baseline.ids")
    return {"layers": layers["layers"], "themes": themes, "ids_path": ids_path}


def load_archetypes():
    path = os.path.join(_base_dir(), "archetypes", "base_archetypes.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_norms_and_prices(pricebook_path=None):
    path = os.path.join(_base_dir(), "norms_materials", "base_norms_vn.json")
    with open(path, encoding="utf-8") as f:
        base = json.load(f)
    if pricebook_path and os.path.isfile(pricebook_path):
        with open(pricebook_path, encoding="utf-8") as f:
            override = json.load(f)
        for k in ("area_contract_factors", "wall_assemblies", "work_rates_vnd"):
            if isinstance(override.get(k), dict):
                base.setdefault(k, {}).update(override[k])
        for meta_k in ("source_id", "status", "effective_from", "effective_to", "vat_included"):
            if meta_k in override:
                base[meta_k] = override[meta_k]
    return base


def load_sources_lock():
    path = os.path.join(_base_dir(), "norms_materials", "SOURCES.lock.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def search_catalog(query="", category=None, company_dir=None):
    cat = load_catalog(company_dir)["items"]
    q = str(query or "").strip().lower()
    out = []
    for sku, item in cat.items():
        if category and item.get("category") != category:
            continue
        hay = f"{sku} {item.get('name', '')} {item.get('category', '')}".lower()
        if not q or q in hay:
            out.append(item)
    return out

