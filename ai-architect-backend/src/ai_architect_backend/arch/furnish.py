"""Customer-facing furnishing: what can be swapped or added room by room, and a ready-made patch for either.

Reads the catalog's option groups (arch_libraries/catalog/interior_options.json, office catalog.json may replace them). Never writes:
every change goes through chat_edit.preview / commit, so the same gates, locks, who/why log and revision history apply.
"""
from . import chat_edit
from .lib_store import load_catalog, load_option_groups
import json
import os
import urllib.parse

SKIP_KINDS = ("void", "courtyard", "stair_hall")
WALL_GAP_MM = 60          # items are put this far from the wall
STEP_MM = 100             # candidate grid step when searching a free spot
MAX_TRIES = 6             # candidates sent through the full gates for one "add"
MIN_BED_SIDE_MM = 0


def _items():
    return load_catalog()["items"]


def _models_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "models")


def _asset_choices(project_dir: str) -> dict:
    if not project_dir:
        return {}
    p = os.path.join(project_dir, "asset_choices.json")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("choices") or d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def model_glb_path(sku: str, cfg: dict = None, project_dir: str = "", *, allow_convert: bool = True) -> str | None:
    """Resolve a real `.glb` mesh for catalog `sku` (bundled model, registered asset_id, or project sku:<SKU> choice)."""
    if not sku:
        return None
    cat = _items()
    it = cat.get(sku) or {}
    rel = it.get("bundled_glb")
    if rel and "/" not in str(rel) and "\\" not in str(rel) and ".." not in str(rel):
        p = os.path.join(_models_dir(), str(rel))
        if os.path.isfile(p) and p.lower().endswith(".glb"):
            return p
    aid = it.get("asset_id")
    if not aid and project_dir:
        ch = _asset_choices(project_dir).get("sku:" + sku)
        if isinstance(ch, dict):
            aid = ch.get("asset_id")
        elif isinstance(ch, str):
            aid = ch
    if aid:
        from .archviz import viewer_glb
        p = viewer_glb.resolve_asset_glb(str(aid), cfg=cfg or None, allow_convert=allow_convert)
        if p:
            return p
    return None


def _glb_skus_set(cat: dict, cfg: dict = None, project_dir: str = "") -> set:
    out = set()
    for sku, it in (cat or {}).items():
        if isinstance(it, dict) and (it.get("bundled_glb") or it.get("asset_id")):
            if model_glb_path(sku, cfg=cfg, project_dir=project_dir, allow_convert=False):
                out.add(sku)
    if project_dir:
        for k in _asset_choices(project_dir):
            if str(k).startswith("sku:"):
                sku = str(k)[4:]
                if sku in cat and sku not in out and model_glb_path(sku, cfg=cfg, project_dir=project_dir, allow_convert=False):
                    out.add(sku)
    return out


def _card(sku, cat, current=None, qty=1, glb_skus=None):
    it = cat[sku]
    price = it.get("price_vnd_demo")
    cur_price = (cat.get(current) or {}).get("price_vnd_demo") if current else None
    has_glb = (sku in glb_skus) if glb_skus is not None else bool(it.get("bundled_glb"))
    out = {"sku": sku, "name": it.get("name", sku), "bbox_mm": it.get("bbox_mm"), "price_vnd": price, "price_status": it.get("price_status", ""),
           "unit": it.get("unit", "bộ"), "cooling_kw": it.get("cooling_kw"), "power_w": it.get("power_w"),
           "delta_vnd": (None if price is None or cur_price is None else (price - cur_price) * qty), "is_current": sku == current,
           "thumb": "/api/arch/furnish/thumb?sku=" + sku, "shape": _shape3d(it)}
    if has_glb:
        out["glb_url"] = "/api/arch/furnish/model_glb?sku=" + urllib.parse.quote(sku, safe="")
    if it.get("mount_height_mm") is not None:
        out["mount_height_mm"] = it.get("mount_height_mm")
    if it.get("mount_top_from_ceiling_mm") is not None:
        out["mount_top_from_ceiling_mm"] = it.get("mount_top_from_ceiling_mm")
    return out


def _shape3d(it):
    from . import thumbs
    try:
        return thumbs.parts3d(it)
    except Exception:  # noqa: BLE001
        return []


ADD_CATEGORIES = ("furniture_loose", "kitchen", "sanitary", "millwork_builtin", "mep_equipment")
SWAP_LIMIT = 14
CATEGORY_VI = {"furniture_loose": "Đồ nội thất", "kitchen": "Bếp", "sanitary": "Thiết bị vệ sinh", "lighting": "Đèn", "millwork_builtin": "Tủ / kệ làm sẵn", "mep_equipment": "Thiết bị cơ điện",
               "door": "Cửa", "window": "Cửa sổ", "elevator": "Thang máy", "tile": "Gạch"}


def _area(it):
    bb = it.get("bbox_mm") or [0, 0]
    return float(bb[0]) * float(bb[1] or 1)


def _in_any_group(sku):
    return any(sku in (g.get("members") or []) for g in load_option_groups())


def _similar(sku, cat):
    """Same-category alternatives for an item that is in no option group, nearest in footprint first (the current one first)."""
    me = cat.get(sku) or {}
    pool = [k for k, v in cat.items() if v.get("category") == me.get("category") and k != sku and not _in_any_group(k) and v.get("bbox_mm")]
    pool.sort(key=lambda k: abs(_area(cat[k]) - _area(me)))
    return [sku] + pool[:SWAP_LIMIT]


def _fx_bbox(fx: dict, cat: dict):
    sz = fx.get("size_mm") if isinstance(fx, dict) else None
    if isinstance(sz, list) and len(sz) == 3 and all(isinstance(v, (int, float)) and v > 0 for v in sz):
        return [int(round(float(v))) for v in sz]
    return ((cat or {}).get((fx or {}).get("sku")) or {}).get("bbox_mm")


def state(spec: dict, cfg: dict = None, project_dir: str = "") -> dict:
    """What can be changed, room by room: {groups, catalog, palette, storeys:[{id,name,rooms:[{id,name,kind,items,addable}],openings}]}.
    Every fixture is listed; it swaps inside its option group, or to the nearest same-category catalog items when it is in none."""
    from . import edit_schema
    schema = edit_schema.load()
    cat = _items()
    glb_skus = _glb_skus_set(cat, cfg=cfg, project_dir=project_dir)
    groups = [g for g in load_option_groups() if g.get("customer")]
    by_sku = {m: g for g in groups for m in g.get("members") or []}
    out_groups = [{"id": g["id"], "name_vi": g.get("name_vi", g["id"]), "members": [_card(m, cat, glb_skus=glb_skus) for m in g["members"] if m in cat]} for g in groups]
    def _item_dict(fx, st_elev: float, fallback_sid: str) -> dict:
        g = by_sku.get(fx["sku"])
        members = (g["members"] if g else _similar(fx["sku"], cat))
        return {"outside": chat_edit._space_at(spec, fx.get("storey_id") or fallback_sid, float((fx.get("pos_mm") or [0, 0])[0]), float((fx.get("pos_mm") or [0, 0])[1])) is None,
                "id": fx["id"], "sku": fx["sku"], "group": g["id"] if g else "", "group_name": g.get("name_vi", g["id"]) if g else CATEGORY_VI.get(cat[fx["sku"]].get("category"), cat[fx["sku"]].get("category") or ""),
                "name": cat[fx["sku"]].get("name", fx["sku"]), "pos_mm": fx.get("pos_mm"), "rot_deg": fx.get("rot_deg", 0), "qty": int(fx.get("qty", 1)),
                "bbox_mm": _fx_bbox(fx, cat), "default_bbox_mm": cat[fx["sku"]].get("bbox_mm"),
                "edit": edit_schema.describe(fx, cat[fx["sku"]].get("category") or "", schema, st_elev),
                "alternatives": [_card(m, cat, fx["sku"], int(fx.get("qty", 1)), glb_skus=glb_skus) for m in members if m in cat]}

    fixtures = {}
    for fx in spec.get("fixtures") or []:
        fixtures.setdefault(fx.get("space_id"), []).append(fx)
    storeys = []
    for st in spec.get("storeys") or []:
        st_elev = float(st.get("elevation_mm") or 0)
        spaces_by_id = {sp["id"]: sp for sp in spec.get("spaces") or [] if sp.get("storey_id") == st["id"]}
        placed_ids = set()
        rooms = []
        for sp in spec.get("spaces") or []:
            if sp.get("storey_id") != st["id"] or sp.get("kind") in SKIP_KINDS:
                continue
            items = []
            for fx in fixtures.get(sp["id"], []):
                if fx.get("sku") not in cat:
                    continue
                placed_ids.add(fx["id"])
                items.append(_item_dict(fx, st_elev, sp["storey_id"]))
            addable = [g["id"] for g in groups if sp.get("kind") in (g.get("rooms") or [])]
            rooms.append({"id": sp["id"], "name": sp.get("name", sp["id"]), "kind": sp.get("kind"), "items": items, "addable": addable})
        extra_by_space = {}
        for fx in spec.get("fixtures") or []:
            if fx.get("storey_id") != st["id"] or fx.get("id") in placed_ids or fx.get("sku") not in cat:
                continue
            placed_ids.add(fx["id"])
            sid = fx.get("space_id") or ""
            extra_by_space.setdefault(sid, []).append(_item_dict(fx, st_elev, st["id"]))
        for sid, items in extra_by_space.items():
            sp = spaces_by_id.get(sid)
            if sp is not None:
                rooms.append({"id": sp["id"], "name": sp.get("name", sp["id"]), "kind": sp.get("kind"), "items": items, "addable": []})
            else:
                rooms.append({"id": f"SP-{st['id']}-OTHER", "name": f"Khu vực khác ({st['id']})", "kind": "other", "items": items, "addable": []})
        wall_len = {}
        wall_ends = {}
        for w in spec.get("walls") or []:
            p1, p2 = list(w["start_mm"][:2]), list(w["end_mm"][:2])
            wall_len[w["id"]] = ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5
            wall_ends[w["id"]] = (p1, p2)
        openings = []
        for op in spec.get("openings") or []:
            if op.get("storey_id") != st["id"] or op.get("sku") not in cat:
                continue
            same = [k for k, v in cat.items() if v.get("category") == cat[op["sku"]].get("category") and chat_edit.same_opening_size(v, op)]
            wp1, wp2 = wall_ends.get(op.get("host_wall_id"), ([0, 0], [0, 0]))
            openings.append({"id": op["id"], "sku": op["sku"], "kind": op.get("kind"), "host_wall_id": op.get("host_wall_id"), "name": cat[op["sku"]].get("name", op["sku"]),
                             "width_mm": op.get("width_mm"), "offset_mm": op.get("offset_mm"), "wall_len_mm": round(wall_len.get(op.get("host_wall_id"), 0)),
                             "wall_p1": wp1, "wall_p2": wp2,
                             "edit": edit_schema.describe(op, cat[op["sku"]].get("category") or "", schema),
                             "alternatives": [_card(k, cat, op["sku"], glb_skus=glb_skus) for k in ([op["sku"]] + [x for x in same if x != op["sku"]][:SWAP_LIMIT])]})
        storeys.append({"id": st["id"], "elevation_mm": st.get("elevation_mm") or 0, "height_mm": st.get("height_mm") or 3300, "name": st.get("name", st["id"]), "rooms": rooms, "openings": openings, "plan": _plan(spec, st["id"], cat, {i["id"] for r in rooms for i in r["items"]})})
    from .. import tunables
    from .chat_edit import PALETTE_KEYS
    import json as _json
    import os as _os
    from .lib_store import _base_dir
    pre_path = _os.path.join(_base_dir(), "catalog", "palette_presets.json")
    presets = _json.load(open(pre_path, encoding="utf-8")).get("presets", []) if _os.path.isfile(pre_path) else []
    palette = [{"key": k, "label": lab, "hex": (spec.get("palette") or {}).get(k) or ""} for k, lab in PALETTE_KEYS.items()]
    catalog = [dict(_card(k, cat, glb_skus=glb_skus), category=v.get("category")) for k, v in cat.items() if v.get("category") in ADD_CATEGORIES and v.get("bbox_mm")]
    return {"groups": out_groups, "catalog": catalog, "palette": palette, "palette_presets": presets, "storeys": storeys,
            "lot_mm": [int(round(v)) for v in chat_edit._lot(spec)],
            "snap": {"wall_mm": float(tunables.get("edit.snap_wall_mm")), "align_mm": float(tunables.get("edit.snap_align_mm")), "wall_gap_mm": WALL_GAP_MM}}


def _plan(spec: dict, storey_id: str, cat: dict, editable: set) -> dict:
    """Drawing data for the plan view of one storey (millimetres, y up like the model): walls, rooms, stairs, fixtures with their footprint, openings placed along their wall."""
    walls = {w["id"]: w for w in spec.get("walls") or [] if w.get("storey_id") == storey_id}
    ops = []
    for o in spec.get("openings") or []:
        w = walls.get(o.get("host_wall_id"))
        if not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        ln = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 or 1
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        a, b = float(o.get("offset_mm") or 0), float(o.get("offset_mm") or 0) + float(o.get("width_mm") or 0)
        ops.append({"id": o["id"], "kind": o.get("kind"), "p1": [round(x1 + ux * a), round(y1 + uy * a)], "p2": [round(x1 + ux * b), round(y1 + uy * b)], "t": w.get("thickness_mm") or 200,
                    "editable": o.get("sku") in cat})
    fx = []
    for f in spec.get("fixtures") or []:
        if f.get("storey_id") != storey_id or not f.get("pos_mm"):
            continue
        bb = _fx_bbox(f, cat) or [400, 400, 400]
        w, d = float(bb[0]), float(bb[1])
        if int(round(float(f.get("rot_deg") or 0))) % 180 != 0:
            w, d = d, w
        fx.append({"id": f["id"], "sku": f.get("sku"), "cx": f["pos_mm"][0], "cy": f["pos_mm"][1], "z": (f["pos_mm"][2] if len(f["pos_mm"]) > 2 else 0), "w": round(w), "d": round(d),
                   "rot": int(round(float(f.get("rot_deg") or 0))), "name": (cat.get(f.get("sku")) or {}).get("name", f.get("sku")), "editable": f["id"] in editable})
    return {"walls": [{"id": w["id"], "p1": w["start_mm"], "p2": w["end_mm"], "t": w.get("thickness_mm") or 200, "ext": bool(w.get("is_exterior"))} for w in walls.values()],
            "rooms": [{"id": sp["id"], "name": sp.get("name", sp["id"]), "rect": sp["rect_mm"]} for sp in spec.get("spaces") or [] if sp.get("storey_id") == storey_id and sp.get("rect_mm") and sp.get("kind") not in SKIP_KINDS],
            "stairs": [st["rect_mm"] for st in spec.get("stairs") or [] if st.get("storey_id") == storey_id and st.get("rect_mm")],
            "fixtures": fx, "openings": ops}


def annotate_base(st: dict, base: dict) -> dict:
    """What the basket changes, item by item, against the BUILT revision (`base`): `base_pos_mm` (moved), `base_sku` (swapped), `added` (new), and the
    item's `bbox_mm`. The 3D view draws the built model, so it needs these to show the pending moves and additions. Modifies `st`."""
    cat = _items()
    built = {f["id"]: f for f in base.get("fixtures") or []}
    built_ops = {o["id"]: o for o in base.get("openings") or []}
    for s_ in st["storeys"]:
        for op in s_.get("openings") or []:
            bo = built_ops.get(op["id"])
            if bo is not None and int(round(float(bo.get("offset_mm") or 0))) != int(round(float(op.get("offset_mm") or 0))):
                op["base_offset_mm"] = int(round(float(bo.get("offset_mm") or 0)))
        for r in s_["rooms"]:
            for it in r["items"]:
                it["bbox_mm"] = it.get("bbox_mm") or (cat.get(it["sku"]) or {}).get("bbox_mm")
                b = built.get(it["id"])
                if b is None:
                    it["added"] = True
                    continue
                if b.get("pos_mm") and it.get("pos_mm") and list(b["pos_mm"][:2]) != list(it["pos_mm"][:2]):
                    it["base_pos_mm"] = list(b["pos_mm"][:2])
                zb = lambda q: int(q[2]) if q and len(q) > 2 else 0   # noqa: E731
                if zb(b.get("pos_mm")) != zb(it.get("pos_mm")):
                    it["base_z_mm"] = zb(b.get("pos_mm"))
                if b.get("storey_id") != s_["id"]:
                    it["base_storey_id"] = b["storey_id"]
                if _fx_bbox(b, cat) != it["bbox_mm"]:
                    it["base_size_mm"] = _fx_bbox(b, cat)
                if b.get("sku") != it["sku"]:
                    it["base_sku"] = b["sku"]
                if int(b.get("rot_deg") or 0) != int(it.get("rot_deg") or 0):
                    it["base_rot_deg"] = int(b.get("rot_deg") or 0)
    return st


def compact(st: dict) -> dict:
    """Wire format for big buildings: every item used to carry its own copy of the same list of alternative cards (a 12-storey tower: 1 MB of 1.5 MB). Items and openings keep
    `alt_set` (key into `alt_sets`) and `qty`; the page rebuilds `alternatives` with is_current and the price difference from the current sku. Pure function, input untouched."""
    import copy
    st = copy.deepcopy(st)
    sets = {}

    def pack(obj, qty):
        cards = obj.pop("alternatives", [])
        key = "|".join(c["sku"] for c in cards)
        sets.setdefault(key, [{k: v for k, v in c.items() if k not in ("is_current", "delta_vnd")} for c in cards])
        obj["alt_set"], obj["qty"] = key, qty
    qty_of = {}
    for s_ in st["storeys"]:
        for r in s_["rooms"]:
            for it in r["items"]:
                q = int(it.get("qty") or 1)
                pack(it, q)
        for o in s_["openings"]:
            pack(o, 1)
    st["alt_sets"] = sets
    return st


def fit_check(spec: dict, target_id: str) -> dict:
    """For the swap dialog: which alternatives of one fixture would NOT fit where it stands (clash with a neighbour, out of the room, on the stair) -> {sku: reason}.
    Fast (no gates): the same validation the real proposal runs first."""
    from . import chat_edit
    st = state(spec)
    item = next((i for s_ in st["storeys"] for r in s_["rooms"] for i in r["items"] if i["id"] == target_id), None)
    if item is None:
        return {}
    out = {}
    for a in item["alternatives"]:
        if a["is_current"]:
            continue
        errs = chat_edit.validate_patch(spec, swap_patch(target_id, a["sku"]))
        if errs:
            out[a["sku"]] = errs[0]["error"]
    return out


def swap_patch(target_id: str, new_sku: str) -> dict:
    return {"operations": [{"op": "swap_sku", "target_id": target_id, "new_sku": new_sku}], "note": "Khách chọn đổi món"}


def move_patch(target_id: str, dx_mm=0, dy_mm=0, rot_deg=None, z_mm=None, storey_id=None, size_mm=None) -> dict:
    op = {"op": "move_element", "target_id": target_id, "dx_mm": int(dx_mm or 0), "dy_mm": int(dy_mm or 0)}
    if z_mm is not None:
        op["z_mm"] = int(z_mm)
    if rot_deg is not None:
        op["rot_deg"] = int(rot_deg)
    if storey_id:
        op["storey_id"] = str(storey_id)
    if size_mm is not None:
        op["size_mm"] = [] if size_mm == [] else [int(round(float(v))) for v in size_mm]
    return {"operations": [op], "note": "Khách chỉnh vị trí"}


def palette_patch(key: str, hex_: str) -> dict:
    return {"operations": [{"op": "set_palette", "key": key, "hex": hex_}], "note": "Khách đổi màu"}


def remove_patch(target_id: str) -> dict:
    return {"operations": [{"op": "remove_element", "target_id": target_id}], "note": "Khách bỏ món"}


def _opening_spans(spec: dict, storey_id: str) -> list:
    """[(axis, fixed_coord, lo, hi)] world intervals of doors/windows on axis-aligned walls: axis 'x' = wall runs along x at y=fixed_coord."""
    walls = {w["id"]: w for w in spec.get("walls") or [] if w.get("storey_id") == storey_id}
    out = []
    for op in spec.get("openings") or []:
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"][:2], w["end_mm"][:2]
        off, wd = float(op.get("offset_mm") or 0), float(op.get("width_mm") or 0)
        if abs(y1 - y2) < 1:
            lo = min(x1, x2) + off
            out.append(("x", y1, lo, lo + wd))
        elif abs(x1 - x2) < 1:
            lo = min(y1, y2) + off
            out.append(("y", x1, lo, lo + wd))
    return out


def candidates(spec: dict, space_id: str, sku: str) -> list:
    """Free wall-hugging spots for `sku` in the room, best first: [(x, y, rot_deg)] with the item's back to the wall (local -Y is the back:
    rot 0 = back at south, 180 = north, -90 = west, 90 = east). Skips spans in front of doors/windows and anything overlapping another fixture;
    door swing and clearances are judged by the gates when the patch is previewed."""
    cat = _items()
    sp = next((s for s in spec.get("spaces") or [] if s.get("id") == space_id), None)
    st = next((s for s in spec.get("storeys") or [] if s.get("id") == (sp or {}).get("storey_id")), None)
    it = cat.get(sku)
    if not sp or not st or not it or not it.get("bbox_mm"):
        return []
    rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
    z = chat_edit._mount_z(st, it)
    w0, d0 = float(it["bbox_mm"][0]), float(it["bbox_mm"][1])
    spans = _opening_spans(spec, st["id"])
    out = []
    for rank, (side, rot) in enumerate((("south", 0), ("north", 180), ("west", -90), ("east", 90))):
        along_x = side in ("south", "north")
        length, depth = (w0, d0) if along_x else (w0, d0)             # the item's width runs along the wall, its depth into the room
        room_len, room_dep = (rw, rd) if along_x else (rd, rw)
        if length + 2 * WALL_GAP_MM > room_len or depth + 2 * WALL_GAP_MM > room_dep:
            continue
        wall_line = {"south": ry, "north": ry + rd, "west": rx, "east": rx + rw}[side]
        for k in range(int((room_len - length - 2 * WALL_GAP_MM) // STEP_MM) + 1):
            a0 = (rx if along_x else ry) + WALL_GAP_MM + k * STEP_MM            # start of the span along the wall
            a1 = a0 + length
            if any(ax == ("x" if along_x else "y") and abs(fc - wall_line) < 350 and lo < a1 + 150 and a0 - 150 < hi for ax, fc, lo, hi in spans):
                continue
            c = a0 + length / 2
            off = WALL_GAP_MM + depth / 2
            x, y = {"south": (c, ry + off), "north": (c, ry + rd - off), "west": (rx + off, c), "east": (rx + rw - off, c)}[side]
            if chat_edit.clash_ids(spec, st["id"], [x, y, z], sku, rot, cat=cat):
                continue
            mid = (rx + rw / 2) if along_x else (ry + rd / 2)
            out.append((rank, abs(c - mid), int(x), int(y), rot))
    out.sort()
    return [(x, y, rot) for _r, _c, x, y, rot in out]


def snap_pose(spec: dict, storey_id: str, sku: str, x: float, y: float, rot=None, exclude_id: str = "") -> dict:
    """Where an item dropped / dragged at (x, y) really goes: when its back would be within `edit.snap_wall_mm` of a wall of the room it is in, it is
    put against that wall with its back to it (same convention as `candidates`); otherwise it stays where it is (5 cm grid) with the rotation it has.
    Then, on the axes the wall does not fix, its centre or an edge lines up with a neighbour's within `edit.snap_align_mm` (`exclude_id` = the item being moved).
    -> {pos_mm: [x, y], rot_deg, snapped: '' | 'wall:<side>', aligned: [{axis, with, mm}]}. Pure; a point outside every room is only rounded."""
    from .. import tunables
    cat = _items()
    sp = chat_edit._space_at(spec, storey_id, x, y)
    it = cat.get(sku) or {}
    bb = it.get("bbox_mm")
    rot0 = int(rot) if rot is not None else 0
    plain = {"pos_mm": [int(round(x / 50) * 50), int(round(y / 50) * 50)], "rot_deg": rot0, "snapped": "", "aligned": []}
    if sp is None or not bb:
        return plain
    reach = float(tunables.get("edit.snap_wall_mm"))
    rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
    w0, d0 = float(bb[0]), float(bb[1])
    best = None
    for side, r in (("south", 0), ("north", 180), ("west", -90), ("east", 90)):
        dist = {"south": y - ry, "north": ry + rd - y, "west": x - rx, "east": rx + rw - x}[side]
        gap = dist - d0 / 2 - WALL_GAP_MM
        if gap <= reach and (best is None or gap < best[0]):
            best = (gap, side, r)
    if best is None:
        return _align(spec, storey_id, plain, bb, exclude_id, free=("x", "y"), fx=(x, y))
    _g, side, r = best
    off = WALL_GAP_MM + d0 / 2
    clamp = lambda v, lo, hi: (lo + hi) / 2 if lo > hi else min(max(v, lo), hi)
    if side in ("south", "north"):
        cx = clamp(x, rx + WALL_GAP_MM + w0 / 2, rx + rw - WALL_GAP_MM - w0 / 2)
        pos = (cx, ry + off if side == "south" else ry + rd - off)
    else:
        cy = clamp(y, ry + WALL_GAP_MM + w0 / 2, ry + rd - WALL_GAP_MM - w0 / 2)
        pos = (rx + off if side == "west" else rx + rw - off, cy)
    out = {"pos_mm": [int(round(pos[0] / 50) * 50), int(round(pos[1] / 50) * 50)], "rot_deg": r, "snapped": "wall:" + side, "aligned": []}
    return _align(spec, storey_id, out, bb, exclude_id, free=("x",) if side in ("south", "north") else ("y",), fx=(x, y))


def _align(spec, storey_id, pose, bb, exclude_id, free, fx):
    """Pull the free axes of `pose` onto a neighbour's centre line or edge (guide lines), if one is within `edit.snap_align_mm` of where the item
    really is (`fx`, not the 5 cm rounded spot). Footprints turn with the item's rotation. Nearest guide wins per axis."""
    from .. import tunables
    reach = float(tunables.get("edit.snap_align_mm"))
    if reach <= 0:
        return pose
    half = lambda b, r: ((b[1] / 2, b[0] / 2) if int(r or 0) % 180 else (b[0] / 2, b[1] / 2))
    mw, md = half(bb, pose["rot_deg"])
    for axis, i in (("x", 0), ("y", 1)):
        if axis not in free:
            continue
        me = (mw, md)[i]
        best = None
        for f in spec.get("fixtures") or []:
            if f.get("storey_id") != storey_id or f.get("id") == exclude_id:
                continue
            nb = (_items().get(f.get("sku")) or {}).get("bbox_mm")
            if not nb or not f.get("pos_mm"):
                continue
            nh = half(nb, f.get("rot_deg"))[i]
            c = float(f["pos_mm"][i])
            for kind, target, mine in (("tâm", c, 0.0), ("mép −", c - nh, -me), ("mép +", c + nh, me)):
                d = abs((target - mine) - fx[i])
                if d <= reach and (best is None or d < best[0]):
                    best = (d, target - mine, f["id"], kind)
        if best:
            v = int(round(best[1]))
            pose = dict(pose, pos_mm=[v, pose["pos_mm"][1]] if i == 0 else [pose["pos_mm"][0], v],
                        aligned=pose["aligned"] + [{"axis": axis, "with": best[2], "on": best[3], "mm": v}])
    return pose


def replace_patch(spec: dict, target_id: str, sku: str) -> dict:
    """Put another catalog item exactly where `target_id` stands (same place, same direction): remove, then add. Works across categories."""
    fx = next((f for f in spec.get("fixtures") or [] if f.get("id") == target_id), None)
    if fx is None:
        raise ValueError("không tìm thấy món '%s'" % target_id)
    return {"operations": [{"op": "remove_element", "target_id": target_id},
                           {"op": "add_fixture", "sku": sku, "storey_id": fx["storey_id"], "pos_mm": [int(fx["pos_mm"][0]), int(fx["pos_mm"][1])],
                            "rot_deg": int(fx.get("rot_deg") or 0)}], "note": "Khách thay món bằng món khác"}


def add_patch(spec: dict, space_id: str, sku: str, pos=None, rot=0, z_mm=None, storey_id=None) -> dict:
    sp = next((s for s in spec.get("spaces") or [] if s.get("id") == space_id), None)
    sid = str(storey_id or (sp or {}).get("storey_id") or "")
    st_ok = any(s.get("id") == sid for s in spec.get("storeys") or [])
    if pos is None:
        if not sp:
            raise ValueError("không có phòng '%s'" % space_id)
        cand = candidates(spec, space_id, sku)
        if not cand:
            raise ValueError("không còn chỗ trống trong phòng này cho món đã chọn")
        pos, rot = cand[0][:2], cand[0][2]
    elif not sid or not st_ok:
        raise ValueError("không có tầng '%s'" % sid if sid else "không có phòng '%s'" % space_id)
    op = {"op": "add_fixture", "sku": sku, "storey_id": sid, "pos_mm": [int(pos[0]), int(pos[1])], "rot_deg": int(rot)}
    if z_mm is not None:
        op["z_mm"] = int(round(float(z_mm)))
    return {"operations": [op], "note": "Khách thêm món vào phòng"}


def propose_add(spec: dict, space_id: str, sku: str, project_dir: str = "") -> dict:
    """Try the best free spots through the full gates until one is clean; -> {patch, preview, tried}. Raises ValueError when none fits."""
    cand = candidates(spec, space_id, sku)
    if not cand:
        raise ValueError("không còn chỗ trống trong phòng này cho món đã chọn")
    sp = next(s for s in spec["spaces"] if s["id"] == space_id)
    last = None
    for n, (x, y, rot) in enumerate(cand[:MAX_TRIES], 1):
        patch = add_patch(spec, space_id, sku, (x, y), rot)
        pv = chat_edit.preview(spec, patch, project_dir)
        last = {"patch": patch, "preview": pv, "tried": n}
        if pv.get("ok") and not pv.get("new_failures"):
            return last
    last["note"] = "chưa tìm được chỗ đạt mọi cổng; đây là phương án thử gần nhất (xem cổng trượt)"
    return last


def advice(spec: dict, patch: dict) -> list:
    """Plain-language notes the gates do not give: cooling power of the AC units chosen for a room against the room's design cooling load.
    (Gate M1 still sizes its own auto-placed AC devices; units picked here are the customer's choice and are costed, drawn and checked here.)"""
    from . import mep_loads
    from .lib_store import load_mep_design_loads
    cat = _items()
    import copy
    after = copy.deepcopy(spec)
    for op in patch.get("operations") or []:
        if op.get("op") == "swap_sku":
            for fx in after.get("fixtures") or []:
                if fx["id"] == op["target_id"]:
                    fx["sku"] = op["new_sku"]
        elif op.get("op") in chat_edit.OPS:
            chat_edit.apply_op(after, op)
    rooms = set()
    for op in patch.get("operations") or []:
        fx = next((f for f in after.get("fixtures") or [] if f["id"] == op.get("target_id")), None)
        sku = op.get("sku") or (fx or {}).get("sku")
        if (cat.get(sku) or {}).get("cooling_kw"):
            if fx:
                rooms.add(fx.get("space_id"))
            elif op.get("op") == "add_fixture":
                sp = chat_edit._space_at(after, op["storey_id"], float(op["pos_mm"][0]), float(op["pos_mm"][1]))
                rooms.add((sp or {}).get("id"))
    notes = []
    rules = load_mep_design_loads(None, spec)
    for rid in sorted(r for r in rooms if r):
        sp = next(s for s in after["spaces"] if s["id"] == rid)
        load = mep_loads.design_space(sp, after, rules)["cooling"]["load_kw"]
        have = sum(float((cat.get(f["sku"]) or {}).get("cooling_kw") or 0) for f in after.get("fixtures") or [] if f.get("space_id") == rid)
        if load <= 0:
            continue
        if have < 0.95 * load:
            notes.append("%s: tải lạnh tính toán %.1f kW, máy đã chọn chỉ %.1f kW — thiếu, nên chọn máy lớn hơn hoặc thêm một máy." % (sp.get("name", rid), load, have))
        elif have > 2.0 * load:
            notes.append("%s: máy đã chọn %.1f kW, hơn gấp đôi tải tính toán %.1f kW — dư công suất, tốn điện và chạy ngắt quãng." % (sp.get("name", rid), have, load))
        else:
            notes.append("%s: máy đã chọn %.1f kW, tải tính toán %.1f kW — phù hợp." % (sp.get("name", rid), have, load))
    return notes
