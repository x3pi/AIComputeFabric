"""Quantity schedule straight from the IFC model (doors, windows, walls, slabs, columns, beams, stairs, railings, coverings...).
Grouped by (class, type name, storey); the grand total per class must equal the model's own count — `reconcile` proves it.
Needs ifcopenshell (architecture Python). Class list is data: SCHEDULE_CLASSES below can be overridden by the caller."""
import csv

SCHEDULE_CLASSES = ("IfcDoor", "IfcWindow", "IfcWall", "IfcSlab", "IfcColumn", "IfcBeam", "IfcStair", "IfcRailing", "IfcCovering", "IfcRoof", "IfcFooting", "IfcCurtainWall")


def _storey_name(el) -> str:
    for rel in getattr(el, "ContainedInStructure", None) or []:
        s = rel.RelatingStructure
        if s is not None:
            return s.Name or s.GlobalId
    return "(không gắn tầng)"


def _type_name(el) -> str:
    try:
        import ifcopenshell.util.element as UE
        t = UE.get_type(el)
        if t is not None and t.Name:
            return t.Name
    except Exception:  # noqa: BLE001
        pass
    return getattr(el, "ObjectType", None) or getattr(el, "PredefinedType", None) or "(không có kiểu)"


def build_schedule(ifc_path: str, classes=SCHEDULE_CLASSES) -> list:
    import ifcopenshell
    m = ifcopenshell.open(ifc_path)
    groups = {}
    for cls in classes:
        seen = set()
        for el in m.by_type(cls):
            if el.id() in seen:                                     # by_type returns subclasses too; count each element once
                continue
            seen.add(el.id())
            k = (el.is_a(), str(_type_name(el)), str(_storey_name(el)))
            groups[k] = groups.get(k, 0) + 1
    return [{"class": k[0], "type": k[1], "storey": k[2], "count": n} for k, n in sorted(groups.items())]


def reconcile(ifc_path: str, rows: list, classes=SCHEDULE_CLASSES) -> dict:
    """Independent per-class count (len of by_type on the file, deduplicated by id) vs the schedule's totals."""
    import ifcopenshell
    m = ifcopenshell.open(ifc_path)
    got = {}
    for r in rows:
        got[r["class"]] = got.get(r["class"], 0) + r["count"]
    exp, seen_all = {}, set()
    for cls in classes:
        for el in m.by_type(cls):
            if el.id() in seen_all:
                continue
            seen_all.add(el.id())
            exp[el.is_a()] = exp.get(el.is_a(), 0) + 1
    diff = {c: (exp.get(c, 0), got.get(c, 0)) for c in sorted(set(exp) | set(got)) if exp.get(c, 0) != got.get(c, 0)}
    return {"match": not diff, "model_counts": exp, "schedule_counts": got, "differences": diff}


def write_csv(rows: list, path: str) -> str:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lop_ifc", "kieu", "tang", "so_luong"])
        for r in rows:
            w.writerow([r["class"], r["type"], r["storey"], r["count"]])
    return path


def main(argv=None):
    """python -m cadfabric.arch.ifc_schedule <model.ifc> <out.csv> [<out.json>] — exit 1 when the schedule does not equal the model."""
    import json
    import sys
    a = list(sys.argv[1:] if argv is None else argv)
    rows = build_schedule(a[0])
    write_csv(rows, a[1])
    rec = reconcile(a[0], rows)
    if len(a) > 2:
        with open(a[2], "w", encoding="utf-8") as f:
            json.dump({"schema": "cadfabric.ifc_schedule.v1", "rows": rows, "reconcile": rec}, f, ensure_ascii=False, indent=1)
    print(json.dumps({"rows": len(rows), "match": rec["match"]}, ensure_ascii=False))
    return 0 if rec["match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
