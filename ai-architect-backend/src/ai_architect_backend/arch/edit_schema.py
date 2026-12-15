"""What can be changed on a detail, as data (arch_libraries/catalog/editable_attributes.json; the office folder may override).
Two kinds of change: swap the OBJECT for another catalogue object, or change an ATTRIBUTE of the same object. The editor draws its panel from
`describe()`, and `attribute_patch()` turns an attribute edit into the same patch operations the chat and the drag-drop use, so nothing is special-cased in code."""
from __future__ import annotations

import json
import os
import re

from . import lib_store

FILE = "editable_attributes.json"
KNOWN_OPS = ("move_element", "set_finish")
KNOWN_TARGETS = ("pos_mm.0", "pos_mm.1", "rot_deg", "offset_mm", "finish_hex", "z_rel_mm")


def load(company_dir=None) -> dict:
    with open(os.path.join(lib_store._base_dir(), "catalog", FILE), encoding="utf-8") as f:
        base = json.load(f)
    od = lib_store.office_dir(company_dir)
    p = os.path.join(od, FILE) if od else ""
    if p and os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                over = json.load(f)
        except (OSError, ValueError):
            over = {}
        for sec in ("attributes", "by_category", "by_sku"):
            base[sec] = {**(base.get(sec) or {}), **(over.get(sec) or {})}
    return base


def rule_for(schema: dict, category: str, sku: str = "") -> dict:
    by_sku = (schema.get("by_sku") or {}).get(sku)
    cat = (schema.get("by_category") or {})
    return by_sku or cat.get(category) or cat.get("_default") or {"object": [], "attributes": []}


def _value(item: dict, target: str, base_z_mm: float = 0.0):
    if target == "z_rel_mm":                                   # height above the floor of its storey (pos_mm[2] is absolute)
        p = item.get("pos_mm") or []
        return (float(p[2]) if len(p) > 2 else 0.0) - float(base_z_mm)
    if target.startswith("pos_mm."):
        p = item.get("pos_mm") or []
        i = int(target.split(".")[1])
        return p[i] if len(p) > i else None
    return item.get(target)


def describe(item: dict, category: str, schema: dict = None, base_z_mm: float = 0.0) -> dict:
    """The panel for one detail (a fixture or an opening dict): {object: [modes], attributes: [{id,label_vi,unit,step,min,max,value,help_vi}]}.
    Values are in the attribute's unit (cm for lengths)."""
    schema = schema or load()
    rule = rule_for(schema, category, item.get("sku") or "")
    modes = schema["change_kinds"]["object"]["modes"]
    objs = [{"id": m, "label_vi": modes[m]["label_vi"], "help_vi": modes[m].get("help_vi", "")} for m in rule.get("object") or []
            if m in modes and modes[m].get("implemented")]
    attrs = []
    for a in rule.get("attributes") or []:
        d = (schema.get("attributes") or {}).get(a)
        if not d or not d.get("implemented"):
            continue
        raw = _value(item, d["target"], base_z_mm)
        if d.get("type") == "color":                      # a colour is always offered; "" = the default colour of the category
            attrs.append({"id": a, "label_vi": d["label_vi"], "type": "color", "unit": "", "help_vi": d.get("help_vi", ""), "value": str(raw or "")})
            continue
        if raw is None:
            continue
        k = float(d.get("mm_per_unit") or 1)
        row = {"id": a, "label_vi": d["label_vi"], "unit": d.get("unit", ""), "step": d.get("step", 1), "min": d.get("min"), "max": d.get("max"),
               "help_vi": d.get("help_vi", ""), "value": round(float(raw) / k, 2) if k != 1 else int(round(float(raw)))}
        if d.get("min") is not None and float(raw) / k < float(d["min"]):
            row["warn_vi"] = "Dữ liệu đang đặt món thấp hơn sàn tầng (%.0f %s): sửa lại về 0 hoặc cao hơn" % (float(raw) / k, d.get("unit", ""))
        attrs.append(row)
    return {"object": objs, "attributes": attrs}


def attribute_patch(spec: dict, target_id: str, changes: dict, schema: dict = None) -> dict:
    """{attribute_id: value-in-its-unit} -> a patch. Raises ValueError when the attribute is not allowed for this detail (that is the standard's job)."""
    from . import chat_edit
    schema = schema or load()
    coll, it = chat_edit._find(spec, target_id)
    if it is None or coll not in chat_edit.MOVABLE:
        raise ValueError("không tìm thấy chi tiết '%s'" % target_id)
    cat = (chat_edit._catalog().get(it.get("sku")) or {}).get("category") or ""
    rule = rule_for(schema, cat, it.get("sku") or "")
    op = {"op": "move_element", "target_id": target_id}
    pos = list((it.get("pos_mm") or [0, 0])[:2])
    pos_touched = False
    if not isinstance(changes, dict) or not changes:
        raise ValueError("chưa có thuộc tính nào để đổi")
    extra = []
    for aid, val in changes.items():
        d = (schema.get("attributes") or {}).get(aid)
        if aid not in (rule.get("attributes") or []) or not d or not d.get("implemented"):
            raise ValueError("chi tiết này không cho đổi thuộc tính “%s”" % (d or {}).get("label_vi", aid))
        if d.get("type") == "color":
            if coll != "fixtures":
                raise ValueError("chi tiết này không có màu riêng")
            v = str(val or "").strip()
            if v and not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
                raise ValueError("màu phải ở dạng #RRGGBB, ví dụ #F5EEDF")
            extra.append({"op": d["op"], "target_id": target_id, "hex": v.upper()})
            continue
        try:
            v = float(val)
        except (TypeError, ValueError):
            raise ValueError("giá trị của “%s” phải là số" % d["label_vi"])
        if d.get("wrap"):
            w = float(d["wrap"])
            v = ((v + w / 2) % w) - w / 2
        if d.get("min") is not None and v < float(d["min"]) or d.get("max") is not None and v > float(d["max"]):
            raise ValueError("“%s” phải trong khoảng %s đến %s" % (d["label_vi"], d.get("min"), d.get("max")))
        mm = v * float(d.get("mm_per_unit") or 1)
        t = d["target"]
        if t == "z_rel_mm":
            if coll != "fixtures":
                raise ValueError("chỉ đồ nội thất mới có độ cao riêng")
            op["z_mm"] = int(round(mm + chat_edit._storey_base(spec, it.get("storey_id"))))
        elif t.startswith("pos_mm."):
            pos[int(t.split(".")[1])] = int(round(mm))
            pos_touched = True
        else:
            op[t] = int(round(mm))
    if pos_touched:
        op["pos_mm"] = pos
    ops = ([op] if len(op) > 2 else []) + extra
    return {"operations": ops, "note": "Đổi thuộc tính: " + ", ".join(sorted(changes))}


def validate(schema: dict = None, catalog: dict = None) -> list:
    """Problems in the standard itself (empty = consistent with the code and the catalogue). Used by the tests and by the loader's callers."""
    from . import chat_edit
    schema = schema or load()
    catalog = catalog if catalog is not None else chat_edit._catalog()
    errs = []
    modes = schema["change_kinds"]["object"]["modes"]
    for aid, d in (schema.get("attributes") or {}).items():
        if d.get("implemented") and (d.get("op") not in KNOWN_OPS or d.get("target") not in KNOWN_TARGETS):
            errs.append("thuộc tính %s: op/target chưa được mã hỗ trợ" % aid)
        if d.get("op") and d["op"] not in chat_edit.OPS:
            errs.append("thuộc tính %s: thao tác %s không có trong chat_edit.OPS" % (aid, d["op"]))
    for scope, table in (("category", schema.get("by_category") or {}), ("sku", schema.get("by_sku") or {})):
        for k, r in table.items():
            if scope == "category" and k != "_default" and not any(v.get("category") == k for v in catalog.values()):
                errs.append("loại %s không có chi tiết nào trong danh mục" % k)
            if scope == "sku" and k not in catalog:
                errs.append("mã %s không có trong danh mục" % k)
            errs += ["%s %s: kiểu đổi đối tượng %s không có" % (scope, k, m) for m in r.get("object") or [] if m not in modes]
            errs += ["%s %s: thuộc tính %s không có" % (scope, k, a) for a in r.get("attributes") or [] if a not in (schema.get("attributes") or {})]
            errs += ["%s %s: %s chưa hoàn thiện nhưng đang được dùng" % (scope, k, m) for m in r.get("object") or [] if m in modes and not modes[m].get("implemented")]
    return errs
