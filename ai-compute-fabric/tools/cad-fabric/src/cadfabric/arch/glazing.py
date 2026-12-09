"""Glazing divisions: ONE answer to "how many panes does this opening have", used by the planner, the 3D model,
the 2D elevations and the gates (before: three different hard-coded fallbacks, 4/3/2 by width, in three files).

Order of authority:
  1. the catalog SKU's `panels` (the product the office buys decides its leaves),
  2. the opening's own `bays` (a designer override, e.g. a SpecPatch),
  3. width / `glazing_max_pane_width_mm` rounded up (data rule, design_rules_vn.json).
If an opening states `bays` that disagrees with its SKU's `panels`, `glazing_bay_issues` reports it (gate X4) —
the deliverables would otherwise show a product the BOQ does not price.

Pure module (json only): safe inside Blender and on the host."""
import math

_CACHE = {}


def _rules():
    if "R" not in _CACHE:
        try:
            from .design_rules import load_design_rules
            _CACHE["R"] = load_design_rules()
        except Exception:  # Blender without the rules file on path: fall back to the shipped default below
            _CACHE["R"] = {}
    return _CACHE["R"]


def _catalog_items():
    if "C" not in _CACHE:
        try:
            from .lib_store import load_catalog
            _CACHE["C"] = load_catalog().get("items") or {}
        except Exception:
            _CACHE["C"] = {}
    return _CACHE["C"]


def bays_from_width(width_mm: float, R: dict = None) -> int:
    R = R if R is not None else _rules()
    max_pane = float(R.get("glazing_max_pane_width_mm") or 1500)
    return max(1, int(math.ceil(float(width_mm) / max_pane - 1e-6)))


def product_bays(item: dict, width_mm: float):
    """Panes of a catalog product at an opening width: its `panels` at its catalog width; a size-priced product
    stretched to another width keeps its pane MODULE (catalog width / panels). None if the item states no panels."""
    if not item.get("panels"):
        return None
    n, iw = int(item["panels"]), float(item.get("width_mm") or 0)
    if iw <= 0 or not width_mm or abs(float(width_mm) - iw) <= 50:
        return n
    return max(1, int(round(float(width_mm) / (iw / n))))


def opening_bays(op: dict, R: dict = None, cat_items: dict = None) -> int:
    items = cat_items if cat_items is not None else _catalog_items()
    item = items.get(op.get("sku") or "") or {}
    pb = product_bays(item, op.get("width_mm"))
    if pb:
        return pb
    if op.get("bays"):
        return max(1, int(op["bays"]))
    return bays_from_width(op.get("width_mm") or 0, R)


def pick_sku(sku: str, bays: int, cat_items: dict = None, width_mm: float = None) -> tuple:
    """(sku, bays_or_None) for a wanted pane count: a product of the same `family` with that many `panels` if the
    catalog has one; otherwise the given product and NO bays override (its own panels then decide, so the
    deliverables never show a division the product does not have)."""
    items = cat_items if cat_items is not None else _catalog_items()
    base = items.get(sku) or {}
    if not base.get("panels"):
        return sku, bays
    w = width_mm if width_mm is not None else base.get("width_mm")
    if product_bays(base, w) == int(bays):
        return sku, None
    fam = base.get("family")
    if fam:
        for k, v in items.items():
            if isinstance(v, dict) and v.get("family") == fam and product_bays(v, w) == int(bays):
                return k, None
    return sku, None


def glazing_bay_issues(spec: dict, R: dict, cat_items: dict) -> list:
    """Hard issues (gate X4 fails): an opening states a pane count its catalog product does not have."""
    out = []
    for op in spec.get("openings") or []:
        item = cat_items.get(op.get("sku") or "") or {}
        pb = product_bays(item, op.get("width_mm"))
        if pb and op.get("bays") and int(op["bays"]) != pb:
            out.append(f"{op['id']}: thiết kế ghi {op['bays']} ô kính nhưng sản phẩm {op['sku']} ở bề rộng "
                       f"{float(op.get('width_mm') or 0):.0f} mm có {pb} ô (đổi mã sản phẩm hoặc bỏ 'bays')")
    return out


def glazing_pane_warnings(spec: dict, R: dict, cat_items: dict) -> list:
    """Warnings only (glazing_max_pane_width_mm is ASSUMED until the office confirms it): panes wider than the rule."""
    out = []
    max_pane = float(R.get("glazing_max_pane_width_mm") or 1500)
    for op in spec.get("openings") or []:
        item = cat_items.get(op.get("sku") or "") or {}
        if item.get("category") not in ("door", "window"):
            continue
        n = opening_bays(op, R, cat_items)
        pane = float(op.get("width_mm") or 0) / max(1, n)
        if pane > max_pane + 1:
            out.append(f"{op['id']}: ô kính rộng {pane:.0f} mm > {max_pane:.0f} mm (glazing_max_pane_width_mm)")
    return out
