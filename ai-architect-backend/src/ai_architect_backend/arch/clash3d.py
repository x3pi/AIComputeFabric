"""General 3D clash detection between architecture, structure and MEP on an IFC model.

Pipeline: IFC -> triangle mesh per element (ifcopenshell.geom, openings already subtracted) -> discipline by IFC class (data:
arch_libraries/norms_materials/clash_rules.json) -> broad phase on axis-aligned boxes (numpy) -> narrow phase = exact boolean
intersection volume of the two meshes (OCP) -> report (JSON + CSV + a minimal BCF 2.1 zip).

A clash is HARD when the boxes interpenetrate by more than `tolerance_mm` on every axis AND the exact intersection volume is at least
`min_volume_mm3`. Touching faces / tolerance noise never count. Pairs listed in `ignore_ifc_pairs` are intended contacts. The machine
only reports: which clash is acceptable is a coordinator's decision.
"""
import csv
import datetime
import itertools
import json
import os
import uuid
import zipfile

import numpy as np

M_TO_MM = 1000.0


def discipline_of(ifc_class: str, rules: dict):
    for d, classes in rules["disciplines"].items():
        if ifc_class in classes:
            return d
    return None


def _meshes(ifc_path: str, wanted_classes, base_type: str = "IfcElement", skip_classes=()):
    """-> {guid: {name, cls, verts(Nx3 mm), faces(Mx3), min, max}} for the wanted IFC classes."""
    import ifcopenshell
    import ifcopenshell.geom as geom
    f = ifcopenshell.open(ifc_path)
    st = geom.settings()
    st.set("use-world-coords", True)
    out = {}
    if wanted_classes is None:                                   # every element of a whole-discipline model, except the skipped classes
        els = [e for e in f.by_type(base_type) if e.is_a() not in skip_classes]
    else:
        els = [e for e in list(f.by_type(base_type)) + (list(f.by_type("IfcSpace")) if "IfcSpace" in wanted_classes else []) if e.is_a() in wanted_classes]
    it = geom.iterator(st, f, 1, include=els)
    if it.initialize():
        while True:
            sh = it.get()
            el = f.by_id(sh.id)
            v = np.array(sh.geometry.verts, dtype=float).reshape(-1, 3) * M_TO_MM
            t = np.array(sh.geometry.faces, dtype=int).reshape(-1, 3)
            if len(v) and len(t):
                out[el.GlobalId] = {"name": el.Name or "", "cls": el.is_a(), "verts": v, "faces": t, "min": v.min(0), "max": v.max(0)}
            if not it.next():
                break
    return out, f


def _solid(mesh: dict):
    """Closed OCP solid from a triangle mesh (None when the mesh cannot be sewn into a solid)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt
    sew = BRepBuilderAPI_Sewing(1e-3)
    v = mesh["verts"]
    n = 0
    for a, b, c in mesh["faces"]:
        pa, pb, pc = (gp_Pnt(*v[i]) for i in (a, b, c))
        if pa.Distance(pb) < 1e-6 or pb.Distance(pc) < 1e-6 or pa.Distance(pc) < 1e-6:
            continue
        poly = BRepBuilderAPI_MakePolygon(pa, pb, pc, True)
        if not poly.IsDone():
            continue
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if face.IsDone():
            sew.Add(face.Face()); n += 1
    if not n:
        return None
    sew.Perform()
    ex = TopExp_Explorer(sew.SewedShape(), TopAbs_SHELL)
    if not ex.More():
        return None
    mk = BRepBuilderAPI_MakeSolid((getattr(TopoDS, 'Shell_s', None) or TopoDS.Shell)(ex.Current()))
    if not mk.IsDone():
        return None
    sol = mk.Solid()
    from OCP.BRepCheck import BRepCheck_Analyzer
    if _signed_volume(sol) < 0:                                   # inside-out shell (common in exported meshes): flip it
        sol = sol.Reversed()
    if not BRepCheck_Analyzer(sol).IsValid() or _signed_volume(sol) <= 0:
        return None                                               # open/non-manifold mesh: no trustworthy solid
    return sol


def _signed_volume(shape) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    p = GProp_GProps()
    (getattr(BRepGProp, 'VolumeProperties_s', None) or BRepGProp.VolumeProperties)(shape, p)
    return p.Mass()


def _volume(shape) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    p = GProp_GProps()
    (getattr(BRepGProp, 'VolumeProperties_s', None) or BRepGProp.VolumeProperties)(shape, p)
    return abs(p.Mass())


def _common_volume(sa, sb) -> float:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    op = BRepAlgoAPI_Common(sa, sb)
    return _volume(op.Shape()) if op.IsDone() else 0.0


def detect(ifc_path: str, rules: dict = None, exact: bool = True) -> dict:
    """-> {"clashes": [...], "counts": {...}, "rules_used": {...}}. exact=False reports the box-overlap volume only (method "aabb")."""
    if rules is None:
        from .lib_store import load_clash_rules
        rules = load_clash_rules()
    wanted = {c for cl in rules["disciplines"].values() for c in cl}
    meshes, f = _meshes(ifc_path, wanted)
    for m in meshes.values():
        m["model"] = None
    disc = {g: discipline_of(meshes[g]["cls"], rules) for g in meshes}
    parent = {}
    for rel in f.by_type("IfcRelAggregates"):                    # elements of one aggregate / assembly never clash with each other
        for ch in rel.RelatedObjects:
            parent[ch.GlobalId] = rel.RelatingObject.GlobalId
    return _core(meshes, disc, parent, rules, exact)


def detect_federated(models: list, rules: dict = None, exact: bool = True) -> dict:
    """Clash detection across several IFC files of one project (same coordinate system assumed).
    models: [{"label": "STR", "path": "...ifc", "discipline": "STR" (optional: force every element of the file into that discipline)}]
    A file without a forced discipline is split by IFC class like `detect`. Pairs are only checked ACROSS the disciplines listed in rules["pairs"]."""
    if rules is None:
        from .lib_store import load_clash_rules
        rules = load_clash_rules()
    wanted = {c for cl in rules["disciplines"].values() for c in cl}
    skip = tuple((rules.get("federation") or {}).get("skip_classes", []))
    meshes, disc, parent, per_model = {}, {}, {}, []
    for md in models:
        label = md.get("label") or os.path.splitext(os.path.basename(md["path"]))[0]
        forced = md.get("discipline")
        ms, f = _meshes(md["path"], None if forced else wanted, skip_classes=skip)
        for rel in f.by_type("IfcRelAggregates"):
            for ch in rel.RelatedObjects:
                parent[label + ":" + ch.GlobalId] = label + ":" + rel.RelatingObject.GlobalId
        for g, m in ms.items():
            k = label + ":" + g
            m["model"] = label; meshes[k] = m
            disc[k] = forced or discipline_of(m["cls"], rules)
        per_model.append({"label": label, "file": os.path.basename(md["path"]), "discipline": forced, "elements": len(ms)})
    res = _core(meshes, disc, parent, rules, exact)
    res["models"] = per_model
    if len(per_model) > 1:                                       # warn when files clearly do not share coordinates
        boxes = []
        for md in per_model:
            ms = [m for m in meshes.values() if m["model"] == md["label"]]
            if ms:
                boxes.append((md["label"], np.min([m["min"] for m in ms], 0), np.max([m["max"] for m in ms], 0)))
        warns = []
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                ov = np.minimum(boxes[i][2], boxes[j][2]) - np.maximum(boxes[i][1], boxes[j][1])
                if (ov[:2] <= 0).any():
                    warns.append("%s và %s không chồng lấn trên mặt bằng: có thể hai tệp KHÔNG chung hệ toạ độ, kết quả va chạm vô nghĩa" % (boxes[i][0], boxes[j][0]))
        res["coordinate_warnings"] = warns
    return res


def _core(meshes: dict, disc: dict, parent: dict, rules: dict, exact: bool) -> dict:
    guids = list(meshes)
    ignore = {frozenset(p) for p in rules.get("ignore_ifc_pairs", [])}
    soft = {frozenset(p) for p in rules.get("soft_ifc_pairs", [])}
    pairs_ok = {frozenset(p) for p in rules["pairs"]}
    tol = float(rules["tolerance_mm"])
    mn = np.array([meshes[g]["min"] for g in guids]); mx = np.array([meshes[g]["max"] for g in guids])
    cand = []
    for i in range(len(guids)):
        ov = np.minimum(mx[i], mx[i + 1:]) - np.maximum(mn[i], mn[i + 1:])        # penetration depth per axis, vs all later boxes
        idx = np.where((ov > tol).all(axis=1))[0]
        for k in idx:
            j = i + 1 + int(k)
            gi, gj = guids[i], guids[j]
            if frozenset((disc[gi], disc[gj])) not in pairs_ok or disc[gi] == disc[gj]:
                continue
            if frozenset((meshes[gi]["cls"], meshes[gj]["cls"])) in ignore:
                continue
            if parent.get(gi) and parent.get(gi) == parent.get(gj):
                continue
            cand.append((gi, gj, np.minimum(mx[i], mx[j]) - np.maximum(mn[i], mn[j])))
    truncated = len(cand) > int(rules["max_candidate_pairs"])
    cand = cand[: int(rules["max_candidate_pairs"])]
    solids = {}
    clashes = []
    min_vol = float(rules["min_volume_mm3"])
    for gi, gj, ov in cand:
        method, vol = "aabb", float(np.prod(ov))
        fa = fb = None                                                    # share of each element's own volume that lies inside the other
        if exact:
            for g in (gi, gj):
                if g not in solids:
                    solids[g] = _solid(meshes[g])
            if solids[gi] is not None and solids[gj] is not None:
                v_ex = _common_volume(solids[gi], solids[gj])
                lim = min(_volume(solids[gi]), _volume(solids[gj]))
                if v_ex <= lim * 1.001:                                # an intersection can never exceed the smaller solid; otherwise the boolean failed
                    vol, method = v_ex, "exact"
                    va, vb = _volume(solids[gi]), _volume(solids[gj])
                    fa = round(v_ex / va, 3) if va > 0 else None
                    fb = round(v_ex / vb, 3) if vb > 0 else None
                else:
                    vol, method = min(vol, lim), "aabb_boolean_failed"
        if vol < min_vol:
            continue
        lo = np.maximum(meshes[gi]["min"], meshes[gj]["min"]); hi = np.minimum(meshes[gi]["max"], meshes[gj]["max"])
        clashes.append({
            "a_model": meshes[gi].get("model"), "b_model": meshes[gj].get("model"), "a_guid": gi, "a_name": meshes[gi]["name"], "a_class": meshes[gi]["cls"], "a_discipline": disc[gi],
            "b_guid": gj, "b_name": meshes[gj]["name"], "b_class": meshes[gj]["cls"], "b_discipline": disc[gj],
            "severity": ("unverified" if (exact and method != "exact") else "soft" if frozenset((meshes[gi]["cls"], meshes[gj]["cls"])) in soft else "hard"),
            "volume_mm3": round(vol, 1), "depth_mm": round(float(ov.min()), 1), "method": method, "a_inside_frac": fa, "b_inside_frac": fb,
            "point_mm": [round(float(x), 1) for x in (lo + hi) / 2]})
    clashes.sort(key=lambda c: ({"hard": 0, "soft": 1}.get(c["severity"], 2), -c["volume_mm3"]))          # hard, soft, unverified; biggest first
    by = {}
    for c in clashes:
        k = "%s-%s" % tuple(sorted((c["a_discipline"], c["b_discipline"])))
        by[k] = by.get(k, 0) + 1
    shown = clashes[: int(rules["max_reported"])]
    return {"clashes": shown, "counts": {"total": len(clashes), "hard": sum(c["severity"] == "hard" for c in clashes), "soft": sum(c["severity"] == "soft" for c in clashes), "unverified": sum(c["severity"] == "unverified" for c in clashes), "reported": len(shown), "by_pair": by, "elements": len(guids),
                                         "candidates": len(cand), "candidates_truncated": truncated},
            "rules_used": {k: rules[k] for k in ("tolerance_mm", "min_volume_mm3")}}


def write_csv(result: dict, path: str) -> str:
    cols = ["severity", "a_model", "b_model", "a_guid", "a_name", "a_class", "a_discipline", "b_guid", "b_name", "b_class", "b_discipline", "volume_mm3", "depth_mm", "method", "point_mm"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for c in result["clashes"]:
            w.writerow([";".join(map(str, c[k])) if k == "point_mm" else c[k] for k in cols])
    return path


def write_bcf(result: dict, path: str, project_name: str = "cadfabric", author: str = "cadfabric") -> str:
    """Minimal BCF 2.1 (topics without viewpoints): opens in BIM coordination tools, one topic per clash."""
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bcf.version", '<?xml version="1.0" encoding="UTF-8"?>\n<Version VersionId="2.1"><DetailedVersion>2.1</DetailedVersion></Version>')
        z.writestr("project.bcfp", '<?xml version="1.0" encoding="UTF-8"?>\n<ProjectExtension><Project ProjectId="%s"><Name>%s</Name></Project></ProjectExtension>' % (uuid.uuid4(), _x(project_name)))
        for c in result["clashes"]:
            g = str(uuid.uuid4())
            title = "%s ↔ %s" % (c["a_name"] or c["a_class"], c["b_name"] or c["b_class"])
            desc = "%s (%s) × %s (%s): giao %.0f mm³, xuyên tối thiểu %.1f mm, tại %s mm" % (c["a_class"], c["a_discipline"], c["b_class"], c["b_discipline"], c["volume_mm3"], c["depth_mm"], c["point_mm"])
            z.writestr("%s/markup.bcf" % g, '<?xml version="1.0" encoding="UTF-8"?>\n<Markup><Topic Guid="%s" TopicType="Clash" TopicStatus="Open">'
                       '<Title>%s</Title><CreationDate>%s</CreationDate><CreationAuthor>%s</CreationAuthor><Description>%s</Description></Topic></Markup>'
                       % (g, _x(title), now, _x(author), _x(desc)))
    return path


def _x(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main(argv=None) -> int:
    """python -m cadfabric.arch.clash3d <model.ifc> <out_dir> [--rules rules.json] [--no-exact]  -> clash_report.json/.csv, clash.bcf in out_dir."""
    import argparse
    import time
    ap = argparse.ArgumentParser(prog="clash3d")
    ap.add_argument("ifc"); ap.add_argument("out_dir"); ap.add_argument("--rules"); ap.add_argument("--no-exact", action="store_true")
    ap.add_argument("--name", default="cadfabric")
    ap.add_argument("--model", action="append", default=[], help="extra IFC file of another discipline: LABEL:DISC:path (DISC = ARC|STR|MEP or - to split by IFC class); the main ifc is class-split unless it is `-`")
    a = ap.parse_args(argv)
    rules = json.load(open(a.rules, encoding="utf-8")) if a.rules else None
    t0 = time.time()
    if a.model:
        models = ([] if a.ifc == "-" else [{"label": "MODEL", "path": a.ifc}])
        for spec in a.model:
            label, disc, path = spec.split(":", 2)
            models.append({"label": label, "path": path, "discipline": None if disc in ("-", "") else disc})
        res = detect_federated(models, rules, exact=not a.no_exact)
    else:
        res = detect(a.ifc, rules, exact=not a.no_exact)
    res["seconds"] = round(time.time() - t0, 1)
    os.makedirs(a.out_dir, exist_ok=True)
    with open(os.path.join(a.out_dir, "clash_report.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    write_csv(res, os.path.join(a.out_dir, "clash_report.csv"))
    write_bcf(res, os.path.join(a.out_dir, "clash.bcf"), project_name=a.name)
    print(json.dumps(res["counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
