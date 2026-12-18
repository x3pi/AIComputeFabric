"""Structured access to the 4 Architectural Libraries (`AL1..AL4`) with `base/` + `company/` override support."""
import json
import os


def office_dir(company_dir=None, create=False):
    """Office (company) standards folder: explicit `company_dir`, else `$CADFABRIC_OFFICE_DIR`, else
    `<cadfabric data dir>/office_standards`. Returns None when it does not exist (and create is False),
    so a machine without office standards runs on the base library only."""
    if company_dir:
        return company_dir
    d = os.environ.get("CADFABRIC_OFFICE_DIR")
    if not d:
        try:
            from .. import config
            d = os.path.join(config.data_dir(config.load()), "office_standards")
        except Exception:  # noqa: BLE001 - sandbox without config
            return None
    if create:
        os.makedirs(d, exist_ok=True)
    return d if os.path.isdir(d) else None


def _base_dir():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries")


def load_catalog(company_dir=None):
    company_dir = office_dir(company_dir)
    path = os.path.join(_base_dir(), "catalog", "base_catalog.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = dict(data.get("items") or {})
    opt = os.path.join(_base_dir(), "catalog", "interior_options.json")      # customer-choosable variants (beds, TVs, fridges, AC, kitchens, bathroom)
    if os.path.isfile(opt):
        with open(opt, encoding="utf-8") as f:
            for k, v in (json.load(f).get("items") or {}).items():
                items.setdefault(k, v)
    if company_dir:
        cpath = os.path.join(company_dir, "catalog.json")
        if os.path.isfile(cpath):
            with open(cpath, encoding="utf-8") as f:
                cdata = json.load(f)
            items.update(cdata.get("items") or {})
    return {"source_id": data.get("source_id", "AL1"), "items": items}


def render_spec_extras(spec: dict) -> dict:
    """Data a Blender scene build needs beside the spec (one place, used by the studio render AND ArchViz):
    scene rules (base -> office -> spec overrides) and catalog `render_profile`s (+ bbox) by SKU."""
    items = load_catalog().get("items") or {}
    from .seating import seating_extras
    from .glazing import opening_bays
    from .design_rules import load_design_rules
    stair_rules = {k: v for k, v in load_design_rules().items() if k.startswith("stair_")}
    return {"_scene_rules": load_scene_build_rules(spec=spec), "_seating": seating_extras(items), "_stair_rules": stair_rules,
            "_glazing_bays": {op["id"]: opening_bays(op, cat_items=items) for op in spec.get("openings") or [] if op.get("id")},
            "_render_profiles": {k: dict(v["render_profile"], bbox_mm=v.get("bbox_mm")) for k, v in items.items()
                                 if isinstance(v, dict) and isinstance(v.get("render_profile"), dict)}}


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
        rates = override.get("work_rates_vnd") or {}
        if any(isinstance(v, dict) and v.get("price_vnd") is not None for v in rates.values()):
            # company prices must be traceable: no source / date -> refused (prices are never guessed)
            miss = [k_ for k_ in ("source_id", "effective_from") if not override.get(k_)]
            if miss:
                raise ValueError(f"Bảng giá {pricebook_path} thiếu {', '.join(miss)}: giá phải có nguồn & ngày hiệu lực")
        keys = set()
        for k in ("wall_assemblies", "work_rates_vnd"):          # rows whose price came from the user's sourced pricebook
            for k_, v in (override.get(k) or {}).items():
                if not k_.startswith("_") and isinstance(v, dict) and (v.get("price_vnd") is not None or v.get("work_unit_price_vnd_m2") is not None):
                    keys.add(k_)
        base["_user_priced_keys"] = sorted(keys)
        for k in ("area_contract_factors", "wall_assemblies", "work_rates_vnd"):
            if isinstance(override.get(k), dict):
                # a template row left blank (price_vnd null) stays Null: it never erases a base price
                vals = {k_: v for k_, v in override[k].items() if not k_.startswith("_")
                        and not (isinstance(v, dict) and "price_vnd" in v and v["price_vnd"] is None)}
                base.setdefault(k, {}).update(vals)
        if isinstance(override.get("opening_size_pricing"), dict):
            base["opening_size_pricing"] = dict(base.get("opening_size_pricing") or {}, **override["opening_size_pricing"])
        for meta_k in ("source_id", "status", "effective_from", "effective_to", "vat_included"):
            if meta_k in override:
                base[meta_k] = override[meta_k]
    return base


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_scene_recipe(spec=None, company_dir=None) -> dict:
    """Scene recipe for the spec's typology: base `scene_recipes.json` <- `<office>/scene_recipes.json` (by_typology).
    Returns {"archviz_rules": {...}, "scene_build_rules": {...}} fragments ({} when none)."""
    typ = (spec or {}).get("typology_id")
    with open(os.path.join(_base_dir(), "norms_materials", "scene_recipes.json"), encoding="utf-8") as f:
        doc = json.load(f)
    company_dir = office_dir(company_dir)
    if company_dir and os.path.isfile(os.path.join(company_dir, "scene_recipes.json")):
        with open(os.path.join(company_dir, "scene_recipes.json"), encoding="utf-8") as f:
            doc = _deep_merge(doc, json.load(f))
    rec = ((doc.get("by_typology") or {}).get(typ) or {}) if typ else {}
    return {k: v for k, v in rec.items() if isinstance(v, dict)}


def load_scene_build_rules(company_dir=None, spec=None):
    """3D scene-build rules (context, glass per storey, pendants, placeholders): data, not code.
    Layers: base `scene_build_rules.json` <- `<company_dir>/scene_build_rules.json` <- spec["scene_overrides"]."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "scene_build_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    rules = _deep_merge(rules, load_scene_recipe(spec, company_dir).get("scene_build_rules") or {})
    if company_dir and os.path.isfile(os.path.join(company_dir, "scene_build_rules.json")):
        with open(os.path.join(company_dir, "scene_build_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("scene_overrides"), dict):
        rules = _deep_merge(rules, spec["scene_overrides"])
    return rules


def load_mep_design_loads(company_dir=None, spec=None):
    """MEP design-load rules (lux, W/m² cooling, luminaires, AC units, use keywords): data, not code.
    Layers: base `mep_design_loads_vn.json` <- `<company_dir>/mep_design_loads.json` <- spec["mep_design_overrides"]."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "mep_design_loads_vn.json"), encoding="utf-8") as f:
        rules = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "mep_design_loads.json")):
        with open(os.path.join(company_dir, "mep_design_loads.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("mep_design_overrides"), dict):
        rules = _deep_merge(rules, spec["mep_design_overrides"])
    return rules


def load_clash_rules(company_dir=None, spec=None):
    """3D clash-detection rules (discipline map, pairs, ignored intended contacts, tolerances): data, not code.
    Layers: base `clash_rules.json` <- `<company_dir>/clash_rules.json` <- spec["clash_overrides"]."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "clash_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "clash_rules.json")):
        with open(os.path.join(company_dir, "clash_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("clash_overrides"), dict):
        rules = _deep_merge(rules, spec["clash_overrides"])
    return rules


def load_sun_rules(company_dir=None, spec=None):
    """Sun-study rules (dates, step, thresholds, city table, shading classes): data. Layers: base <- <company_dir>/sun_rules.json <- spec["sun_overrides"]."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "sun_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "sun_rules.json")):
        with open(os.path.join(company_dir, "sun_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("sun_overrides"), dict):
        rules = _deep_merge(rules, spec["sun_overrides"])
    return rules


def load_permit_requirements(company_dir=None, spec=None):
    """Permit-pack checklist (items, file patterns, owner data needs, sign roles): data. Layers: base <- <company_dir>/permit_requirements.json <- spec["permit_overrides"].
    Lists replace (not merge) so an office can drop or reorder items."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "permit_requirements.json"), encoding="utf-8") as f:
        rules = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "permit_requirements.json")):
        with open(os.path.join(company_dir, "permit_requirements.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("permit_overrides"), dict):
        rules = _deep_merge(rules, spec["permit_overrides"])
    return rules


def load_ifc_import_rules(company_dir=None):
    """IFC-import inference rules (class map, tolerances, roof keywords): data. Layers: base <- <company_dir>/ifc_import_rules.json."""
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "ifc_import_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    if company_dir and os.path.isfile(os.path.join(company_dir, "ifc_import_rules.json")):
        with open(os.path.join(company_dir, "ifc_import_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    return rules


_ENG_BASE = None


def load_engineering_rules(company_dir=None, spec=None):
    """Preliminary engineering rules (structure presize, life safety, coordination): data, not code.
    Layers: base `engineering_presize_vn.json` <- `<company_dir>/engineering_presize.json` <- spec["engineering_overrides"]."""
    global _ENG_BASE
    if _ENG_BASE is None:
        with open(os.path.join(_base_dir(), "norms_materials", "engineering_presize_vn.json"), encoding="utf-8") as f:
            _ENG_BASE = json.load(f)
    rules = _ENG_BASE
    company_dir = office_dir(company_dir)
    if company_dir and os.path.isfile(os.path.join(company_dir, "engineering_presize.json")):
        with open(os.path.join(company_dir, "engineering_presize.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("engineering_overrides"), dict):
        rules = _deep_merge(rules, spec["engineering_overrides"])
    return rules


def load_sources_lock():
    path = os.path.join(_base_dir(), "norms_materials", "SOURCES.lock.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_norm_display_map():
    path = os.path.join(_base_dir(), "norms_materials", "norm_display_map.json")
    if not os.path.isfile(path):
        return {"work_codes": {}, "catalog_categories": {}}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_facade_profiles(company_dir=None, spec=None):
    """Architectural facade & massing profile presets: base `facade_profiles.json` <- `<office_dir>/facade_profiles.json` <- spec["facade_overrides"]."""
    with open(os.path.join(_base_dir(), "norms_materials", "facade_profiles.json"), encoding="utf-8") as f:
        doc = json.load(f)
    company_dir = office_dir(company_dir)
    if company_dir and os.path.isfile(os.path.join(company_dir, "facade_profiles.json")):
        with open(os.path.join(company_dir, "facade_profiles.json"), encoding="utf-8") as f:
            doc = _deep_merge(doc, json.load(f))
    if spec and isinstance(spec.get("facade_overrides"), dict):
        doc = _deep_merge(doc, spec["facade_overrides"])
    return doc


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



def load_option_groups(company_dir=None) -> list:
    """Groups of interchangeable items a customer may pick from: [{id, name_vi, customer, rooms:[space kinds], members:[sku]}]; the office's catalog.json may add/replace groups by id."""
    out = {}
    path = os.path.join(_base_dir(), "catalog", "interior_options.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for g in json.load(f).get("groups") or []:
                out[g["id"]] = g
    cdir = office_dir(company_dir)
    cpath = os.path.join(cdir, "catalog.json") if cdir else ""
    if cpath and os.path.isfile(cpath):
        with open(cpath, encoding="utf-8") as f:
            for g in json.load(f).get("option_groups") or []:
                out[g["id"]] = g
    return list(out.values())
