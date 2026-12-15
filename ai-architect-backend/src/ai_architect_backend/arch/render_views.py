"""Main interior render view, chosen from the building's own programme (no restaurant/townhouse assumption).

The main space is the space of the building's main use (`main_use_by_typology`, else the MEP typology default use,
else the use with the largest area), on the lowest storey that has it, largest first. Use classification is shared with the MEP loads
(`mep_loads.classify_use`). File names and camera numbers live in `render_views.json`.
"""
import glob
import json
import os

from .lib_store import _base_dir, _deep_merge, load_mep_design_loads
from .mep_loads import classify_use


def load_render_rules(spec: dict = None) -> dict:
    with open(os.path.join(_base_dir(), "norms_materials", "render_views.json"), encoding="utf-8") as f:
        rules = json.load(f)
    from .lib_store import office_dir
    od = office_dir()
    if od and os.path.isfile(os.path.join(od, "render_views.json")):
        with open(os.path.join(od, "render_views.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("render_view_overrides"), dict):
        rules = _deep_merge(rules, spec["render_view_overrides"])
    return rules["main_interior"]


def interior_file_name(spec: dict, use: str, rules: dict = None) -> str:
    rules = rules or load_render_rules(spec)
    typ = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
    return rules["file_by_typology"].get(typ) or rules["file_by_use"].get(use) or rules["default_file"]


def main_interior_view(spec: dict) -> dict:
    rr = load_render_rules(spec)
    mep = load_mep_design_loads(None, spec)
    order = {st["id"]: i for i, st in enumerate(spec.get("storeys") or [])}
    cands = []
    for sp in spec.get("spaces") or []:
        use = classify_use(sp, spec, mep)
        if use in set(rr["excluded_uses"]):
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
        cands.append((use, sp, rw * rd / 1e6))
    if not cands:
        return {}
    typ = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
    main_use = rr.get("main_use_by_typology", {}).get(typ) or mep.get("typology_default_use", {}).get(typ)
    if main_use not in {u for u, _s, _a in cands}:
        tot = {}
        for u, _s, a in cands:
            tot[u] = tot.get(u, 0.0) + a
        main_use = max(tot, key=tot.get)
    use, sp, _a = min((c for c in cands if c[0] == main_use), key=lambda c: (order.get(c[1]["storey_id"], 99), -c[2]))
    rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
    z_fl = next((float(st.get("elevation_mm") or 0) for st in spec.get("storeys") or [] if st["id"] == sp["storey_id"]), 0.0)
    x = rx + rw * 0.5
    y0 = ry + float(rr["inset_mm"])
    return {
        "id": interior_file_name(spec, use, rr),
        "use": use,
        "space_id": sp["id"],
        "room_name": sp.get("name", sp["id"]),
        "storey_id": sp["storey_id"],
        "location_mm": [x, y0, z_fl + float(rr["eye_height_mm"])],
        "target_mm": [x, min(ry + rd - 300.0, y0 + float(rr["look_depth_mm"])), z_fl + float(rr["target_height_mm"])],
        "lens_mm": float(rr["lens_mm"]),
    }


def find_main_interior_render(renders_dir: str) -> str:
    """The main interior render of a revision, whatever its use-based name (old projects: restaurant_hall)."""
    hits = sorted(glob.glob(os.path.join(renders_dir, "05_interior_*.png")))
    return hits[0] if hits else os.path.join(renders_dir, "05_interior_main_space.png")
