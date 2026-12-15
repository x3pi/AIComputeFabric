"""Edit a built design by saying what to change, review exactly what would change, then make a new revision.

  propose -> (model turns the sentence into typed operations, OR the caller sends operations directly)
          -> validate (ids exist, SKUs are in the catalog, positions are inside the storey, openings fit their wall)
          -> preview (readable list of changes + the code gates before/after; NOTHING is written)
  commit  -> new revision through the same path as `arch edit` (locks respected, cost diff, revision log), optional rebuild.

The model never writes the design: it can only emit operations from a fixed list, and every operation is checked here before it can be applied.
"""
import copy
import json
import math
import os
import re

OPS = ("add_fixture", "remove_element", "move_element", "provide_lift", "provide_reception", "set_palette", "set_finish")
EXTERIOR_OPS = ("set_part_material", "update_opening_group", "set_balcony_railing", "set_roof_type", "set_gate_style", "upsert_tree", "set_exterior_extras")
EXTERIOR_PART_IDS = ("walls", "facade", "roof", "mainDoor", "windows", "balcony", "railing", "gateFence", "garden")
PART_TO_PALETTE = {
    "walls": "wall_hex",
    "facade": "wood_hex",
    "roof": "roof_hex",
    "mainDoor": "frame_hex",
    "windows": "frame_hex",
    "balcony": "trim_hex",
    "railing": "trim_hex",
}
PALETTE_KEYS = {"wall_hex": "tường ngoài", "trim_hex": "gờ chỉ và viền", "frame_hex": "khung cửa", "wood_hex": "gỗ ốp mặt tiền", "roof_hex": "mái"}
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
LEGACY_OPS = ("set_storey_height", "swap_sku", "update_element", "enable_subsystem", "disable_subsystem", "set_typology_profile",
              "enable_interior_studio", "disable_interior_studio", "apply_open_kitchen", "merge_render_overrides", "set_geotech")
STOREY_H_MIN_MM, STOREY_H_MAX_MM = 2400, 6000
MOVABLE = ("fixtures", "openings")


def _storey(spec, sid):
    return next((s for s in spec.get("storeys") or [] if s["id"] == sid), None)


def _find(spec, target_id):
    for coll in ("fixtures", "openings", "walls", "spaces", "stairs", "slabs", "columns", "beams"):
        for it in spec.get(coll) or []:
            if it.get("id") == target_id or it.get("ifc_guid") == target_id:
                return coll, it
    return None, None


def _lot(spec):
    s = spec.get("site") or {}
    return float(s.get("width_mm") or 0), float(s.get("depth_mm") or 0)


def _space_at(spec, sid, x, y):
    best = None
    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or sp.get("kind") in ("void",):
            continue
        rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
        if rx <= x <= rx + rw and ry <= y <= ry + rd:
            if best is None or rw * rd < best[1]:
                best = (sp, rw * rd)
    return best[0] if best else None


def save_problems(spec: dict, ids=None) -> list:
    """What stops a design from being SAVED (editing is free): an item whose position is outside the lot. `ids` limits the check to the items
    the user touched. -> [{id, name, kind, message}]"""
    W, D = _lot(spec)
    out = []
    if not W:
        return out
    cat = _catalog()
    for f in spec.get("fixtures") or []:
        if ids is not None and f.get("id") not in ids:
            continue
        p = f.get("pos_mm") or [0, 0]
        if not (0 <= float(p[0]) <= W and 0 <= float(p[1]) <= D):
            nm = (cat.get(f.get("sku")) or {}).get("name") or f.get("sku") or f.get("id")
            out.append({"id": f["id"], "name": str(nm)[:60], "kind": "outside_lot",
                        "message": "%s nằm ngoài lô đất (%d, %d)" % (str(nm)[:40], p[0], p[1])})
    return out


def zone_near(spec, sid, x, y):
    """The zone label of a point, always: the room containing it, else the nearest room of the storey however far (None only when the storey has no room).
    The zone is a statistic computed from the position; it never limits where an item may be put."""
    import math
    z = zone_at(spec, sid, x, y)
    if z is not None:
        return z
    best = None
    for s_ in spec.get("spaces") or []:
        if s_.get("storey_id") != sid or s_.get("kind") in ("void",) or not s_.get("rect_mm"):
            continue
        rx, ry, rw, rd = (float(v) for v in s_["rect_mm"][:4])
        d = math.hypot(max(rx - x, 0, x - (rx + rw)), max(ry - y, 0, y - (ry + rd)))
        if best is None or d < best[0]:
            best = (d, s_)
    if best is None:
        return None
    return {"space_id": best[1]["id"], "name": best[1].get("name", best[1]["id"]), "kind": best[1].get("kind"), "inside": False, "dist_mm": int(best[0])}


def zone_at(spec, sid, x, y):
    """The zone a point on storey `sid` belongs to: the smallest room that contains it, else (free placement) the nearest room within
    `edit.free_place_mm` of it (a corridor, balcony, yard...). -> {space_id, name, kind, inside, dist_mm} or None when no room is near enough."""
    import math
    from .. import tunables
    sp = _space_at(spec, sid, x, y)
    if sp is not None:
        return {"space_id": sp["id"], "name": sp.get("name", sp["id"]), "kind": sp.get("kind"), "inside": True, "dist_mm": 0}
    reach = float(tunables.get("edit.free_place_mm"))
    best = None
    for s_ in spec.get("spaces") or []:
        if s_.get("storey_id") != sid or s_.get("kind") in ("void",):
            continue
        rx, ry, rw, rd = (float(v) for v in s_["rect_mm"][:4])
        d = math.hypot(max(rx - x, 0, x - (rx + rw)), max(ry - y, 0, y - (ry + rd)))
        if d <= reach and (best is None or d < best[0]):
            best = (d, s_)
    if best is None:
        return None
    return {"space_id": best[1]["id"], "name": best[1].get("name", best[1]["id"]), "kind": best[1].get("kind"), "inside": False, "dist_mm": int(best[0])}


def _catalog():
    from .lib_store import load_catalog
    return load_catalog()["items"]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _mount_z(st, item) -> int:
    """Height of the item's underside above the storey floor: wall-hung things (TV, split AC) sit at `mount_height_mm`; a ceiling cassette hangs `mount_top_from_ceiling_mm` below the slab."""
    z = int(st.get("elevation_mm") or 0)
    if item.get("mount_top_from_ceiling_mm") is not None:
        return z + int(st.get("height_mm") or 0) - int(item["mount_top_from_ceiling_mm"]) - int((item.get("bbox_mm") or [0, 0, 0])[2])
    return z + int(item.get("mount_height_mm") or 0)


def _box3(pos, bbox, rot):
    w, d, h = (float(v) for v in (list(bbox) + [0, 0, 0])[:3])
    if int(round(float(rot or 0))) % 180 == 90:
        w, d = d, w
    x, y = float(pos[0]), float(pos[1])
    z = float(pos[2]) if len(pos) > 2 else 0.0
    return (x - w / 2, y - d / 2, z, x + w / 2, y + d / 2, z + h)


def _fx_bbox(fx: dict, cat: dict) -> list:
    sz = fx.get("size_mm") if isinstance(fx, dict) else None
    if isinstance(sz, list) and len(sz) == 3 and all(_num(v) and float(v) > 0 for v in sz):
        return [float(v) for v in sz]
    return ((cat or {}).get((fx or {}).get("sku")) or {}).get("bbox_mm") or [0, 0, 0]


def clash_ids(spec: dict, storey_id: str, pos, sku: str, rot=0, ignore_id: str = "", cat: dict = None, bbox_override=None) -> set:
    """Ids of other fixtures on the storey whose 3D box overlaps the box of `sku` placed at `pos`; ceiling lights and items without a size are ignored."""
    cat = cat or _catalog()
    me = _box3(pos, bbox_override or (cat.get(sku) or {}).get("bbox_mm") or [0, 0, 0], rot)
    if me[3] <= me[0] or me[4] <= me[1] or me[5] <= me[2]:
        return set()
    out = set()
    for fx in spec.get("fixtures") or []:
        if fx.get("id") == ignore_id or fx.get("storey_id") != storey_id:
            continue
        it = cat.get(fx.get("sku")) or {}
        f_bb = _fx_bbox(fx, cat)
        if it.get("category") == "lighting" or not f_bb or not any(f_bb):
            continue
        b = _box3(fx["pos_mm"], f_bb, fx.get("rot_deg"))
        if me[0] < b[3] - 1 and b[0] < me[3] - 1 and me[1] < b[4] - 1 and b[1] < me[4] - 1 and me[2] < b[5] - 1 and b[2] < me[5] - 1:
            out.add(fx.get("id"))
    return out


def outside_room(spec: dict, storey_id: str, pos, sku: str, rot=0, cat: dict = None, tol: float = None, check_room: bool = True, bbox_override=None) -> str:
    """Why a floor or wall item placed at `pos` does not fit: its footprint leaves the room it stands in (more than `tol` mm, wall thickness) or lands on a stair. "" when it fits.
    Ceiling lights are not checked."""
    from .. import tunables
    cat = cat or _catalog()
    it = cat.get(sku) or {}
    eff_bb = bbox_override or it.get("bbox_mm")
    if it.get("category") == "lighting" or not eff_bb or not any(eff_bb):
        return ""
    tol = float(tunables.get("edit.room_edge_tolerance_mm") if tol is None else tol)
    b = _box3(pos, eff_bb, rot)
    sp = _space_at(spec, storey_id, float(pos[0]), float(pos[1]))
    if sp is None:
        return ""
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    if check_room and (b[0] < rx - tol or b[1] < ry - tol or b[3] > rx + rw + tol or b[4] > ry + rd + tol):
        return "ra ngoài phòng “%s” (món rộng %d × %d mm)" % (sp.get("name", sp["id"]), b[3] - b[0], b[4] - b[1])
    if float(pos[2] if len(pos) > 2 else 0) - _storey_base(spec, storey_id) < 1000:      # a floor-standing item may not stand on the stair
        for st in spec.get("stairs") or []:
            if st.get("storey_id") == storey_id and st.get("rect_mm"):
                sx, sy, sw, sd = (float(v) for v in st["rect_mm"][:4])
                if b[0] < sx + sw - 1 and sx < b[3] - 1 and b[1] < sy + sd - 1 and sy < b[4] - 1:
                    return "đè lên thang"
    return ""


def _storey_base(spec: dict, storey_id: str) -> float:
    st = next((x for x in spec.get("storeys") or [] if x["id"] == storey_id), None)
    return float((st or {}).get("elevation_mm") or 0)


def same_opening_size(item: dict, opening: dict) -> bool:
    """A door or window can be swapped only for one of the same width and height: the hole in the wall stays the same."""
    return (int(item.get("width_mm") or 0), int(item.get("height_mm") or 0)) == (int(opening.get("width_mm") or 0), int(opening.get("height_mm") or 0))


def group_of(sku: str, groups=None):
    from .lib_store import load_option_groups
    for g in groups if groups is not None else load_option_groups():
        if sku in (g.get("members") or []):
            return g["id"]
    return None


def _step(spec: dict, op: dict) -> None:
    """Apply one already-validated operation to a private copy, so the next operation of the same patch sees its result (add a TV, then move it)."""
    try:
        k = (op or {}).get("op")
        if k in OPS or k in EXTERIOR_OPS:
            apply_op(spec, op)
        elif k == "swap_sku":
            for coll in ("openings", "fixtures"):
                for it in spec.get(coll) or []:
                    if it.get("id") == op.get("target_id"):
                        it["sku"] = str(op.get("new_sku"))
    except Exception:  # noqa: BLE001 - a step that cannot be simulated must not hide the real error of the next one
        pass


LOT_MARGIN_MM = 50000          # beyond this a position is a typo, not a placement


def validate_patch(spec: dict, patch: dict, soft: list = None) -> list:
    """-> [{index, op, error}] in Vietnamese; empty = every operation is applicable. Overlapping another item or a stair does not block (free placement):
    those notes go to `soft` when a list is given, and are dropped otherwise."""
    errs = []
    cat = None
    ops = (patch or {}).get("operations")
    if not isinstance(ops, list) or not ops:
        return [{"index": -1, "op": "", "error": "không có thao tác nào"}]
    if len(ops) > 1:
        import copy
        spec = copy.deepcopy(spec)                     # each operation is checked against the design left by the ones before it
    for i, op in enumerate(ops):
        n_before = len(errs)
        k = (op or {}).get("op")

        def bad(msg):
            errs.append({"index": i, "op": k, "error": msg})

        def note_(msg):
            if soft is not None:
                soft.append(msg)
        if k not in OPS and k not in LEGACY_OPS and k not in EXTERIOR_OPS:
            bad("thao tác không có trong danh sách cho phép")
            continue
        if k == "add_fixture":
            cat = cat or _catalog()
            st = _storey(spec, op.get("storey_id"))
            pos = op.get("pos_mm")
            if not st:
                bad("tầng '%s' không tồn tại" % op.get("storey_id"))
            elif op.get("sku") not in cat:
                bad("mã SKU '%s' không có trong danh mục" % op.get("sku"))
            elif not (isinstance(pos, list) and len(pos) >= 2 and all(_num(v) is not None for v in pos[:2])):
                bad("thiếu vị trí pos_mm [x, y] bằng số")
            else:
                W, D = _lot(spec)
                far_out = W and not (-LOT_MARGIN_MM <= float(pos[0]) <= W + LOT_MARGIN_MM and -LOT_MARGIN_MM <= float(pos[1]) <= D + LOT_MARGIN_MM)
                if far_out:                                  # a typo-sized coordinate is refused; just outside the lot is allowed and noted
                    bad("vị trí (%d, %d) cách lô đất %d × %d mm quá xa (hơn %d m)" % (pos[0], pos[1], W, D, LOT_MARGIN_MM // 1000))
                else:
                    if W and not (0 <= float(pos[0]) <= W and 0 <= float(pos[1]) <= D):
                        note_("vị trí (%d, %d) nằm ngoài lô đất %d × %d mm" % (pos[0], pos[1], W, D))
                    raw_z = op.get("z_mm") if op.get("z_mm") is not None else (pos[2] if len(pos) >= 3 else None)
                    if raw_z is not None:
                        nz = _num(raw_z)
                        elev = float(st.get("elevation_mm") or 0)
                        top = elev + float(st.get("height_mm") or 1e9)
                        h_ = float((cat[op["sku"]].get("bbox_mm") or [0, 0, 0])[2] or 0)
                        if nz is None:
                            bad("độ cao mới phải là số")
                            continue
                        elif nz < elev or nz + h_ > top:
                            bad("độ cao mới đưa món lọt ra ngoài tầng %s (cao so với sàn từ 0 đến %d cm, món cao %d cm)" % (st["id"], max(0, int((top - elev - h_) // 10)), int(round(h_ / 10))))
                            continue
                        z = nz
                    else:
                        z = _mount_z(st, cat[op["sku"]])
                    hit = clash_ids(spec, st["id"], [pos[0], pos[1], z], op["sku"], op.get("rot_deg"), cat=cat)
                    if hit:
                        note_("đồ mới đè lên %s tại vị trí (%d, %d)" % (", ".join(sorted(hit)[:3]), pos[0], pos[1]))
                    else:
                        why = outside_room(spec, st["id"], [pos[0], pos[1], z], op["sku"], op.get("rot_deg"), cat, check_room=False)
                        if why:
                            note_("đồ mới %s" % why)
        elif k == "remove_element":
            coll, it = _find(spec, op.get("target_id"))
            if it is None:
                bad("không tìm thấy phần tử '%s'" % op.get("target_id"))
            elif coll not in MOVABLE:
                bad("chỉ xóa được đồ nội thất và cửa (không xóa tường/sàn/thang bằng câu lệnh)")
        elif k == "move_element":
            coll, it = _find(spec, op.get("target_id"))
            if it is None:
                bad("không tìm thấy phần tử '%s'" % op.get("target_id"))
            elif coll not in MOVABLE:
                bad("chỉ dời được đồ nội thất và cửa")
            elif coll == "fixtures":
                p = it["pos_mm"]
                nx = _num(op["pos_mm"][0]) if op.get("pos_mm") else (p[0] + (_num(op.get("dx_mm")) or 0))
                ny = _num(op["pos_mm"][1]) if op.get("pos_mm") else (p[1] + (_num(op.get("dy_mm")) or 0))
                old_sid = it["storey_id"]
                target_sid = str(op.get("storey_id") or old_sid)
                st_ = _storey(spec, target_sid)
                if st_ is None:
                    bad("tầng '%s' không tồn tại" % target_sid)
                elif nx is None or ny is None:
                    bad("vị trí mới phải là số")
                else:
                    cat = cat or _catalog()
                    rot = _num(op.get("rot_deg")) if op.get("rot_deg") is not None else it.get("rot_deg")
                    old_base = _storey_base(spec, old_sid)
                    new_base = float(st_.get("elevation_mm") or 0)
                    st_h = float(st_.get("height_mm") or 1e9)
                    top = new_base + st_h
                    old_bb = _fx_bbox(it, cat)
                    eff_bb = old_bb
                    size_err = False
                    if op.get("size_mm") is not None:
                        raw_sz = op.get("size_mm")
                        if raw_sz == []:
                            eff_bb = (cat.get(it["sku"]) or {}).get("bbox_mm") or [0, 0, 0]
                        elif isinstance(raw_sz, list) and len(raw_sz) == 3 and all(_num(v) is not None and 100 <= float(v) <= 10000 for v in raw_sz):
                            eff_bb = [float(v) for v in raw_sz]
                        else:
                            bad("kích thước phải gồm 3 số [Rộng, Sâu, Cao] trong khoảng 10–1000 cm")
                            size_err = True
                    if not size_err:
                        h_ = float(eff_bb[2] or 0)
                        z = p[2] if len(p) > 2 else old_base
                        if op.get("z_mm") is not None:
                            nz = _num(op["z_mm"])
                            if nz is None:
                                bad("độ cao mới phải là số")
                            elif nz < new_base or nz + h_ > top:
                                bad("độ cao mới đưa món lọt ra ngoài tầng %s (cao so với sàn từ 0 đến %d cm, món cao %d cm)" % (target_sid, max(0, int((top - new_base - h_) // 10)), int(round(h_ / 10))))
                            else:
                                z = nz
                        elif target_sid != old_sid:
                            old_z = float(p[2]) if len(p) > 2 else old_base
                            rel_z = max(0.0, old_z - old_base)
                            max_rel = max(0.0, st_h - h_)
                            z = new_base + min(rel_z, max_rel)
                        elif op.get("size_mm") is not None and float(z) + h_ > top:
                            bad("kích thước cao %d cm vượt trần tầng %s (tối đa %d cm)" % (int(round(h_ / 10)), target_sid, max(0, int((top - float(z)) // 10))))
                        before = clash_ids(spec, old_sid, it["pos_mm"], it["sku"], it.get("rot_deg"), it["id"], cat, bbox_override=old_bb) if target_sid == old_sid else set()
                        now = clash_ids(spec, target_sid, [nx, ny, z], it["sku"], rot, it["id"], cat, bbox_override=eff_bb) - before
                        if now:
                            note_("chỗ mới đè lên %s" % ", ".join(sorted(now)[:3]))
                        else:
                            was = outside_room(spec, old_sid, it["pos_mm"], it["sku"], it.get("rot_deg"), cat, check_room=False, bbox_override=old_bb) if target_sid == old_sid else ""
                            why = outside_room(spec, target_sid, [nx, ny, z], it["sku"], rot, cat, check_room=False, bbox_override=eff_bb)
                            if why and not was:                      # a layout that already did not fit is not made a reason to refuse an unrelated move
                                note_("chỗ mới %s" % why)
            else:
                w = next((w for w in spec.get("walls") or [] if w["id"] == it["host_wall_id"]), None)
                off = _num(op.get("offset_mm")) if op.get("offset_mm") is not None else (float(it["offset_mm"]) + (_num(op.get("dx_mm")) or 0))
                if w and off is not None:
                    L = math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1])
                    if off < 0 or off + float(it["width_mm"]) > L:
                        bad("cửa rộng %d mm đặt tại %d mm sẽ vượt khỏi tường dài %d mm" % (it["width_mm"], off, L))
        elif k == "set_finish":                                      # colour of ONE fixture (not the project palette)
            coll, it = _find(spec, op.get("target_id"))
            if it is None or coll != "fixtures":
                bad("chỉ đổi được màu hoàn thiện của đồ nội thất (không tìm thấy '%s')" % op.get("target_id"))
            elif str(op.get("hex") or "") != "" and not _HEX.fullmatch(str(op.get("hex"))):
                bad("màu phải ở dạng #RRGGBB, ví dụ #F5EEDF (để trống = màu mặc định)")
        elif k == "set_palette":
            if op.get("key") not in PALETTE_KEYS:
                bad("chỉ đổi được màu: " + ", ".join("%s (%s)" % (a, b) for a, b in PALETTE_KEYS.items()))
            elif not _HEX.fullmatch(str(op.get("hex") or "")):
                bad("màu phải ở dạng #RRGGBB, ví dụ #F5EEDF")
        elif k == "set_storey_height":
            h = _num(op.get("height_mm"))
            if not _storey(spec, op.get("storey_id")):
                bad("tầng '%s' không tồn tại" % op.get("storey_id"))
            elif h is None or not (STOREY_H_MIN_MM <= h <= STOREY_H_MAX_MM):
                bad("chiều cao tầng phải trong %d–%d mm" % (STOREY_H_MIN_MM, STOREY_H_MAX_MM))
        elif k == "swap_sku":
            cat = cat or _catalog()
            coll, it = _find(spec, op.get("target_id"))
            if it is None or coll not in MOVABLE:
                bad("không tìm thấy đồ/cửa '%s'" % op.get("target_id"))
            elif op.get("new_sku") not in cat:
                bad("mã SKU '%s' không có trong danh mục" % op.get("new_sku"))
            else:
                ga, gb = group_of(it.get("sku")), group_of(op["new_sku"])
                ca, cb = (cat.get(it.get("sku")) or {}).get("category"), (cat.get(op["new_sku"]) or {}).get("category")
                if (ga or gb) and ga != gb:
                    bad("chỉ đổi được sang món cùng nhóm (%s → %s không cùng nhóm)" % (it.get("sku"), op["new_sku"]))
                elif not (ga or gb) and ca != cb:
                    bad("chỉ đổi được sang món cùng loại (%s → %s khác loại)" % (ca, cb))
                elif coll == "openings" and not same_opening_size(cat[op["new_sku"]], it):
                    bad("cửa/cửa sổ mới khác kích thước lỗ mở hiện tại (%s × %s mm)" % (it.get("width_mm"), it.get("height_mm")))
                elif coll == "fixtures":
                    before = clash_ids(spec, it["storey_id"], it["pos_mm"], it["sku"], it.get("rot_deg"), it["id"], cat)
                    now = clash_ids(spec, it["storey_id"], it["pos_mm"], op["new_sku"], it.get("rot_deg"), it["id"], cat) - before
                    if now:
                        bad("món mới to hơn chỗ cũ và đè lên %s" % ", ".join(sorted(now)[:3]))
                    else:
                        why = outside_room(spec, it["storey_id"], it["pos_mm"], op["new_sku"], it.get("rot_deg"), cat)
                        if why and not outside_room(spec, it["storey_id"], it["pos_mm"], it["sku"], it.get("rot_deg"), cat):
                            bad("món mới to hơn chỗ cũ và %s" % why)
        elif k == "update_element":
            coll, it = _find(spec, op.get("target_id"))
            if it is None:
                bad("không tìm thấy phần tử '%s'" % op.get("target_id"))
            elif not isinstance(op.get("fields"), dict) or not op["fields"]:
                bad("thiếu trường cần sửa")
        elif k == "set_part_material":
            pid_part = str(op.get("part_id") or "")
            if pid_part not in EXTERIOR_PART_IDS:
                bad("bộ phận ngoại thất '%s' không hợp lệ" % pid_part)
            elif op.get("hex") and not _HEX.fullmatch(str(op.get("hex"))):
                bad("màu phải ở dạng #RRGGBB")
        elif k == "update_opening_group":
            grp = str(op.get("group") or "")
            if grp not in ("mainDoor", "windows"):
                bad("nhóm cửa '%s' phải là mainDoor hoặc windows" % grp)
        elif k == "set_balcony_railing":
            if op.get("balcony_depth_m") is not None:
                d_m = _num(op.get("balcony_depth_m"))
                if d_m is None or not (0.4 <= d_m <= 3.0):
                    bad("độ vươn ban công phải trong 0.4–3.0 m")
        elif k == "set_roof_type":
            if not str(op.get("roof_type") or "").strip():
                bad("thiếu kiểu mái")
        elif k == "set_gate_style":
            if not str(op.get("gate_style") or "").strip():
                bad("thiếu kiểu cổng")
        elif k == "upsert_tree":
            if str(op.get("action") or "") not in ("add", "move", "remove"):
                bad("hành động cây xanh phải là add, move hoặc remove")
        elif k == "set_exterior_extras":
            if not isinstance(op.get("extras"), list):
                bad("danh sách tiện ích ngoại thất phải là mảng")
        if len(errs) == n_before and len(ops) > 1:
            _step(spec, op)
    return errs


def apply_op(spec: dict, op: dict) -> dict:
    """Apply one validated typed operation to `spec` IN PLACE (the caller works on a copy) and return it."""
    from .spec_schema import deterministic_ifc_guid
    k = op["op"]
    pid = spec.get("project_id") or "P"
    if k == "add_fixture":
        st = _storey(spec, op["storey_id"])
        x, y = float(op["pos_mm"][0]), float(op["pos_mm"][1])
        _z = zone_near(spec, st["id"], x, y)
        sp = {"id": _z["space_id"] if _z else ""}
        if op.get("z_mm") is not None:
            z_val = int(round(float(op["z_mm"])))
        elif len(op["pos_mm"]) >= 3:
            z_val = int(round(float(op["pos_mm"][2])))
        else:
            z_val = int(_mount_z(st, _catalog().get(op["sku"]) or {}))
        n = 1 + sum(1 for f in spec.get("fixtures") or [] if "-ADD-" in str(f.get("id")))
        fid = str(op.get("id") or "FX-%s-ADD-%d" % (st["id"], n))
        spec.setdefault("fixtures", []).append({"id": fid, "ifc_guid": deterministic_ifc_guid(pid, "FIX:" + fid), "storey_id": st["id"], "space_id": sp["id"],
                                                "sku": op["sku"], "pos_mm": [int(x), int(y), z_val], "rot_deg": int(op.get("rot_deg") or 0),
                                                "include_boq": True})
    elif k == "remove_element":
        coll, it = _find(spec, op["target_id"])
        spec[coll] = [x for x in spec[coll] if x is not it]
    elif k == "move_element":
        coll, it = _find(spec, op["target_id"])
        if coll == "fixtures":
            p = it["pos_mm"]
            if op.get("pos_mm"):
                nx, ny = float(op["pos_mm"][0]), float(op["pos_mm"][1])
            else:
                nx, ny = p[0] + float(op.get("dx_mm") or 0), p[1] + float(op.get("dy_mm") or 0)
            old_sid = it["storey_id"]
            new_sid = str(op.get("storey_id") or old_sid)
            old_base = _storey_base(spec, old_sid)
            new_st = _storey(spec, new_sid) or {}
            new_base = float(new_st.get("elevation_mm") or 0)
            if op.get("size_mm") == []:
                it.pop("size_mm", None)
            elif isinstance(op.get("size_mm"), list) and len(op["size_mm"]) == 3:
                it["size_mm"] = [int(round(float(v))) for v in op["size_mm"]]
            if op.get("z_mm") is not None:
                nz = int(round(float(op["z_mm"])))
            elif new_sid != old_sid:
                cat_h = float(_fx_bbox(it, _catalog())[2] or 0)
                st_h = float(new_st.get("height_mm") or 1e9)
                old_z = float(p[2]) if len(p) > 2 else old_base
                rel_z = max(0.0, old_z - old_base)
                max_rel = max(0.0, st_h - cat_h)
                nz = int(round(new_base + min(rel_z, max_rel)))
            else:
                nz = p[2] if len(p) > 2 else int(old_base)
            it["storey_id"] = new_sid
            it["pos_mm"] = [int(nx), int(ny), int(nz)]
            z = zone_near(spec, new_sid, nx, ny)                 # the zone follows the item (a label for statistics), whatever the distance
            it["space_id"] = z["space_id"] if z else ""
            if op.get("rot_deg") is not None:
                it["rot_deg"] = int(op["rot_deg"])
        else:
            it["offset_mm"] = int(float(op["offset_mm"]) if op.get("offset_mm") is not None else float(it["offset_mm"]) + float(op.get("dx_mm") or 0))
    elif k == "set_finish":
        coll, it = _find(spec, op["target_id"])
        if op.get("hex"):
            it["finish_hex"] = str(op["hex"]).upper()
        else:
            it.pop("finish_hex", None)
    elif k == "set_palette":
        spec.setdefault("palette", {})[op["key"]] = str(op["hex"]).upper()
    elif k == "provide_lift":
        from .lift_reception import provide_lift
        provide_lift(spec, op.get("sku") or "LIFT-PASSENGER-1000KG")
    elif k == "provide_reception":
        from .lift_reception import provide_reception
        provide_reception(spec, op.get("sku") or "FURN-LOBBY-RECEPTION-3200")
    elif k == "set_part_material":
        part_id = str(op["part_id"])
        ext_cfg = spec.setdefault("exterior_config", {})
        pm = ext_cfg.setdefault("part_materials", {})
        cur = dict(pm.get(part_id) or {})
        for fk in ("materialId", "material_id", "roughness", "metalness", "textureScale"):
            if op.get(fk) is not None:
                dst = "materialId" if fk == "material_id" else fk
                cur[dst] = op[fk]
        if op.get("hex"):
            hx = str(op["hex"]).upper()
            cur["colorHex"] = hx
            pal_k = PART_TO_PALETTE.get(part_id)
            if pal_k:
                spec.setdefault("palette", {})[pal_k] = hx
        pm[part_id] = cur
    elif k == "update_opening_group":
        grp = str(op["group"])
        ext_cfg = spec.setdefault("exterior_config", {})
        front_sb = float((spec.get("site") or {}).get("front_setback_mm") or 0)
        walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
        if grp == "mainDoor":
            for src_k, dst_k in (("style", "door_style"), ("size", "door_size"), ("position", "door_position"), ("material", "door_material")):
                if op.get(src_k) is not None:
                    ext_cfg[dst_k] = op[src_k]
            sz_w = {"small": 1800, "medium": 2600, "large": 3200}.get(str(ext_cfg.get("door_size") or "medium"))
            for item in spec.get("openings") or []:
                if item.get("storey_id") == "F1" and item.get("kind") == "door":
                    w = walls_by_id.get(item.get("host_wall_id"))
                    if w and (w.get("is_exterior") or abs(w["start_mm"][1] - front_sb) < 250):
                        wlen = math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1])
                        nw = min(int(wlen - 400), sz_w or int(item.get("width_mm") or 2400))
                        if nw >= 800:
                            item["width_mm"] = nw
                            pos_mode = str(ext_cfg.get("door_position") or "center")
                            if pos_mode == "left":
                                item["offset_mm"] = 200
                            elif pos_mode == "right":
                                item["offset_mm"] = max(200, int(wlen - nw - 200))
                            else:
                                item["offset_mm"] = max(200, int((wlen - nw) * 0.5))
                        break
        else:
            for src_k, dst_k in (("style", "window_style"), ("size", "window_size"), ("position", "window_position"), ("count", "window_count")):
                if op.get(src_k) is not None:
                    ext_cfg[dst_k] = int(op[src_k]) if src_k == "count" else op[src_k]
            sz_w = {"small": 1100, "medium": 1600, "large": 2200}.get(str(ext_cfg.get("window_size") or "medium"))
            for item in spec.get("openings") or []:
                if item.get("kind") == "window":
                    w = walls_by_id.get(item.get("host_wall_id"))
                    if w and sz_w:
                        wlen = math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1])
                        nw = min(int(wlen - 300), sz_w)
                        if nw >= 600:
                            item["width_mm"] = nw
                            item["offset_mm"] = min(int(item.get("offset_mm") or 200), max(150, int(wlen - nw - 150)))
    elif k == "set_balcony_railing":
        ext_cfg = spec.setdefault("exterior_config", {})
        if op.get("balcony_style") is not None:
            ext_cfg["balcony_style"] = str(op["balcony_style"])
        if op.get("balcony_depth_m") is not None:
            ext_cfg["balcony_depth_m"] = float(op["balcony_depth_m"])
        if op.get("railing_type") is not None:
            rt = str(op["railing_type"])
            ext_cfg["railing_type"] = rt
            mapped_style = {"glass": "tempered_glass", "iron-bars": "iron_baluster", "wood-slats": "wood_slat"}.get(rt, "tempered_glass")
            for rl in spec.get("railings") or []:
                rl["style"] = mapped_style
    elif k == "set_roof_type":
        ext_cfg = spec.setdefault("exterior_config", {})
        rt = str(op["roof_type"])
        ext_cfg["roof_type"] = rt
        if op.get("roof_slope_deg") is not None:
            ext_cfg["roof_slope_deg"] = float(op["roof_slope_deg"])
        rt_l = rt.lower()
        pal_style = "hip_japanese" if "nhật" in rt_l else ("gable_thai" if ("thái" in rt_l or "dốc" in rt_l) else "flat_parapet")
        spec.setdefault("palette", {})["roof_style"] = pal_style
    elif k == "set_gate_style":
        ext_cfg = spec.setdefault("exterior_config", {})
        ext_cfg["gate_style"] = str(op["gate_style"])
    elif k == "upsert_tree":
        ext_cfg = spec.setdefault("exterior_config", {})
        trees = list(ext_cfg.get("trees") or [])
        act = str(op.get("action"))
        if act == "add" and len(trees) < 8:
            tid = str(op.get("tree_id") or f"tree-{len(trees) + 1}")
            trees.append({
                "id": tid,
                "label": str(op.get("label") or f"Cây sân #{len(trees) + 1}"),
                "x": float(op.get("x_norm") if op.get("x_norm") is not None else (-0.32 if len(trees) % 2 == 0 else 0.32)),
                "z": float(op.get("z_norm") if op.get("z_norm") is not None else 0.65),
                "scale": float(op.get("scale") or 0.95),
            })
        elif act == "remove" and trees:
            tid = op.get("tree_id")
            trees = [t for t in trees if t.get("id") != tid] if tid else trees[:-1]
        elif act == "move" and trees:
            tid = op.get("tree_id") or trees[0].get("id")
            for t in trees:
                if t.get("id") == tid:
                    if op.get("x_norm") is not None:
                        t["x"] = max(-0.46, min(0.46, float(op["x_norm"])))
                    if op.get("z_norm") is not None:
                        t["z"] = max(-0.85, min(0.85, float(op["z_norm"])))
                    if op.get("scale") is not None:
                        t["scale"] = float(op["scale"])
        ext_cfg["trees"] = trees
        ext_cfg["_trees_user_modified"] = True
    elif k == "set_exterior_extras":
        extras = sorted({str(x).strip().lower() for x in (op.get("extras") or []) if str(x).strip()})
        ext = spec.setdefault("exterior", {})
        ext["extras"] = extras
        ext["hasPool"] = "pool" in extras
        ext_cfg = spec.setdefault("exterior_config", {})
        ext_cfg["extras"] = extras
        ai_syn = spec.setdefault("template_3d_context", {}).setdefault("ai_synthesis", {})
        if isinstance(ai_syn, dict):
            ai_syn["has_pool"] = "pool" in extras
    return spec


def describe_patch(spec: dict, patch: dict) -> list:
    """Readable Vietnamese lines, one per operation, using the names the design already has."""
    out = []
    cat = None
    ops_all = (patch or {}).get("operations") or []
    if len(ops_all) > 1:
        import copy
        spec = copy.deepcopy(spec)
    for op in ops_all:
        k = op.get("op")
        coll, it = _find(spec, op.get("target_id")) if op.get("target_id") else (None, None)
        if k in ("add_fixture", "swap_sku") or op.get("sku"):
            cat = cat or _catalog()
        name = lambda sku: (cat or {}).get(sku, {}).get("name", sku) if cat else sku  # noqa: E731
        if k == "add_fixture":
            out.append("Thêm “%s” tại tầng %s, vị trí (%d, %d)" % (name(op.get("sku")), op.get("storey_id"), op["pos_mm"][0], op["pos_mm"][1]))
        elif k == "remove_element":
            out.append("Xóa %s %s%s" % ("cửa" if coll == "openings" else "đồ", op.get("target_id"), " (%s)" % name(it.get("sku")) if it and it.get("sku") else ""))
        elif k == "move_element":
            if coll == "fixtures":
                p = it["pos_mm"]
                nx = op["pos_mm"][0] if op.get("pos_mm") else p[0] + (op.get("dx_mm") or 0)
                ny = op["pos_mm"][1] if op.get("pos_mm") else p[1] + (op.get("dy_mm") or 0)
                st_note = (" sang tầng %s" % op["storey_id"]) if op.get("storey_id") and op.get("storey_id") != it.get("storey_id") else ""
                sz_note = (", khôi phục kích thước gốc" if op.get("size_mm") == [] else (", kích thước %d×%d×%d cm" % tuple(round(float(v) / 10) for v in op["size_mm"]) if isinstance(op.get("size_mm"), list) and len(op["size_mm"]) == 3 else ""))
                out.append("Dời %s%s từ (%d, %d) sang (%d, %d)" % (op["target_id"], st_note, p[0], p[1], nx, ny) + ((", độ cao %d → %d mm" % ((p[2] if len(p) > 2 else 0), int(float(op["z_mm"])))) if op.get("z_mm") is not None else "") + sz_note + ((" và xoay thành %d°" % int(op["rot_deg"])) if op.get("rot_deg") is not None and int(op["rot_deg"]) != int(it.get("rot_deg") or 0) else ""))
            else:
                off = op["offset_mm"] if op.get("offset_mm") is not None else it["offset_mm"] + (op.get("dx_mm") or 0)
                out.append("Dời cửa %s dọc tường %s: %d → %d mm" % (op["target_id"], it["host_wall_id"], it["offset_mm"], off))
        elif k == "set_finish":
            coll_, it_ = _find(spec, op["target_id"])
            out.append("Màu hoàn thiện %s: %s → %s" % (op["target_id"], (it_ or {}).get("finish_hex") or "mặc định", str(op.get("hex") or "").upper() or "mặc định"))
        elif k == "set_palette":
            out.append("Màu %s: %s → %s" % (PALETTE_KEYS.get(op.get("key"), op.get("key")), (spec.get("palette") or {}).get(op.get("key"), "chưa đặt"), str(op.get("hex")).upper()))
        elif k == "swap_sku":
            out.append("Đổi %s: %s → %s" % (op["target_id"], name(it.get("sku")) if it else "?", name(op["new_sku"])))
        elif k == "set_storey_height":
            st = _storey(spec, op["storey_id"])
            out.append("Tầng %s: cao %s → %s mm" % (op["storey_id"], st["height_mm"] if st else "?", op["height_mm"]))
        elif k == "provide_lift":
            out.append("Đặt thang máy khách xếp chồng các tầng (tìm chỗ trống thật; không vừa thì báo, không đặt bừa)")
        elif k == "provide_reception":
            out.append("Đặt quầy lễ tân trong sảnh tầng 1 (tìm chỗ trống thật)")
        elif k == "set_part_material":
            out.append("Đổi vật liệu/màu bộ phận %s%s" % (op.get("part_id"), (" → " + str(op.get("hex"))) if op.get("hex") else ""))
        elif k == "update_opening_group":
            out.append("Cập nhật hệ %s" % ("cửa chính" if op.get("group") == "mainDoor" else "cửa sổ"))
        elif k == "set_balcony_railing":
            out.append("Cập nhật ban công / lan can")
        elif k == "set_roof_type":
            out.append("Đổi kiểu mái: %s" % op.get("roof_type"))
        elif k == "set_gate_style":
            out.append("Đổi kiểu cổng & hàng rào: %s" % op.get("gate_style"))
        elif k == "upsert_tree":
            out.append("Cập nhật cây xanh cảnh quan (%s)" % op.get("action"))
        elif k == "set_exterior_extras":
            out.append("Cập nhật chi tiết ngoại thất (%s)" % (", ".join(op.get("extras") or []) or "mặc định"))
        else:
            out.append("%s %s" % (k, json.dumps({a: b for a, b in op.items() if a != "op"}, ensure_ascii=False)[:160]))
        if len(ops_all) > 1:
            _step(spec, op)
    return out


def _gate_map(spec, backend: str = "auto"):
    """Run every regulation gate. In-process when shapely is importable; otherwise in the architecture environment (the same place `arch build`
    runs them), so a machine that only has the mechanical install still gets a real answer instead of 'chưa kiểm'."""
    import importlib.util
    if importlib.util.find_spec("shapely") is not None:
        from .arch_checks import run_all_arch_checks
        r = run_all_arch_checks(spec)
    else:
        from . import engine
        r = engine._run_in_sandbox(
            "from ai_architect_backend.arch.arch_checks import run_all_arch_checks\n"
            "_r = run_all_arch_checks(JOB['spec'])\n"
            "OUT = {'results': [{'gate': x['gate'], 'ok': bool(x['ok']), 'issues': list(x.get('issues') or [])} for x in _r['results']]}\n",
            {"spec": spec}, backend=backend)
    return {x["gate"]: {"ok": bool(x["ok"]), "issues": list(x.get("issues") or [])} for x in r["results"]}


def warnings_for(spec: dict, patch: dict) -> list:
    """Operations that are valid but easy to misread: the person must tick 'tôi hiểu' before applying. -> [{index, text}]"""
    out = []
    ops = (patch or {}).get("operations") or []
    openings = {o["id"]: o for o in spec.get("openings") or []}
    for i, op in enumerate(ops):
        o = openings.get((op or {}).get("target_id"))
        if o and (op.get("op") in ("move_element", "remove_element")) and "STAIR" in (str(o["id"]) + str(o.get("host_wall_id") or "")).upper():
            out.append({"index": i, "text": "%s là cửa của giếng thang: %s nó KHÔNG làm dời hay bỏ cầu thang." % (o["id"], "dời" if op.get("op") == "move_element" else "bỏ")})
    movers = [op for op in ops if (op or {}).get("op") in ("move_element", "remove_element")]
    if len(movers) >= 4:
        out.append({"index": -1, "text": "Câu này làm thay đổi %d phần tử cùng lúc — kiểm lại danh sách có đúng ý không." % len(movers)})
    return out


def preview(spec: dict, patch: dict, project_dir: str = "", quick: bool = False) -> dict:
    """Validate and dry-run: nothing is written. -> {ok, errors, changes, gates_before/after, new_failures, fixed, locked, provisions}."""
    soft = []
    errs = validate_patch(spec, patch, soft)
    out = {"ok": False, "errors": errs, "changes": [], "new_failures": [], "fixed": [], "locked": [], "provisions": {}, "warnings": []}
    if errs:
        return out
    out["warnings"] = warnings_for(spec, patch) + [{"text": "⚠ " + m} for m in soft]
    out["changes"] = describe_patch(spec, patch)
    if project_dir:
        from .flow_locks import locked_ops
        out["locked"] = locked_ops(project_dir, patch)
    if quick:                                                  # while editing: only "can it be done"; the gates are judged when the user saves
        out["ok"] = not out["locked"]
        out["gates"] = {"status": "chua_kiem", "reason": "kiểm cổng khi lưu"}
        return out
    from . import engine
    after = engine.apply_patch_with_geometry(spec, patch)        # same call the real revision makes: geometry-aware even without shapely in this process
    for key in ("lift_provision", "reception_provision"):
        if after.get(key) and after[key] != spec.get(key):
            out["provisions"][key] = after[key]
    try:
        before_g, after_g = _gate_map(spec), _gate_map(after)
    except ImportError as e:                                  # shapely etc. missing: say we could not judge instead of passing silently
        out["gates"] = {"status": "khong_kiem", "reason": str(e)}
        out["ok"] = not out["locked"]
        return out
    for g, a in after_g.items():
        b = before_g.get(g) or {"ok": True, "issues": []}
        new = [x for x in a["issues"] if x not in b["issues"]]
        if (b["ok"] and not a["ok"]) or (not a["ok"] and new):
            out["new_failures"].append({"gate": g, "issues": new[:5]})
        elif not b["ok"] and a["ok"]:
            out["fixed"].append(g)
    out["gates"] = {"status": "da_kiem", "before_passed": sum(v["ok"] for v in before_g.values()), "after_passed": sum(v["ok"] for v in after_g.values()), "total": len(after_g),
                      "already_failing": sorted(g for g, v in before_g.items() if not v["ok"])}
    out["ok"] = not out["locked"]
    for prov in out["provisions"].values():
        if prov.get("status") == "khong_vua":
            out["ok"] = False
            out["errors"].append({"index": -1, "op": "provide", "error": prov.get("why") or "không đủ chỗ"})
    return out


def next_rev(project_dir: str) -> str:
    d = os.path.join(project_dir, "revisions")
    nums = [int(m.group(1)) for n in (os.listdir(d) if os.path.isdir(d) else []) for m in [re.fullmatch(r"rev(\d+)", n)] if m]
    return "rev%d" % (max(nums or [0]) + 1)


_HELD = set()


class project_lock:
    """One writer at a time per project (a second person pressing "create revision" while the first is still building would otherwise make two revisions from the same base,
    one silently overwriting the other's intent). Not waiting: the second person is told at once. Re-entrant inside one process; works across server processes (flock)."""

    def __init__(self, project_dir: str, what: str = "tạo bản mới"):
        self.path = os.path.join(project_dir, "drafts", ".lock")
        self.what = what
        self.fd = None

    def __enter__(self):
        key = os.path.abspath(self.path)
        if key in _HELD:
            return self
        import fcntl
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = open(self.path, "a+")
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fd.close()
            self.fd = None
            raise ValueError("đang có người khác %s cho dự án này (dựng hồ sơ mất khoảng nửa phút); đợi xong rồi tải lại trang" % self.what)
        _HELD.add(key)
        return self

    def __exit__(self, *a):
        if self.fd is not None:
            _HELD.discard(os.path.abspath(self.path))
            self.fd.close()
            self.fd = None


def is_busy(project_dir: str) -> bool:
    try:
        with project_lock(project_dir):
            return False
    except ValueError:
        return True


def commit(project_dir: str, from_rev: str, patch: dict, build: bool = True, backend: str = "auto", ack_warnings: bool = False, by: str = "", request: str = "", progress_cb=None, progress_file: str = None) -> dict:
    """Re-validate against the CURRENT spec, then create the next revision (engine.patch_and_diff: locks, cost diff, revision log) and optionally rebuild."""
    with project_lock(project_dir):
        latest = "rev%d" % (int(next_rev(project_dir)[3:]) - 1)
        if from_rev != latest and os.path.isdir(os.path.join(project_dir, "revisions", latest)):
            raise ValueError("%s không còn là bản mới nhất (đã có %s, có thể do người khác vừa tạo): tải lại trang rồi sửa trên %s" % (from_rev, latest, latest))
        return _commit_locked(project_dir, from_rev, patch, build, backend, ack_warnings, by, request, progress_cb=progress_cb, progress_file=progress_file)


def _commit_locked(project_dir, from_rev, patch, build, backend, ack_warnings, by, request, progress_cb=None, progress_file=None):
    from . import engine
    if callable(progress_cb):
        progress_cb("validate", 10, "Đang kiểm tra lại các thao tác…")
    spec, _ = engine.load_spec(project_dir, from_rev)
    errs = validate_patch(spec, patch)
    if errs:
        raise ValueError("; ".join("#%d %s: %s" % (e["index"] + 1, e["op"], e["error"]) for e in errs))
    warns = warnings_for(spec, patch)
    if warns and not ack_warnings:
        raise ValueError("cần xác nhận cảnh báo trước: " + "; ".join(w["text"] for w in warns))
    if str(by or "").strip():                                  # WHO/WHY go into the revision log (practice_learning.record_revision reads patch.meta)
        patch = dict(patch, meta=dict((patch or {}).get("meta") or {}, requested_by=str(by).strip()[:120], reason=str(request or "sửa bằng lời").strip()[:500], source="other"))
    to_rev = next_rev(project_dir)
    if callable(progress_cb):
        progress_cb("patch", 25, f"Đang tạo bản {to_rev} và tính chênh lệch chi phí…")
    diff = engine.patch_and_diff(project_dir, from_rev, to_rev, patch, backend=backend)
    res = {"rev": to_rev, "from": from_rev, "diff_file": diff.get("diff_file"), "cost_delta": {k: diff.get(k) for k in ("delta_known_subtotal_vnd", "delta_vnd") if k in diff}}
    if build:
        built = engine.build_full_bim_package(project_dir, rev=to_rev, backend=backend, progress_cb=progress_cb, progress_file=progress_file)
        res["build_ok"] = bool((built.get("checks") or {}).get("all_ok"))
    return res


def mutate_spec_for_ai_architect(
    project_dir: str,
    rev: str,
    operations: list,
    *,
    create_revision: bool = False,
    ack_warnings: bool = True,
    rebuild_fast_glb: bool = True,
    by: str = "",
) -> dict:
    """Apply validated operations for `ai_architect` (respecting `flow_locks`), recompute cost + standalone GLB."""
    from . import aa_glb_standalone, aa_template_3d, engine
    from .cost_vn import estimate_project_cost
    from .flow_locks import locked_ops
    from .qto_engine import compute_project_qto
    from .spec_schema import apply_spec_patch

    patch = {"operations": list(operations or [])}
    with project_lock(project_dir):
        spec, spath = engine.load_spec(project_dir, rev)
        errs = validate_patch(spec, patch)
        if errs:
            raise ValueError("; ".join("#%d %s: %s" % (e["index"] + 1, e["op"], e["error"]) for e in errs))
        locked = locked_ops(project_dir, patch)
        if locked:
            locked_names = [", ".join(x.get("ids") or []) or str(x.get("id") or "") for x in locked]
            raise ValueError("Phần tử đang bị khóa không cho sửa: " + "; ".join(locked_names))
        warns = warnings_for(spec, patch)
        if warns and not ack_warnings:
            raise ValueError("cần xác nhận cảnh báo trước: " + "; ".join(w["text"] for w in warns))

        changes = describe_patch(spec, patch)
        if create_revision:
            to_rev = next_rev(project_dir)
            diff = engine.patch_and_diff(project_dir, rev, to_rev, patch)
            target_rev = to_rev
            updated_spec, target_spath = engine.load_spec(project_dir, target_rev)
            updated_spec = aa_template_3d.refresh_spec_blueprint_3d(updated_spec)
            with open(target_spath, "w", encoding="utf-8") as f:
                json.dump(updated_spec, f, ensure_ascii=False, indent=2)
        else:
            target_rev = rev
            updated_spec = apply_spec_patch(spec, patch)
            # Re-run deterministic engineering/MEP passes after structural/opening/fixture patch
            updated_spec = engine.propagate_spec(updated_spec)
            updated_spec = aa_template_3d.refresh_spec_blueprint_3d(updated_spec)
            target_spath = spath
            with open(target_spath, "w", encoding="utf-8") as f:
                json.dump(updated_spec, f, ensure_ascii=False, indent=2)
            diff = {"rev": target_rev}

        rdir = os.path.dirname(os.path.abspath(target_spath))
        qto = compute_project_qto(updated_spec)
        est = estimate_project_cost(updated_spec, qto)
        cost_dir = os.path.join(rdir, "cost")
        os.makedirs(cost_dir, exist_ok=True)
        with open(os.path.join(cost_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(qto.get("areas") or {}, f, ensure_ascii=False, indent=2)
        with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as f:
            json.dump(est, f, ensure_ascii=False, indent=2)

        glb_info = None
        if rebuild_fast_glb:
            aa_dir = os.path.join(rdir, "ai_architect")
            os.makedirs(aa_dir, exist_ok=True)
            glb_info = aa_glb_standalone.export_fast_standalone_glb(
                updated_spec, os.path.join(aa_dir, "building_standalone.glb")
            )
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, target_rev)
        except Exception:
            pass

        return {
            "ok": True,
            "rev": target_rev,
            "createdRevision": create_revision,
            "diffSummary": changes,
            "diff": diff,
            "glb": glb_info,
        }
