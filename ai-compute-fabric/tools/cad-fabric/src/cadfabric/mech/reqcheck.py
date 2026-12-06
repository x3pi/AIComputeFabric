"""Reusable checks for any machine, driven by a project's `requirements.json` (data, not code).

The same file is used twice: on the host (reading, validating and describing the list: plain Python only) and inside the judge
sandbox, where it is run as `python check_requirements.py out` and measures the exported parts on the OpenCascade kernel.
A requirement that no check here can measure stays in the list with "check": null and is reported as NOT checked, never as passed.

requirements.json = {"requirements": [{"id": "R1", "text": "...", "check": <name or null>, ...fields of that check}]}"""
import fnmatch, glob, itertools, json, math, os, re, sys

AXES = {"x": 0, "y": 1, "z": 2}
DEFAULT_TOL = 0.2                      # mm
WHOLE = "@all"                         # selector: all parts taken together
SHARED = 0.01                          # mm3 of common volume that counts as overlapping

# check name -> (fields that must be present, fields that may be present, one-line help for whoever writes the list)
CHECKS = {
    "parts": (("part", "count"), (), 'the number of parts whose label matches "part" is exactly "count"'),
    "bbox": (("part", "size"), ("tol", "any_order"), 'bounding box of each matching part: "size" [x,y,z] in mm, null = not constrained; "any_order": true ignores orientation'),
    "extent": (("part",), ("x", "y", "z", "tol"), 'where each matching part lies: "x"/"y"/"z" = [min,max] in the world frame (both given: the part spans exactly that range); one end null = only a side, e.g. [null, 0] = lies at or below 0'),
    "hole": (("part", "diameter"), ("axis", "count", "positions", "through", "depth", "tol"),
             'full round holes of "diameter" in each matching part; "axis" x|y|z; "count" exact number; "positions" hole centres in the two other axes (axis z: [x,y]; axis x: [y,z]; axis y: [x,z]); "through" true/false; "depth" mm'),
    "cylinder": (("part", "diameter"), ("axis", "count", "positions", "length", "tol"), 'outer round features (shaft, pin, boss) of "diameter"; same fields as "hole", with "length"'),
    "mass": (("part", "density"), ("min", "max"), 'total mass in grams of the matching parts, "density" in g/cm3, "min"/"max" grams'),
    "distance": (("a", "b"), ("min", "max"), 'smallest distance in mm between every part matching "a" and every part matching "b"; 0 = touching or overlapping. A "min" must be above 0 (use "no_overlap" for "must not intersect")'),
    "no_overlap": (("a", "b"), (), 'no part matching "a" shares volume with any part matching "b" (touching is allowed)'),
    "fits": (("part", "box"), (), 'each matching part fits inside "box" [x,y,z] in mm in some axis-aligned orientation (printer bed, stock size)'),
}


# ---------------- the list itself (host and sandbox) ----------------
def _num(v, positive=False):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and (v > 0 if positive else True)


def _vec(v, n, optional=False):
    return isinstance(v, list) and len(v) == n and all((x is None and optional) or _num(x) for x in v)


def problem(r):
    """Why this entry cannot be run ('' = it can)."""
    kind = r.get("check")
    if kind not in CHECKS:
        return "không có phép kiểm tên %r" % kind
    need, may, _ = CHECKS[kind]
    missing = [k for k in need if r.get(k) is None]
    if missing:
        return "thiếu %s" % ", ".join(missing)
    unknown = [k for k in r if k not in need + may + ("id", "text", "check", "why")]
    if unknown:
        return "trường không hiểu: %s" % ", ".join(sorted(unknown))
    for k in ("part", "a", "b"):
        if k in r and not (isinstance(r[k], str) and r[k].strip()):
            return "%s phải là tên chi tiết" % k
    for k in ("diameter", "density"):
        if k in r and not _num(r[k], True):
            return "%s phải là số dương" % k
    for k in ("tol", "min", "max", "depth", "length"):
        if r.get(k) is not None and not (_num(r[k]) and r[k] >= 0):
            return "%s phải là số không âm" % k
    if r.get("count") is not None and not (isinstance(r["count"], int) and not isinstance(r["count"], bool) and r["count"] >= 0):
        return "count phải là số nguyên"
    for k in ("through", "any_order"):
        if r.get(k) is not None and not isinstance(r[k], bool):
            return "%s phải là true hoặc false" % k
    if r.get("axis") is not None and r["axis"] not in AXES:
        return "axis phải là x, y hoặc z"
    if r.get("positions") is not None:
        if r.get("axis") not in AXES:
            return "positions cần axis"
        if not (isinstance(r["positions"], list) and r["positions"] and all(_vec(p, 2) for p in r["positions"])):
            return "positions phải là danh sách cặp toạ độ"
    if kind == "bbox" and not (_vec(r["size"], 3, True) and any(x is not None for x in r["size"])):
        return "size phải là [x, y, z]"
    if kind == "bbox" and r.get("any_order") and any(x is None for x in r["size"]):
        return "any_order cần đủ 3 kích thước"
    if kind == "fits" and not (_vec(r["box"], 3) and all(x > 0 for x in r["box"])):
        return "box phải là [x, y, z] dương"
    if kind == "extent":
        given = [r[k] for k in AXES if r.get(k) is not None]
        if not given or not all(_vec(g, 2, True) and any(x is not None for x in g) for g in given):
            return "cần ít nhất một trục dạng [min, max]"
        if any(g[0] is not None and g[1] is not None and g[1] <= g[0] for g in given):
            return "extent [min, max] cần max > min (không dùng extent cho toạ độ tâm một điểm)"
    if kind in ("mass", "distance") and r.get("max") is None and not r.get("min"):
        return "cần max, hoặc min lớn hơn 0 (min 0 thì lúc nào cũng đạt)"
    if kind == "distance" and (r.get("min") or 0) > 0:
        txt = str(r.get("text") or "")
        if re.search(r"\b(?:exclud\w*|except\b|outside\s+the)\b|ngoại\s+trừ|không\s+tính|trừ\s+(?:vị\s+trí|phần|chỗ|cổng|khớp)", txt, re.I):
            return "distance đo toàn bộ hai khối (kể cả chỗ gắn kết = 0 mm), không loại trừ riêng cổng/khớp nối được — đặt check: null"
    return ""


# a requirement number opens its line ("R3:", "- **R3** …", "| R3 |"); "R5" in the middle of a sentence is a radius or a part name
_NUMBERED = re.compile(r"^[ \t]*(?:(?:[-*+>]|#{1,6}|\d{1,3}[.)])[ \t]+|\|[ \t]*)?(?:\*\*|__|`)?(R\d{1,3})(?!\d)(?![ \t]*(?:\.\.|…|–|—|-[ \t]*R?\d))(.*)$", re.M)


def numbered(spec):
    """-> {"R3": its line} for every requirement number that opens a line of the specification."""
    found = {}
    for m in _NUMBERED.finditer(spec or ""):
        found.setdefault(m.group(1), m.group(0).strip())
    return found


def load(text, spec=""):
    """-> (entries to run, entries NOT checked [{id,text,why}]). Nothing is dropped silently: a bad entry, an entry without a check and a
    requirement number found in the specification but absent from the list all end up in the second list. Raises ValueError for unreadable JSON."""
    data = json.loads(text) if text.strip() else {}
    items = data.get("requirements") if isinstance(data, dict) else data
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError('requirements.json cần dạng {"requirements": [...]}')
    run, skipped = [], []
    for i, r in enumerate(items):
        if not isinstance(r, dict):
            skipped.append({"id": "#%d" % (i + 1), "text": str(r)[:200], "why": "mục không đúng dạng"}); continue
        rid, what = str(r.get("id") or "#%d" % (i + 1))[:20], str(r.get("text") or "")[:300]
        if r.get("check") is None:
            skipped.append({"id": rid, "text": what, "why": str(r.get("why") or "chưa có phép kiểm cho yêu cầu này")[:300]}); continue
        bad = problem(r)
        if bad:
            skipped.append({"id": rid, "text": what, "why": "phép kiểm viết sai: " + bad})
        else:
            run.append(dict(r, id=rid, text=what))
    listed = {re.match(r"[A-Za-z]*\d*", str(x.get("id"))).group(0).upper() for x in run + skipped}
    in_spec = numbered(spec)
    for rid in sorted(set(in_spec) - listed, key=lambda s: int(s[1:])):
        skipped.append({"id": rid, "text": in_spec[rid][:300], "why": "có trong spec.md nhưng không có trong danh sách kiểm"})
    return run, skipped


def describe(r):
    """The check in plain words, so that the person approving it can see what will really be measured."""
    k, t = r["check"], r.get("tol", DEFAULT_TOL)
    who = "cả cụm" if r.get("part") == WHOLE else "chi tiết %s" % r.get("part")

    def n(v):
        return "—" if v is None else ("%g" % v)
    if k == "parts":
        return "đếm chi tiết %s = %d" % (r["part"], r["count"])
    if k == "bbox":
        return "kích thước bao %s = %s mm ±%g%s" % (who, " × ".join(n(x) for x in r["size"]), t, " (xoay hướng nào cũng được)" if r.get("any_order") else "")
    if k == "extent":
        side = lambda a, v: "%s ≥ %s" % (a, n(v[0])) if v[1] is None else "%s ≤ %s" % (a, n(v[1])) if v[0] is None else "%s %s…%s" % (a, n(v[0]), n(v[1]))
        return "vị trí %s: %s mm ±%g" % (who, ", ".join(side(a, r[a]) for a in AXES if r.get(a)), t)
    if k in ("hole", "cylinder"):
        bits = ["%s Ø%g ±%g của %s" % ("lỗ" if k == "hole" else "trụ ngoài", r["diameter"], t, who)]
        if r.get("axis"):
            bits.append("trục " + r["axis"])
        if r.get("count") is not None:
            bits.append("đúng %d cái" % r["count"])
        if r.get("positions"):
            bits.append("tâm tại " + "; ".join("(%g, %g)" % tuple(p) for p in r["positions"]))
        if r.get("through") is not None:
            bits.append("xuyên suốt" if r["through"] else "không xuyên")
        for f, label in (("depth", "sâu"), ("length", "dài")):
            if r.get(f) is not None:
                bits.append("%s %g" % (label, r[f]))
        return ", ".join(bits)
    if k == "no_overlap":
        return "%s và %s không lấn thể tích nhau" % (r["a"], r["b"])
    bounds = " và ".join(x for x in ("≥ %s" % n(r.get("min")) if r.get("min") is not None else "", "≤ %s" % n(r.get("max")) if r.get("max") is not None else "") if x)
    if k == "mass":
        return "khối lượng %s %s g (khối lượng riêng %g g/cm³)" % (who, bounds, r["density"])
    if k == "distance":
        return "khoảng cách %s ↔ %s %s mm" % (r["a"], r["b"], bounds)
    return "%s nằm lọt trong %s mm" % (who, " × ".join(n(x) for x in r["box"]))


def labels(run):
    """Part names the list refers to (patterns included), for whoever has to name the parts."""
    return sorted({r[k] for r in run for k in ("part", "a", "b") if r.get(k) and r[k] != WHOLE})


# ---------------- measuring (inside the sandbox) ----------------
def _select(parts, pattern):
    if pattern == WHOLE:
        return sorted(parts)
    return sorted(n for n in parts if fnmatch.fnmatchcase(n, pattern))


def _box(shape):
    b = shape.bounding_box()
    return (b.min.X, b.min.Y, b.min.Z), (b.max.X, b.max.Y, b.max.Z)


def _inside(shape, p):
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt
    for s in shape.solids():
        c = BRepClass3d_SolidClassifier(s.wrapped); c.Perform(gp_Pnt(*p), 1e-6)
        if c.State() == TopAbs_IN:
            return True
    return False


def round_features(shape):
    """Every full round hole and outer cylinder -> [{hole, d, dir, centre (point of the axis nearest the origin), t0, t1, through}].
    Faces on one axis with one radius are joined when their axial ranges touch; less than a full turn (fillet, slot end) is not counted."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.gp import gp_Pnt, gp_Vec
    groups = []
    for f in shape.faces():
        surf = BRepAdaptor_Surface(f.wrapped)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder(); loc, ax = cyl.Axis().Location(), cyl.Axis().Direction()
        d = [ax.X(), ax.Y(), ax.Z()]
        sign = -1.0 if next((c for c in d if abs(c) > 1e-6), 1) < 0 else 1.0
        d = [sign * c for c in d]
        o = [loc.X(), loc.Y(), loc.Z()]
        along = sum(a * b for a, b in zip(o, d))
        centre = [a - along * b for a, b in zip(o, d)]
        u0, u1, v0, v1 = BRepTools.UVBounds_s(f.wrapped)
        t = sorted((along + sign * v0, along + sign * v1))
        pnt, nrm = gp_Pnt(), gp_Vec()
        BRepGProp_Face(f.wrapped).Normal((u0 + u1) / 2, (v0 + v1) / 2, pnt, nrm)
        q = [pnt.X(), pnt.Y(), pnt.Z()]
        qa = sum(a * b for a, b in zip(q, d))
        radial = [q[i] - centre[i] - qa * d[i] for i in range(3)]
        hole = sum(a * b for a, b in zip(radial, (nrm.X(), nrm.Y(), nrm.Z()))) < 0
        face = {"t0": t[0], "t1": t[1], "angle": abs(u1 - u0)}
        for g in groups:
            if g["hole"] == hole and abs(g["r"] - cyl.Radius()) < 1e-3 and math.dist(g["dir"], d) < 1e-4 and math.dist(g["centre"], centre) < 1e-2:
                g["faces"].append(face); break
        else:
            groups.append({"hole": hole, "r": cyl.Radius(), "dir": d, "centre": centre, "faces": [face]})
    out = []
    for g in groups:
        runs = []
        for face in sorted(g["faces"], key=lambda x: x["t0"]):
            if runs and face["t0"] <= runs[-1]["t1"] + 1e-3:
                runs[-1]["t1"] = max(runs[-1]["t1"], face["t1"]); runs[-1]["faces"].append(face)
            else:
                runs.append({"t0": face["t0"], "t1": face["t1"], "faces": [face]})
        for run in runs:
            length = run["t1"] - run["t0"]
            turn = sum(x["angle"] * (x["t1"] - x["t0"]) for x in run["faces"]) / length if length > 1e-6 else 0
            if turn < 2 * math.pi * 0.97:
                continue
            through = None
            if g["hole"]:                     # open at both ends: no material on the axis for a short way past each end (a drill point is longer than 0.6 r)
                steps = [0.02] + [0.05 * i for i in range(1, int(min(0.7 * g["r"], 10.0) / 0.05) + 1)]
                through = not any(_inside(shape, [g["centre"][i] + (end + side * off) * g["dir"][i] for i in range(3)])
                                  for end, side in ((run["t0"], -1), (run["t1"], 1)) for off in steps)
            out.append({"hole": g["hole"], "d": 2 * g["r"], "dir": g["dir"], "centre": g["centre"], "t0": run["t0"], "t1": run["t1"], "through": through})
    return out


def _round_check(r, shape, name, cache):
    t = r.get("tol", DEFAULT_TOL)
    want_hole = r["check"] == "hole"
    if name not in cache:
        cache[name] = round_features(shape)
    same_kind = [x for x in cache[name] if x["hole"] == want_hole]
    found = [x for x in same_kind if abs(x["d"] - r["diameter"]) <= t + 1e-9]
    if r.get("axis"):
        k = AXES[r["axis"]]
        found = [x for x in found if abs(x["dir"][k]) > 0.9999]
    seen = ", ".join(sorted({"Ø%.2f" % x["d"] for x in same_kind})) or "không có"
    for field, label, ok_if in (("through", "xuyên suốt", lambda x: x["through"] == r.get("through")),
                                ("depth", "độ sâu", lambda x: abs((x["t1"] - x["t0"]) - r["depth"]) <= t),
                                ("length", "chiều dài", lambda x: abs((x["t1"] - x["t0"]) - r["length"]) <= t)):
        if r.get(field) is not None:
            wrong = [x for x in found if not ok_if(x)]
            if wrong:
                return False, "%s: %d/%d cái sai %s (đo dài %s mm)" % (name, len(wrong), len(found), label, ", ".join("%.2f" % (x["t1"] - x["t0"]) for x in wrong[:6]))
    if r.get("count") is not None:
        if len(found) != r["count"]:
            return False, "%s: tìm thấy %d, cần đúng %d (các đường kính có: %s)" % (name, len(found), r["count"], seen)
    elif not found:
        return False, "%s: không có cái nào đúng cỡ (các đường kính có: %s)" % (name, seen)
    if r.get("positions"):
        k = AXES[r["axis"]]
        other = [i for i in range(3) if i != k]
        free = [[x["centre"][i] for i in other] for x in found]
        miss = []
        for p in r["positions"]:
            hit = next((c for c in free if math.dist(c, p) <= t + 1e-9), None)
            if hit is None:
                miss.append("(%g, %g)" % tuple(p))
            else:
                free.remove(hit)
        if miss:
            return False, "%s: thiếu tại %s; đang có tại %s" % (name, ", ".join(miss), ", ".join("(%.2f, %.2f)" % tuple(x["centre"][i] for i in other) for x in found[:12]))
    return True, "%s: %d cái đạt" % (name, len(found))


def _shared(a, b):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    common = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    if not common.IsDone():
        raise RuntimeError("kernel không tính được phần chung")
    g = GProp_GProps(); BRepGProp.VolumeProperties_s(common.Shape(), g)
    return abs(g.Mass())


def measure(r, parts, cache):
    """-> (ok, detail) for one entry on {label: build123d shape}."""
    k, t = r["check"], r.get("tol", DEFAULT_TOL)
    if k == "parts":
        got = _select(parts, r["part"])
        return len(got) == r["count"], "có %d: %s" % (len(got), ", ".join(got[:12]))
    for key in ("part", "a", "b"):
        if r.get(key) and not _select(parts, r[key]):
            return False, "không có chi tiết nào tên %r; các chi tiết: %s" % (r[key], ", ".join(sorted(parts)[:30]))
    if k == "distance":
        low, pair = None, ""
        for a, b in itertools.product(_select(parts, r["a"]), _select(parts, r["b"])):
            if a != b:
                d = parts[a].distance_to(parts[b])
                if low is None or d < low:
                    low, pair = d, "%s ↔ %s" % (a, b)
                if r.get("max") is not None and d > r["max"] + 1e-6:
                    return False, "%s ↔ %s cách %.3f mm" % (a, b, d)
        if low is None:
            return False, "cần hai chi tiết khác nhau"
        return r.get("min") is None or low >= r["min"] - 1e-6, "gần nhất %.3f mm (%s)" % (low, pair)
    if k == "no_overlap":
        pairs = {tuple(sorted(p)) for p in itertools.product(_select(parts, r["a"]), _select(parts, r["b"])) if p[0] != p[1]}
        if not pairs:
            return False, "cần hai chi tiết khác nhau"
        hit = ["%s/%s %.2f mm³" % (a, b, v) for a, b in sorted(pairs) for v in [_shared(parts[a], parts[b])] if v > SHARED]
        return not hit, "; ".join(hit[:10]) or "%d cặp không lấn nhau" % len(pairs)
    names = _select(parts, r["part"])
    if k == "mass":
        grams = sum(parts[n].volume for n in names) * r["density"] / 1000.0
        ok = (r.get("min") is None or grams >= r["min"] - 1e-6) and (r.get("max") is None or grams <= r["max"] + 1e-6)
        return ok, "%.2f g (%d chi tiết)" % (grams, len(names))
    if k in ("hole", "cylinder"):
        if r["part"] == WHOLE:
            return False, "%s cần chỉ rõ chi tiết, không dùng %s" % (k, WHOLE)
        results = [_round_check(r, parts[n], n, cache) for n in names]
        bad = [d for ok, d in results if not ok]
        return not bad, "; ".join(bad or [d for _, d in results])
    boxes = [(n, _box(parts[n])) for n in names]
    if r["part"] == WHOLE:
        boxes = [("cả cụm", (tuple(min(b[0][i] for _, b in boxes) for i in range(3)), tuple(max(b[1][i] for _, b in boxes) for i in range(3))))]
    bad, good = [], []
    for n, (lo, hi) in boxes:
        size = [hi[i] - lo[i] for i in range(3)]
        shown = "%s: %s" % (n, " × ".join("%.2f" % s for s in size))
        if k == "bbox":
            have, want = (sorted(size), sorted(r["size"])) if r.get("any_order") else (size, r["size"])
            ok = all(w is None or abs(h - w) <= t + 1e-9 for h, w in zip(have, want))
        elif k == "fits":
            ok = all(h <= w + 1e-6 for h, w in zip(sorted(size), sorted(r["box"])))
        else:
            ok = all(_extent_ok(r[a], lo[i], hi[i], t) for a, i in AXES.items() if r.get(a))
            shown = "%s: %s" % (n, ", ".join("%s %.2f…%.2f" % (a, lo[i], hi[i]) for a, i in AXES.items()))
        (good if ok else bad).append(shown)
    return not bad, "; ".join((bad or good)[:12])


def _extent_ok(want, lo, hi, t):
    """[min, max] both given: the part spans exactly that range. One end null: a side ("[null, 0]" = lies at or below 0)."""
    a, b = want
    if a is not None and b is not None:
        return abs(lo - a) <= t + 1e-9 and abs(hi - b) <= t + 1e-9
    return (a is None or lo >= a - t - 1e-9) and (b is None or hi <= b + t + 1e-9)


def grade(list_text, parts):
    """-> the GRADE dictionary of the requirement list alone (the specification cross-check is done on the host)."""
    run, skipped = load(list_text)
    results, cache = [], {}
    for r in run:
        try:
            ok, detail = measure(r, parts, cache)
        except Exception as e:                                                   # noqa: BLE001 - a check that cannot run is a failure, never a pass
            ok, detail = False, "không đo được: %s: %s" % (type(e).__name__, str(e)[:150])
        results.append({"check": "%s %s" % (r["id"], describe(r)), "id": r["id"], "ok": bool(ok), "detail": str(detail)[:300]})
    return {"passed": sum(x["ok"] for x in results), "total": len(results), "results": results}


def main(folder):
    import build123d as bd
    parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(folder, "*.brep"))}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "requirements.json"), encoding="utf-8") as f:
        text = f.read()
    print("GRADE " + json.dumps(grade(text, parts)))


if __name__ == "__main__":
    main(sys.argv[1])
