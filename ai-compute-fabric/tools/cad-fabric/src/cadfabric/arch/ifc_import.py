"""Import an external IFC model into a cadfabric revision.

Reads storeys, walls, columns, beams, slabs, footings, spaces, doors and windows from the IFC (geometry in world coordinates), builds a
design_spec.json in the project's own schema, keeps the original file as build/design.ifc and writes build/ifc_import_report.json that
says what was read, what was inferred and what was left out. Every imported element has status IMPORTED: nothing is "verified".

Inference is data-driven (arch_libraries/norms_materials/ifc_import_rules.json). What is NOT recovered: stairs, railings, MEP runs, facade
elements, materials/assemblies (walls get a generic assembly), site boundary (taken from the building footprint and marked ASSUMED).
Coordinates: model mm = IFC units converted with the file's own length unit; model axes = IFC world axes.
"""
import datetime
import hashlib
import json
import math
import os
import re
import shutil

import numpy as np


def _slug(s, fallback):
    s = re.sub(r"[^\w.-]+", "-", str(s or "")).strip("-")
    return s[:40] or fallback


def _unit_scale_to_mm(f):
    import ifcopenshell.util.unit as U
    return float(U.calculate_unit_scale(f)) * 1000.0


def _true_north_deg(f):
    """Angle so that model +Y points to bearing n (cadfabric convention) from IfcGeometricRepresentationContext.TrueNorth, else 0."""
    for c in f.by_type("IfcGeometricRepresentationContext"):
        tn = getattr(c, "TrueNorth", None)
        if tn is not None:
            r = list(tn.DirectionRatios)
            if len(r) >= 2 and (abs(r[0]) > 1e-9 or abs(r[1]) > 1e-9):
                # true north vector (x,y) in model axes; model +Y bearing = -(angle of north measured from +Y toward +X)
                return round((-math.degrees(math.atan2(r[0], r[1]))) % 360.0, 2)
    return 0.0


def _latlon(f):
    def dms(v):
        if not v:
            return None
        v = list(v)
        sign = -1 if any(x < 0 for x in v) else 1
        return sign * (abs(v[0]) + (abs(v[1]) if len(v) > 1 else 0) / 60 + (abs(v[2]) if len(v) > 2 else 0) / 3600 + (abs(v[3]) if len(v) > 3 else 0) / 3.6e9)
    for s in f.by_type("IfcSite"):
        la, lo = dms(s.RefLatitude), dms(s.RefLongitude)
        if la is not None and lo is not None:
            return round(la, 5), round(lo, 5)
    return None, None


def _oriented(verts_xy):
    """PCA frame of a horizontal footprint -> (centre, u(major), v(minor), len_major, len_minor)."""
    c = verts_xy.mean(0)
    q = verts_xy - c
    w, V = np.linalg.eigh(np.cov(q.T)) if len(q) > 2 else (np.array([0, 1]), np.eye(2))
    u = V[:, 1]; v = V[:, 0]
    a = q @ u; b = q @ v
    return c, u, v, float(a.max() - a.min()), float(b.max() - b.min()), float((a.max() + a.min()) / 2), float((b.max() + b.min()) / 2)


def run(ifc_path: str, rules: dict, project_name: str = None):
    """-> (design_spec dict, report dict). Pure read; writes nothing."""
    import ifcopenshell
    from .clash3d import _meshes
    f = ifcopenshell.open(ifc_path)
    k = _unit_scale_to_mm(f)
    wanted = {c for cl in rules["classes"].values() for c in cl}
    meshes, _ = _meshes(ifc_path, wanted)      # world coordinates already in mm (IFC length unit is converted by ifcopenshell to metres, then x1000)
    # --- storeys
    st_ifc = sorted(f.by_type("IfcBuildingStorey"), key=lambda s: float(s.Elevation or 0.0))
    warnings = []
    if not st_ifc:
        raise ValueError("IFC không có IfcBuildingStorey: không phân được tầng")
    elev = [float(s.Elevation or 0.0) * k for s in st_ifc]
    storeys, sid_of = [], {}
    for i, s in enumerate(st_ifc):
        sid = "F%d" % (i + 1)
        low = str(s.Name or "").lower()
        is_roof = any(w in low for w in rules["roof_name_keywords"])
        nxt = elev[i + 1] if i + 1 < len(st_ifc) else None
        h = (nxt - elev[i]) if nxt is not None else None
        d = {"id": "ROOF" if is_roof else sid, "name": s.Name or sid, "height_mm": int(round(h)) if h else int(rules["default_storey_height_mm"]),
             "elevation_mm": int(round(elev[i])), "ifc_guid": s.GlobalId}
        if is_roof:
            d["is_roof"] = True
        if h is None:
            warnings.append("tầng trên cùng '%s': không có tầng kế để tính chiều cao, dùng mặc định %d mm" % (s.Name, rules["default_storey_height_mm"]))
        storeys.append(d); sid_of[s.GlobalId] = d["id"]
    elems_storey = {}
    for rel in f.by_type("IfcRelContainedInSpatialStructure"):
        if rel.RelatingStructure.is_a("IfcBuildingStorey"):
            for e in rel.RelatedElements:
                elems_storey[e.GlobalId] = sid_of[rel.RelatingStructure.GlobalId]
    for rel in f.by_type("IfcRelAggregates"):
        if rel.RelatingObject.is_a("IfcBuildingStorey"):
            for e in rel.RelatedObjects:
                elems_storey[e.GlobalId] = sid_of[rel.RelatingObject.GlobalId]

    def storey_of(g, m):
        if g in elems_storey:
            return elems_storey[g]
        zc = (m["min"][2] + m["max"][2]) / 2
        i = max(j for j in range(len(elev)) if elev[j] <= zc + 1) if any(e <= zc + 1 for e in elev) else 0
        return storeys[i]["id"]

    def cls_of(m):
        for kind, cl in rules["classes"].items():
            if m["cls"] in cl:
                return kind

    byk = {}
    for g, m in meshes.items():
        byk.setdefault(cls_of(m), []).append((g, m))
    allv = np.vstack([m["verts"] for m in meshes.values()]) if meshes else np.zeros((0, 3))
    if not len(allv):
        raise ValueError("IFC không có cấu kiện nào đọc được hình học")
    bx0, by0 = allv[:, 0].min(), allv[:, 1].min()
    bx1, by1 = allv[:, 0].max(), allv[:, 1].max()
    hull = np.vstack([m["verts"] for k_ in ("slab", "wall") for _g, m in byk.get(k_, [])] or [allv])      # perimeter = slabs+walls, not columns/planters that stick out
    hx0, hy0, hx1, hy1 = hull[:, 0].min(), hull[:, 1].min(), hull[:, 0].max(), hull[:, 1].max()
    ox, oy = bx0, by0                       # model origin = lower-left corner of the footprint (keeps the spec in positive coordinates)
    used, spec_ids = set(), {}

    def uid(prefix, name, g):
        base = "%s-%s" % (prefix, _slug(name, g[:6]))
        n, i = base, 2
        while n in used:
            n = "%s_%d" % (base, i); i += 1
        used.add(n); spec_ids[g] = n
        return n
    R = lambda x: int(round(x))
    walls, columns, beams, slabs, spaces, footings, openings = [], [], [], [], [], [], []
    tol = rules["perimeter_tol_mm"]
    # --- walls
    space_boxes = {}
    for g, m in byk.get("space", []):
        space_boxes.setdefault(storey_of(g, m), []).append((m["min"][0], m["min"][1], m["max"][0], m["max"][1]))
    probe = float(rules.get("space_probe_mm", 150))

    def side_outside_spaces(sid, mid, u, v, T):
        boxes = space_boxes.get(sid)
        if not boxes:
            return None
        out = 0
        for sgn in (1, -1):
            q = mid + v * sgn * (T / 2 + probe)
            if not any(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for x0, y0, x1, y1 in boxes):
                out += 1
        return out >= 1
    wall_geo = {}
    short_walls = []
    for g, m in byk.get("wall", []):
        xy = m["verts"][:, :2]
        c, u, v, L, T, mu, mv = _oriented(xy)
        if L < rules["min_wall_length_mm"]:
            short_walls.append(g)
            continue
        mid = c + u * mu + v * mv
        a = mid - u * L / 2; b = mid + u * L / 2
        ext = None
        try:
            import ifcopenshell.util.element as UE
            for ps in UE.get_psets(f.by_guid(g)).values():
                if "IsExternal" in ps:
                    ext = bool(ps["IsExternal"])
        except Exception:  # noqa: BLE001
            pass
        near = lambda p, q, r: abs(p - r) < tol and abs(q - r) < tol
        perim = bool(near(a[0], b[0], hx0) or near(a[0], b[0], hx1) or near(a[1], b[1], hy0) or near(a[1], b[1], hy1))      # both ends on the same hull side
        sid_ = storey_of(g, m)
        if ext is None and rules.get("exterior_method", "perimeter") == "spaces_then_perimeter":
            so = side_outside_spaces(sid_, mid, u, v, T)
            if so is not None:
                ext = so
        if ext is None:
            ext = perim
        wid = uid("W", m["name"], g)
        w = {"id": wid, "storey_id": storey_of(g, m), "start_mm": [R(a[0] - ox), R(a[1] - oy)], "end_mm": [R(b[0] - ox), R(b[1] - oy)], "thickness_mm": R(T),
             "assembly_id": "WALL_EXT_200" if ext else "WALL_INT_100", "is_exterior": ext, "status": rules["status"], "ifc_guid": g, "height_mm": R(m["max"][2] - m["min"][2])}
        walls.append(w); wall_geo[g] = (a, u, L, m)
    # --- columns
    for g, m in byk.get("column", []):
        cx, cy = (m["min"][0] + m["max"][0]) / 2, (m["min"][1] + m["max"][1]) / 2
        columns.append({"id": uid("C", m["name"], g), "storey_id": storey_of(g, m), "center_mm": [R(cx - ox), R(cy - oy)],
                        "size_mm": [R(m["max"][0] - m["min"][0]), R(m["max"][1] - m["min"][1])], "status": rules["status"], "ifc_guid": g})
    # --- beams
    for g, m in byk.get("beam", []):
        c, u, v, L, T, mu, mv = _oriented(m["verts"][:, :2])
        mid = c + u * mu + v * mv
        a = mid - u * L / 2; b = mid + u * L / 2
        beams.append({"id": uid("BM", m["name"], g), "storey_id": storey_of(g, m), "start_mm": [R(a[0] - ox), R(a[1] - oy)], "end_mm": [R(b[0] - ox), R(b[1] - oy)],
                      "size_mm": [R(T), R(m["max"][2] - m["min"][2])], "status": rules["status"], "ifc_guid": g})
    # --- slabs / footings / spaces (axis-aligned bbox -> rect)
    for g, m in byk.get("slab", []):
        sl = {"id": uid("SLAB", m["name"], g), "storey_id": storey_of(g, m), "rect_mm": [R(m["min"][0] - ox), R(m["min"][1] - oy), R(m["max"][0] - m["min"][0]), R(m["max"][1] - m["min"][1])],
              "thickness_mm": R(m["max"][2] - m["min"][2]), "elevated": bool(m["min"][2] > elev[0] + 100), "status": rules["status"], "ifc_guid": g}
        slabs.append(sl)
    for g, m in byk.get("footing", []):
        footings.append({"id": uid("FTG", m["name"], g), "storey_id": storey_of(g, m), "rect_mm": [R(m["min"][0] - ox), R(m["min"][1] - oy), R(m["max"][0] - m["min"][0]), R(m["max"][1] - m["min"][1])],
                         "thickness_mm": R(m["max"][2] - m["min"][2]), "top_z_mm": R(m["max"][2]), "status": rules["status"], "ifc_guid": g})
    for g, m in byk.get("space", []):
        spaces.append({"id": uid("SP", m["name"], g), "storey_id": storey_of(g, m), "name": m["name"] or "Không gian", "kind": "imported",
                       "rect_mm": [R(m["min"][0] - ox), R(m["min"][1] - oy), R(m["max"][0] - m["min"][0]), R(m["max"][1] - m["min"][1])], "status": rules["status"], "ifc_guid": g})
    # --- openings: host wall through IfcRelVoidsElement/IfcRelFillsElement; position along the wall by the opening's own geometry
    host_of_opening = {}
    fills = {r.RelatedBuildingElement.GlobalId: r.RelatingOpeningElement for r in f.by_type("IfcRelFillsElement") if False}
    for rf in f.by_type("IfcRelFillsElement"):
        op = rf.RelatingOpeningElement
        for rv in f.by_type("IfcRelVoidsElement"):
            if rv.RelatedOpeningElement == op:
                host_of_opening[rf.RelatedBuildingElement.GlobalId] = rv.RelatingBuildingElement.GlobalId
    skipped_open = 0
    for kind in ("door", "window"):
        for g, m in byk.get(kind, []):
            hg = host_of_opening.get(g)
            if hg not in wall_geo:
                skipped_open += 1; continue
            a, u, L, wm = wall_geo[hg]
            pts = m["verts"][:, :2]
            t = (pts - a) @ u
            width = float(t.max() - t.min()); off = float(t.min())
            sill = float(m["min"][2] - elev[[s["id"] for s in storeys].index(walls[[w["ifc_guid"] for w in walls].index(hg)]["storey_id"])])
            openings.append({"id": uid("D" if kind == "door" else "WIN", m["name"], g), "storey_id": walls[[w["ifc_guid"] for w in walls].index(hg)]["storey_id"],
                             "host_wall_id": spec_ids[hg], "kind": kind, "sku": "IMPORTED", "offset_mm": R(off), "width_mm": R(width), "height_mm": R(m["max"][2] - m["min"][2]),
                             "sill_mm": R(max(sill, 0)), "status": rules["status"], "ifc_guid": g})
    if skipped_open:
        warnings.append("%d cửa/cửa đi không gán được vào tường (thiếu quan hệ Voids/Fills hoặc tường bị loại): bỏ qua" % skipped_open)
    lat, lon = _latlon(f)
    n = _true_north_deg(f)
    site = {"name": "Khu đất suy ra từ khối công trình (IFC nhập)", "width_mm": R(bx1 - bx0 + 2 * rules["site_margin_mm"]), "depth_mm": R(by1 - by0 + 2 * rules["site_margin_mm"]),
            "front_setback_mm": 0, "rear_setback_mm": 0, "north_angle_deg": n, "status": "ASSUMED"}
    if lat is not None:
        site["latitude_deg"], site["longitude_deg"] = lat, lon
        site["location_source"] = "IFC (IfcSite.RefLatitude/RefLongitude), chưa xác nhận"
    pid = _slug(project_name or (f.by_type("IfcProject")[0].Name if f.by_type("IfcProject") else None) or os.path.splitext(os.path.basename(ifc_path))[0], "ifc-import").lower()
    spec = {"project_id": pid, "name": project_name or (f.by_type("IfcProject")[0].Name if f.by_type("IfcProject") else pid), "currency": rules["currency"], "source_id": "IFC_IMPORT",
            "site": site, "grids": {"x_axes": [], "y_axes": []}, "storeys": storeys, "mep_shafts": [], "slabs": slabs, "spaces": spaces, "columns": columns, "beams": beams,
            "walls": walls, "openings": openings, "stairs": [], "railings": [], "facade_elements": [], "fixtures": [], "footings": footings, "epistemic_registry": []}
    top = [i for i, d in enumerate(storeys)]
    if top:                                                    # topmost storey has no storey above: use the highest element in it instead of a default
        last = storeys[-1]
        zs = [m["max"][2] for g, m in meshes.items() if elems_storey.get(g) == last["id"] and m["max"][2] > elev[-1]]
        if zs:
            last["height_mm"] = R(max(zs) - elev[-1])
            warnings[:] = [w for w in warnings if "tầng trên cùng" not in w]
            warnings.append("chiều cao tầng trên cùng suy từ phần tử cao nhất thuộc tầng (%d mm)" % last["height_mm"])
    in_file = {}
    for kind, cl in rules["classes"].items():
        n_ = len({e.GlobalId for c_ in cl for e in f.by_type(c_)})
        in_file[kind] = n_
    imported_n = {"wall": len(walls), "column": len(columns), "beam": len(beams), "slab": len(slabs), "footing": len(footings), "space": len(spaces), "door": sum(1 for o in openings if o["kind"] == "door"), "window": sum(1 for o in openings if o["kind"] == "window")}
    not_imported = {}
    for kind, n_ in in_file.items():
        miss = n_ - imported_n.get(kind, 0)
        if miss > 0:
            why = []
            if kind == "wall" and short_walls:
                why.append("%d tường ngắn hơn %d mm (mảnh/đầu tường)" % (len(short_walls), rules["min_wall_length_mm"]))
            if kind in ("door", "window") and skipped_open:
                why.append("%d không gán được vào tường chủ" % skipped_open)
            rest = miss - (len(short_walls) if kind == "wall" else 0) - (skipped_open if kind in ("door", "window") else 0)
            if rest > 0:
                why.append("%d không có hình học đọc được hoặc bị loại" % rest)
            not_imported[kind] = {"in_file": n_, "imported": imported_n.get(kind, 0), "missing": miss, "why": why}
    if not_imported:
        warnings.append("đã nhập ít hơn trong tệp: " + "; ".join("%s %d/%d" % (k, v["imported"], v["in_file"]) for k, v in not_imported.items()))
    unmapped = {}
    for e in f.by_type("IfcElement"):
        if e.GlobalId not in meshes:
            unmapped[e.is_a()] = unmapped.get(e.is_a(), 0) + 1
    report = {"schema": "cadfabric.ifc_import.v1", "imported_at": datetime.datetime.now().isoformat(timespec="seconds"), "source_file": os.path.basename(ifc_path),
              "ifc_schema": f.schema, "length_unit_to_mm": k, "origin_shift_mm": [R(ox), R(oy)],
              "counts": {"storeys": len(storeys), "walls": len(walls), "columns": len(columns), "beams": len(beams), "slabs": len(slabs), "footings": len(footings),
                         "spaces": len(spaces), "openings": len(openings)},
              "in_file": in_file, "not_imported": not_imported,
              "location": {"latitude_deg": lat, "longitude_deg": lon, "from_ifc": lat is not None}, "north_angle_deg": n,
              "not_recovered": ["cầu thang", "lan can", "hệ MEP", "ốp/mặt dựng", "vật liệu/cấu tạo tường (dùng cấu tạo chung)", "ranh đất (suy từ khối công trình, status ASSUMED)"],
              "other_element_classes_left_out": dict(sorted(unmapped.items(), key=lambda x: -x[1])), "warnings": warnings,
              "exterior_inference": "Pset IsExternal nếu có; nếu không: %s (dung sai %d mm). Chỉ là suy đoán: tường sân thượng/lùi vào có thể bị gán sai, cần người rà" % ("tường có một mặt không tiếp giáp phòng nào" if rules.get("exterior_method") == "spaces_then_perimeter" else "tường nằm sát chu vi khối nhà", tol)}
    return spec, report


def import_to_project(ifc_path: str, project_dir: str, rev: str = "rev1", rules: dict = None, project_name: str = None) -> dict:
    from .lib_store import load_ifc_import_rules
    from .spec_schema import validate_design_spec, spec_sha256
    rules = rules or load_ifc_import_rules()
    spec, rep = run(ifc_path, rules, project_name)
    rd = os.path.join(os.path.abspath(project_dir), "revisions", rev)
    if os.path.exists(os.path.join(rd, "design_spec.json")):
        raise FileExistsError("revision %s đã có design_spec.json; chọn --rev khác (không ghi đè)" % rev)
    os.makedirs(os.path.join(rd, "build"), exist_ok=True)
    issues = validate_design_spec(spec)
    errs = [i for i in issues if i.get("severity") == "ERROR"]
    rep["validate"] = {"errors": errs, "warnings": [i for i in issues if i.get("severity") != "ERROR"][:50]}
    raw = open(ifc_path, "rb").read()
    rep["source_sha256"] = hashlib.sha256(raw).hexdigest(); rep["spec_sha256"] = spec_sha256(spec)
    with open(os.path.join(rd, "design_spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    shutil.copyfile(ifc_path, os.path.join(rd, "build", "design.ifc"))
    with open(os.path.join(rd, "build", "ifc_import_report.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    return {"revision": rev, "path": rd, "counts": rep["counts"], "validate_errors": len(errs), "location_from_ifc": rep["location"]["from_ifc"], "warnings": rep["warnings"]}


def main(argv=None):
    """python -m cadfabric.arch.ifc_import <model.ifc> <project_dir> [--rev rev1] [--name NAME]"""
    import argparse
    ap = argparse.ArgumentParser(prog="ifc_import"); ap.add_argument("ifc"); ap.add_argument("project"); ap.add_argument("--rev", default="rev1"); ap.add_argument("--name")
    a = ap.parse_args(argv)
    print(json.dumps(import_to_project(a.ifc, a.project, a.rev, project_name=a.name), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
