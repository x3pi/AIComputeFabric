"""Cross-output consistency: every deliverable (IFC, Blender 3D model / renders, 2D plans) must show the SAME
built geometry as the single geometry source (stair_studio.stair_solid_boxes_mm / stair_plan_parts for stairs,
seating.world_chairs for dining chairs).

Pure module: `expected_inventory` and `compare_inventory` need no geometry stack; `ifc_inventory` imports
ifcopenshell lazily and `svg_inventory` reads the plan SVGs as text. The Blender side writes its own inventory
(blender_arch.write_model_inventory) measured from the scene meshes.

Inventory shape: {"stairs": {stair_id: {"treads": n, "landings": n, "bbox_mm": [x0, y0, x1, y1]}},
                  "chairs": {fixture_id: n}}  (a section an output does not carry is simply absent)."""
import json
import os
import re


def expected_inventory(spec: dict, cat_items: dict) -> dict:
    from .seating import world_chairs
    from .stair_studio import stair_plan_parts
    W = float((spec.get("site") or {}).get("width_mm") or 0) or None
    stairs = {}
    for st in spec.get("stairs") or []:
        if not st.get("rect_mm"):
            continue
        pp = stair_plan_parts(st, W)
        rects = pp["treads"] + pp["landings"]
        stairs[st["id"]] = {"treads": len(pp["treads"]), "landings": len(pp["landings"]),
                            "bbox_mm": [min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)]}
    chairs = {}
    for fx in spec.get("fixtures") or []:
        item = cat_items.get(fx.get("sku")) or {}
        if item.get("seating"):
            n = len(world_chairs(fx, item))
            if n:
                chairs[fx["id"]] = n
    return {"stairs": stairs, "chairs": chairs}


def compare_inventory(expected: dict, actual: dict, source: str, tol_mm: float = 30.0) -> list:
    """Issues (Vietnamese) where `actual` (one output) differs from the geometry source. Sections the output does
    not carry are skipped; an element missing from a carried section is an issue."""
    out = []
    if "stairs" in actual:
        for sid, e in expected["stairs"].items():
            a = actual["stairs"].get(sid)
            if a is None:
                out.append(f"[{source}] thiếu cầu thang {sid}")
                continue
            for k in ("treads", "landings"):
                if k in a and int(a[k]) != int(e[k]):
                    out.append(f"[{source}] {sid}: {k} = {a[k]}, hình học dựng = {e[k]}")
            if "body_items" in a and int(a["body_items"]) != int(e["treads"]) + int(e["landings"]):
                out.append(f"[{source}] {sid}: thân hình học có {a['body_items']} khối, hình học dựng = {int(e['treads']) + int(e['landings'])} (bậc + chiếu nghỉ)")
            if a.get("bbox_mm"):
                dev = max(abs(float(x) - float(y)) for x, y in zip(a["bbox_mm"], e["bbox_mm"]))
                if dev > tol_mm:
                    out.append(f"[{source}] {sid}: khung bậc+chiếu nghỉ lệch {dev:.0f} mm so với hình học dựng (dung sai {tol_mm:.0f})")
    if "chairs" in actual:
        for fid, n in expected["chairs"].items():
            a = int(actual["chairs"].get(fid, 0))
            if a != n:
                out.append(f"[{source}] bộ bàn {fid}: {a} ghế, thiết kế {n} ghế")
        for fid in set(actual["chairs"]) - set(expected["chairs"]):
            out.append(f"[{source}] {fid}: có {actual['chairs'][fid]} ghế nhưng thiết kế không có")
    return out


def ifc_inventory(ifc_path: str) -> dict:
    """Stairs: number of body items split into tread blocks / landing slabs (tagged in Pset_CadFabricArch) and the
    plan bbox of the body; chairs: IfcFurniture named `{fixture}_CH{i}`."""
    import ifcopenshell
    import ifcopenshell.geom
    f = ifcopenshell.open(ifc_path)
    st_set = ifcopenshell.geom.settings()
    st_set.set("use-world-coords", True)
    stairs = {}
    for e in f.by_type("IfcStairFlight"):
        props = {}
        for rel in e.IsDefinedBy or []:
            pd = getattr(rel, "RelatingPropertyDefinition", None)
            if pd and pd.is_a("IfcPropertySet") and pd.Name == "Pset_CadFabricArch":
                props = {p.Name: getattr(p.NominalValue, "wrappedValue", None) for p in pd.HasProperties}
        sh = ifcopenshell.geom.create_shape(st_set, e)
        v = sh.geometry.verts
        xs, ys = v[0::3], v[1::3]
        stairs[e.Name] = {"treads": int(props.get("TreadBlocks", -1)), "landings": int(props.get("LandingSlabs", -1)),
                          "bbox_mm": [min(xs) * 1000.0, min(ys) * 1000.0, max(xs) * 1000.0, max(ys) * 1000.0]}
        body = [r for r in (e.Representation.Representations if e.Representation else []) if r.RepresentationIdentifier == "Body"]
        stairs[e.Name]["body_items"] = sum(len(r.Items) for r in body)
        if stairs[e.Name]["treads"] < 0:
            stairs[e.Name].pop("treads")
            stairs[e.Name].pop("landings")
    chairs = {}
    for e in f.by_type("IfcFurniture"):
        m = re.match(r"^(.+)_CH\d+$", e.Name or "")
        if m:
            chairs[m.group(1)] = chairs.get(m.group(1), 0) + 1
    return {"stairs": stairs, "chairs": chairs}


def svg_inventory(svg_paths: list) -> dict:
    """Stairs drawn on the plan SVGs: inside each `<g data-element-id="STAIR-..." data-ifc-class="IfcStairFlight">`
    count `stair-tread` and `stair-landing` rects (the departure storey's drawing: first seen)."""
    stairs = {}
    for p in svg_paths or []:
        if not str(p).endswith(".svg") or not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8") as fh:
            txt = fh.read()
        for g in re.finditer(r'<g data-guid="[^"]*" data-element-id="([^"]+)" data-ifc-class="IfcStairFlight">(.*?)</g>', txt, re.S):
            sid, body = g.group(1), g.group(2)
            if sid not in stairs:
                stairs[sid] = {"treads": body.count("stair-tread"), "landings": body.count("stair-landing")}
    return {"stairs": stairs}


def svg_compare(expected: dict, inv: dict) -> list:
    """Plan SVGs: tread / landing counts only (the plan is drawn at sheet scale)."""
    exp = {"stairs": {k: {"treads": v["treads"], "landings": v["landings"]} for k, v in expected["stairs"].items()}}
    return compare_inventory(exp, {"stairs": inv["stairs"]}, "bản vẽ 2D (SVG)")


def write_json(path: str, data: dict) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path

