"""Reusable checks for any machine, driven by a project's `requirements.json` (data, not code).

The same file is used twice: on the host (reading, validating and describing the list: plain Python only) and inside the judge
sandbox, where it is run as `python check_requirements.py out` and measures the exported parts on the OpenCascade kernel.
A requirement that no check here can measure stays in the list with "check": null and is reported as NOT checked, never as passed.

requirements.json = {"requirements": [{"id": "R1", "text": "...", "check": <name or null>, ...fields of that check}]}"""
import fnmatch
import re, glob, itertools, json, math, os, re, sys

AXES = {"x": 0, "y": 1, "z": 2}
DEFAULT_TOL = 0.2                      # mm
WHOLE = "@all"                         # selector: all parts taken together
SHARED = 0.01                          # mm3 of common volume that counts as overlapping
BOUND_FIELDS = ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax", "dx", "dy", "dz")
WALL_SAMPLES = 600                     # sample points per part for "wall" (spread over the faces by area)

# check name -> (fields that must be present, fields that may be present, one-line help for whoever writes the list)
CHECKS = {
    "parts": (("part", "count"), (), 'the number of parts whose label matches "part" is exactly "count"'),
    "bbox": (("part", "size"), ("tol", "any_order"), 'bounding box of each matching part: "size" [x,y,z] in mm, null = not constrained; "any_order": true ignores orientation'),
    "extent": (("part",), ("x", "y", "z", "tol"), 'where each matching part lies: "x"/"y"/"z" = [min,max] in the world frame (both given: the part spans exactly that range); one end null = only a side, e.g. [null, 0] = lies at or below 0'),
    "hole": (("part", "diameter"), ("axis", "count", "positions", "through", "depth", "tol"),
             'full round holes of "diameter" in each matching part; "axis" x|y|z; "count" exact number; "positions" hole centres in the two other axes (axis z: [x,y]; axis x: [y,z]; axis y: [x,z]); "through" true/false; "depth" mm'),
    "cylinder": (("part", "diameter"), ("axis", "count", "positions", "length", "tol"), 'outer round features (shaft, pin, boss) of "diameter"; same fields as "hole", with "length"'),
    "mass": (("part", "density"), ("min", "max"), 'total mass in grams of the matching parts, "density" in g/cm3, "min"/"max" grams'),
    "distance": (("a", "b"), ("min", "max", "near"), 'smallest distance in mm between every part matching "a" and every part matching "b"; 0 = touching or overlapping. A "min" must be above 0 (use "no_overlap" for "must not intersect"). '
                 '"near": only pairs closer than this many mm are judged (neighbours: seam gap between adjacent panels); at least one such pair must exist'),
    "no_overlap": (("a", "b"), (), 'no part matching "a" shares volume with any part matching "b" (touching is allowed)'),
    "fits": (("part", "box"), (), 'each matching part fits inside "box" [x,y,z] in mm in some axis-aligned orientation (printer bed, stock size)'),
    "valid": (("part",), ("solids",), 'each matching part is a valid closed B-rep made of exactly "solids" solids (default 1)'),
    "bound": (("part",), ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax", "dx", "dy", "dz", "group", "tol"),
              'one side or one size of the bounding box: each given field is a range [lo, hi] (null = open), e.g. "zmax": [805, 825] = the highest point '
              'lies between 805 and 825 whatever the lowest is; "dy": [null, 850] = overall width at most 850. "group": true measures the matching parts '
              'TOGETHER (overall width of a pair of mirrors); otherwise each matching part on its own'),
    "wall": (("part",), ("min", "nominal", "within", "tol"),
             'material thickness measured along the inward surface normal at points sampled over every face: "min" = thinnest sampled spot (mm); '
             '"nominal" [lo, hi] = the typical (area-weighted median) wall; "within" [[x0,y0,z0],[x1,y1,z1]] = only sample points inside this world box (a local wall)'),
    "symmetric": (("a", "plane"), ("b", "swap", "at", "tol"),
                  'part "a" mirrored in the plane "plane" x|y|z = "at" (default 0) is the same solid as part "b" (left/right pair), or as itself when neither "b" nor "swap" is given; '
                  '"swap" ["_L", "_R"]: "a" may be a pattern and each matching part is compared with the part named by that substitution, made only where the text ends a word ("_L" in "COWL_L_1", not in "LID"); '
                  'passes when the two differ by less than a skin of "tol" mm over their surface'),
    "com": (("part",), ("x", "y", "z", "tol"), 'centre of mass of the matching parts taken together (uniform density): "x"/"y"/"z" = [lo, hi] (null = open)'),
    "probe": (("part", "axis", "at"), ("from", "hit", "miss", "tol"),
              'a straight line parallel to "axis" x|y|z through "at" (the two other coordinates, as in "positions" of hole) meets the matching parts: '
              '"from" "-" (default: coming from the negative side, first hit = lowest material) or "+"; "hit" [lo, hi] = coordinate of the first material met; '
              '"miss": true = the line meets no material (an opening, a free passage)'),
    "connected": (("part",), ("to", "max_gap"),
                  'the matching parts form one connected structure, possibly through other parts (two parts are joined when they touch or are closer than "max_gap", default 0.2 mm); '
                  'with "to": every matching part is joined, directly or through others, to a part matching "to" (nothing floats)'),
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
    if r.get("to") is not None and not (isinstance(r["to"], str) and r["to"].strip()):
        return "to phải là tên chi tiết"
    for k in ("group", "miss"):
        if r.get(k) is not None and not isinstance(r[k], bool):
            return "%s phải là true hoặc false" % k
    for k in ("max_gap", "near"):
        if r.get(k) is not None and not (_num(r[k]) and r[k] >= 0):
            return "%s phải là số không âm" % k
    ranges = {"bound": BOUND_FIELDS, "com": tuple(AXES), "probe": ("hit",), "wall": ("nominal",)}.get(kind, ())
    for k in ranges:
        v = r.get(k)
        if v is not None and not (_vec(v, 2, True) and any(x is not None for x in v) and (None in v or v[0] <= v[1])):
            return "%s phải là khoảng [thấp, cao] (null = không giới hạn)" % k
    if kind in ("bound", "com") and not any(r.get(k) is not None for k in ranges):
        return "cần ít nhất một trong %s" % ", ".join(ranges)
    if kind == "valid" and r.get("solids") is not None and not (isinstance(r["solids"], int) and not isinstance(r["solids"], bool) and r["solids"] >= 1):
        return "solids phải là số nguyên dương"
    if kind == "wall":
        if r.get("min") is None and r.get("nominal") is None:
            return "cần min hoặc nominal"
        w = r.get("within")
        if w is not None and not (isinstance(w, list) and len(w) == 2 and all(_vec(p, 3) for p in w) and all(w[0][i] < w[1][i] for i in range(3))):
            return "within phải là [[x0,y0,z0],[x1,y1,z1]] với x0<x1, y0<y1, z0<z1"
    if kind == "symmetric":
        sw = r.get("swap")
        if sw is not None and not (isinstance(sw, list) and len(sw) == 2 and all(isinstance(x, str) and x for x in sw) and sw[0] != sw[1]):
            return "swap phải là cặp chuỗi khác nhau, ví dụ [\"_L\", \"_R\"]"
        if sw is not None and r.get("b"):
            return "chỉ dùng một trong b hoặc swap"
        if r["plane"] not in AXES:
            return "plane phải là x, y hoặc z"
        if r.get("at") is not None and not _num(r["at"]):
            return "at phải là số"
    if kind == "probe":
        if r["axis"] not in AXES:
            return "axis phải là x, y hoặc z"
        if not _vec(r["at"], 2):
            return "at phải là cặp toạ độ của hai trục còn lại"
        if r.get("from", "-") not in ("-", "+"):
            return 'from phải là "-" hoặc "+"'
        if (r.get("hit") is None) == (not r.get("miss")):
            return "cần đúng một trong hit hoặc miss: true"
    if kind == "distance" and r.get("near") is not None and r["near"] <= 0:
        return "near phải lớn hơn 0"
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
    rng = lambda v: "≥ %s" % n(v[0]) if v[1] is None else "≤ %s" % n(v[1]) if v[0] is None else "%s…%s" % (n(v[0]), n(v[1]))
    if k == "valid":
        return "%s là khối B-rep hợp lệ, kín, gồm đúng %d khối" % (who, r.get("solids") or 1)
    if k == "bound":
        names = {"dx": "bề rộng X", "dy": "bề rộng Y", "dz": "chiều cao Z"}
        bits = ["%s %s" % (names.get(f, f[0] + " " + ("nhỏ nhất" if f.endswith("min") else "lớn nhất")), rng(r[f])) for f in BOUND_FIELDS if r.get(f) is not None]
        return "%s%s: %s mm ±%g" % ("hộp bao chung của " if r.get("group") else "", who, ", ".join(bits), t)
    if k == "wall":
        bits = (["chỗ mỏng nhất ≥ %g" % r["min"]] if r.get("min") is not None else []) + (["bề dày điển hình (trung vị theo diện tích) %s" % rng(r["nominal"])] if r.get("nominal") else [])
        where = " trong vùng %s…%s" % tuple("(%g, %g, %g)" % tuple(p) for p in r["within"]) if r.get("within") else ""
        return "bề dày thành %s%s (đo theo pháp tuyến tại các điểm lấy mẫu): %s mm ±%g" % (who, where, ", ".join(bits), t)
    if k == "symmetric":
        other = ("chi tiết đổi %s→%s" % tuple(r["swap"])) if r.get("swap") else (r.get("b") or "chính nó")
        return "%s đối xứng gương qua mặt %s = %g với %s (lệch dưới một lớp %g mm)" % (r["a"], r["plane"], r.get("at") or 0, other, t)
    if k == "com":
        return "trọng tâm %s: %s mm ±%g" % (who, ", ".join("%s %s" % (a, rng(r[a])) for a in AXES if r.get(a)), t)
    if k == "probe":
        other = [a for a in AXES if a != r["axis"]]
        line = "đường thẳng song song %s qua %s=%g, %s=%g" % (r["axis"], other[0], r["at"][0], other[1], r["at"][1])
        if r.get("miss"):
            return "%s không gặp vật liệu của %s" % (line, who)
        return "%s, đi từ phía %s, gặp vật liệu đầu tiên của %s tại %s %s mm ±%g" % (line, "âm" if r.get("from", "-") == "-" else "dương", who, r["axis"], rng(r["hit"]), t)
    if k == "connected":
        return "các chi tiết %s liền một khối (chạm hoặc cách ≤ %g mm)%s" % (r["part"], r.get("max_gap", DEFAULT_TOL), ", chi tiết nào cũng nối về %s" % r["to"] if r.get("to") else "")
    bounds =" và ".join(x for x in ("≥ %s" % n(r.get("min")) if r.get("min") is not None else "", "≤ %s" % n(r.get("max")) if r.get("max") is not None else "") if x)
    if k == "mass":
        return "khối lượng %s %s g (khối lượng riêng %g g/cm³)" % (who, bounds, r["density"])
    if k == "distance":
        return "khoảng cách %s ↔ %s %s mm%s" % (r["a"], r["b"], bounds, " (chỉ xét các cặp kề nhau, cách < %g mm)" % r["near"] if r.get("near") is not None else "")
    return "%s nằm lọt trong %s mm" % (who, " × ".join(n(x) for x in r["box"]))


def labels(run):
    """Part names the list refers to (patterns included), for whoever has to name the parts."""
    return sorted({r[k] for r in run for k in ("part", "a", "b", "to") if r.get(k) and r[k] != WHOLE})


# ---------------- measuring (inside the sandbox) ----------------
def _select(parts, pattern):
    if pattern == WHOLE:
        return sorted(parts)
    hit = sorted(n for n in parts if fnmatch.fnmatchcase(n, pattern))
    if hit:
        return hit
    # NOTE: this file is copied alone into the CAD sandbox: no package imports (tunables etc.) allowed here.
    loose = lambda x: re.sub(r"[-_.\s]+", "", x).lower()
    return sorted(n for n in parts if fnmatch.fnmatchcase(loose(n), loose(pattern)))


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


def _gprops(topo, volume=True):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    (BRepGProp.VolumeProperties_s if volume else BRepGProp.SurfaceProperties_s)(topo, g)
    return g


def _in_range(v, want, t):
    lo, hi = want
    return (lo is None or v >= lo - t - 1e-9) and (hi is None or v <= hi + t + 1e-9)


def _rng(v):
    return "[%s, %s]" % tuple("—" if x is None else "%g" % x for x in v)


def _boxes_of(parts, names, group):
    boxes = [(n, _box(parts[n])) for n in names]
    if group:
        return [(" + ".join(names[:6]) + (" …" if len(names) > 6 else ""),
                 (tuple(min(b[0][i] for _, b in boxes) for i in range(3)), tuple(max(b[1][i] for _, b in boxes) for i in range(3))))]
    return boxes


def wall_samples(shape, n_total=WALL_SAMPLES, within=None):
    """-> [(thickness mm, weight mm2, point)]: from points spread over every face by area, the distance along the inward normal to the
    next boundary of the material. A sample, not a proof: a thin spot between sample points can be missed."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepTools import BRepTools
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Vec
    faces = shape.faces()
    areas = [abs(_gprops(f.wrapped, False).Mass()) for f in faces]
    total = sum(areas) or 1.0
    hit = IntCurvesFace_ShapeIntersector(); hit.Load(shape.wrapped, 1e-7)
    out = []
    for f, area in zip(faces, areas):
        k = max(1, int(round(math.sqrt(n_total * area / total))))
        u0, u1, v0, v1 = BRepTools.UVBounds_s(f.wrapped)
        gface, kept = BRepGProp_Face(f.wrapped), []
        for i in range(k):
            for j in range(k):
                u, v = u0 + (u1 - u0) * (i + 0.5) / k, v0 + (v1 - v0) * (j + 0.5) / k
                cls = BRepClass_FaceClassifier(); cls.Perform(f.wrapped, gp_Pnt2d(u, v), 1e-7)
                if cls.State() != TopAbs_IN:
                    continue
                p, nv = gp_Pnt(), gp_Vec(); gface.Normal(u, v, p, nv)
                if nv.Magnitude() < 1e-12:
                    continue
                q = (p.X(), p.Y(), p.Z())
                if within and not all(within[0][a] <= q[a] <= within[1][a] for a in range(3)):
                    continue
                hit.Perform(gp_Lin(p, gp_Dir(-nv.X(), -nv.Y(), -nv.Z())), 1e-3, 1e9)
                ws = [hit.WParameter(m) for m in range(1, hit.NbPnt() + 1)] if hit.IsDone() else []
                if ws:
                    kept.append((min(ws), q))
        out += [(d, area / len(kept), q) for d, q in kept]
    return out


def _weighted_median(samples):
    total, acc = sum(w for _, w, _ in samples), 0.0
    for d, w, _ in sorted(samples, key=lambda s: s[0]):
        acc += w
        if acc >= total / 2:
            return d
    return samples[-1][0]


def _mirror(shape, axis, at):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    normal, origin = [0.0] * 3, [0.0] * 3
    normal[AXES[axis]], origin[AXES[axis]] = 1.0, float(at)
    tr = gp_Trsf(); tr.SetMirror(gp_Ax2(gp_Pnt(*origin), gp_Dir(*normal)))
    return BRepBuilderAPI_Transform(shape.wrapped, tr, True).Shape()


def _common_volume(a, b, fuzzy=1e-4):
    """Volume shared by a and b. A tiny fuzzy tolerance: two exactly coincident faces (a mirrored copy compared with its
    twin) make the exact boolean return nothing at all, which read as "not symmetric"."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    try:
        from OCP.TopTools import TopTools_ListOfShape as ShapeList            # OCP <= 7.7
    except ImportError:
        from OCP.collections import List_TopoDS_Shape as ShapeList             # newer OCP (what build123d 0.13 uses)
    common = BRepAlgoAPI_Common()
    args, tools = ShapeList(), ShapeList()
    args.Append(a); tools.Append(b)
    common.SetArguments(args); common.SetTools(tools)
    if fuzzy:
        common.SetFuzzyValue(fuzzy)
    common.Build()
    if not common.IsDone():
        raise RuntimeError("kernel không tính được phần chung")
    return abs(_gprops(common.Shape()).Mass())


def probe_hits(shape, axis, at, from_side="-"):
    """-> coordinates along `axis` where a line through `at` (the two other coordinates) enters or leaves the material, sorted from `from_side`."""
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    k = AXES[axis]
    lo, hi = _box(shape)
    start, d = [0.0] * 3, [0.0] * 3
    for i, c in zip([i for i in range(3) if i != k], at):
        start[i] = float(c)
    sign = 1.0 if from_side == "-" else -1.0
    start[k] = (lo[k] - 10.0) if sign > 0 else (hi[k] + 10.0)
    d[k] = sign
    hit = IntCurvesFace_ShapeIntersector(); hit.Load(shape.wrapped, 1e-7)
    hit.Perform(gp_Lin(gp_Pnt(*start), gp_Dir(*d)), 0.0, 1e9)
    ws = sorted(hit.WParameter(m) for m in range(1, hit.NbPnt() + 1)) if hit.IsDone() else []
    return [start[k] + sign * w for w in ws]


def _measure_more(r, parts, k, t):
    """The checks added for what real projects most often left unchecked: validity, one side/size of a box, wall thickness,
    mirror symmetry, centre of mass, a local probe line, and connectivity. -> (ok, detail) or None when `k` is not one of them."""
    if k == "valid":
        want, bad, good = r.get("solids") or 1, [], []
        for n in _select(parts, r["part"]):
            s = parts[n]; count = len(s.solids())
            volume = abs(_gprops(s.wrapped).Mass())
            why = [w for w, cond in (("không hợp lệ", not s.is_valid), ("%d khối" % count, count != want), ("thể tích %.3g" % volume, volume <= 1e-9)) if cond]
            (bad if why else good).append("%s: %s" % (n, ", ".join(why) or "hợp lệ, %d khối" % count))
        return not bad, "; ".join((bad or good)[:12])
    if k == "bound":
        bad, good = [], []
        for n, (lo, hi) in _boxes_of(parts, _select(parts, r["part"]), r.get("group")):
            have = {"xmin": lo[0], "ymin": lo[1], "zmin": lo[2], "xmax": hi[0], "ymax": hi[1], "zmax": hi[2],
                    "dx": hi[0] - lo[0], "dy": hi[1] - lo[1], "dz": hi[2] - lo[2]}
            wrong = ["%s %.2f ngoài %s" % (f, have[f], _rng(r[f])) for f in BOUND_FIELDS if r.get(f) is not None and not _in_range(have[f], r[f], t)]
            shown = ", ".join("%s %.2f" % (f, have[f]) for f in BOUND_FIELDS if r.get(f) is not None)
            (bad if wrong else good).append("%s: %s" % (n, "; ".join(wrong) or shown))
        return not bad, "; ".join((bad or good)[:12])
    if k == "wall":
        bad, good = [], []
        for n in _select(parts, r["part"]):
            samples = wall_samples(parts[n], within=r.get("within"))
            if not samples:
                bad.append("%s: không có điểm lấy mẫu nào%s" % (n, " trong vùng within" if r.get("within") else "")); continue
            thin = min(samples, key=lambda s: s[0]); typical = _weighted_median(samples)
            wrong = []
            if r.get("min") is not None and thin[0] < r["min"] - t - 1e-9:
                below = [x for x in samples if x[0] < r["min"] - t - 1e-9]
                share = sum(x[1] for x in below) / (sum(x[1] for x in samples) or 1.0)
                wrong.append("mỏng nhất %.2f tại (%.1f, %.1f, %.1f); %d/%d điểm (%.1f%% diện tích) dưới %g" % (
                    (thin[0],) + tuple(thin[2]) + (len(below), len(samples), 100 * share, r["min"])))
            if r.get("nominal") and not _in_range(typical, r["nominal"], t):
                wrong.append("bề dày điển hình %.2f ngoài %s" % (typical, _rng(r["nominal"])))
            shown = "%s: mỏng nhất %.2f, điển hình %.2f (%d điểm)" % (n, thin[0], typical, len(samples))
            (bad if wrong else good).append(shown + ("; " + "; ".join(wrong) if wrong else ""))
        return not bad, "; ".join((bad or good)[:12])
    if k == "symmetric":
        a_names = _select(parts, r["a"])
        if r.get("swap"):
            token = re.compile(re.escape(r["swap"][0]) + r"(?![A-Za-z0-9])")      # "_L" in "COWL_L_1" and "GRIP_L", not in "PANNIER_LID"
            pairs = [(n, token.sub(r["swap"][1], n)) for n in a_names if token.search(n)]
            if not pairs:
                return False, "không chi tiết nào của %r có %r trong tên" % (r["a"], r["swap"][0])
        else:
            b_names = _select(parts, r["b"]) if r.get("b") else a_names
            if len(a_names) != 1 or len(b_names) != 1:
                return False, "a và b phải mỗi bên đúng một chi tiết (a: %d, b: %d); nhiều cặp thì dùng swap" % (len(a_names), len(b_names))
            pairs = [(a_names[0], b_names[0])]
        bad, good = [], []
        for an, bn in pairs:
            if bn not in parts:
                bad.append("%s: thiếu chi tiết đối xứng %s" % (an, bn)); continue
            a, b = parts[an], parts[bn]
            m = _mirror(a, r["plane"], r.get("at") or 0)
            va, vb = abs(_gprops(m).Mass()), abs(_gprops(b.wrapped).Mass())
            common = _common_volume(m, b.wrapped)
            skin = t * (abs(_gprops(a.wrapped, False).Mass()) + abs(_gprops(b.wrapped, False).Mass())) / 2
            diff = max(va + vb - 2 * common, 0.0)
            (good if diff <= skin + 1e-6 else bad).append("%s ↔ %s: khác nhau %.1f mm³ (cho phép %.1f = lớp %g mm), trùng %.2f%%" % (
                an, bn, diff, skin, t, 100.0 * common / max(va, vb, 1e-12)))
        return not bad, "; ".join((bad or good)[:12])
    if k == "com":
        names = _select(parts, r["part"])
        props = [_gprops(parts[n].wrapped) for n in names]
        mass = sum(abs(g.Mass()) for g in props) or 1e-12
        c = [sum(abs(g.Mass()) * (g.CentreOfMass().X(), g.CentreOfMass().Y(), g.CentreOfMass().Z())[i] for g in props) / mass for i in range(3)]
        wrong = ["%s %.2f ngoài %s" % (a, c[i], _rng(r[a])) for a, i in AXES.items() if r.get(a) and not _in_range(c[i], r[a], t)]
        return not wrong, "trọng tâm (%.2f, %.2f, %.2f) của %d chi tiết%s" % (c[0], c[1], c[2], len(names), ("; " + "; ".join(wrong)) if wrong else "")
    if k == "probe":
        side = r.get("from", "-")
        firsts = []
        for n in _select(parts, r["part"]):
            hits = probe_hits(parts[n], r["axis"], r["at"], side)
            if hits:
                firsts.append((hits[0], n))
        if r.get("miss"):
            return not firsts, "không gặp vật liệu" if not firsts else "gặp %s tại %s %.2f" % (firsts[0][1], r["axis"], firsts[0][0])
        if not firsts:
            return False, "đường thẳng không gặp vật liệu nào"
        first = min(firsts) if side == "-" else max(firsts)
        return _in_range(first[0], r["hit"], t), "gặp %s đầu tiên tại %s %.3f" % (first[1], r["axis"], first[0])
    if k == "connected":
        gap = r.get("max_gap", DEFAULT_TOL)
        names = _select(parts, r["part"])
        roots = _select(parts, r["to"]) if r.get("to") else []
        nodes = sorted(parts)                                        # a chain may pass through any part (a bracket between two panels)
        boxes = {n: _box(parts[n]) for n in nodes}
        link = {n: set() for n in nodes}
        for a, b in itertools.combinations(nodes, 2):
            (la, ha), (lb, hb) = boxes[a], boxes[b]
            if any(lb[i] - ha[i] > gap or la[i] - hb[i] > gap for i in range(3)):
                continue
            if parts[a].distance_to(parts[b]) <= gap + 1e-9:
                link[a].add(b); link[b].add(a)
        seen, start = set(), list(roots) or names[:1]
        stack = list(start)
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n); stack.extend(link[n] - seen)
        loose = [n for n in names if n not in seen]
        return not loose, ("không nối được: %s" % ", ".join(loose[:15]) + (" …" if len(loose) > 15 else "")) if loose else "%d chi tiết liền nhau%s" % (len(names), " và nối về %s" % r["to"] if roots else "")
    return None


def measure(r, parts, cache):
    """-> (ok, detail) for one entry on {label: build123d shape}."""
    k, t = r["check"], r.get("tol", DEFAULT_TOL)
    if k == "parts":
        got = _select(parts, r["part"])
        return len(got) == r["count"], "có %d: %s" % (len(got), ", ".join(got[:12]))
    for key in ("part", "a", "b", "to"):
        if r.get(key) and not _select(parts, r[key]):
            return False, "không có chi tiết nào tên %r; các chi tiết: %s" % (r[key], ", ".join(sorted(parts)[:30]))
    more = _measure_more(r, parts, k, t)
    if more is not None:
        return more
    if k == "distance":
        low, pair, near = None, "", r.get("near")
        for a, b in itertools.product(_select(parts, r["a"]), _select(parts, r["b"])):
            if a != b:
                d = parts[a].distance_to(parts[b])
                if near is not None and d >= near:
                    continue
                if low is None or d < low:
                    low, pair = d, "%s ↔ %s" % (a, b)
                if r.get("max") is not None and d > r["max"] + 1e-6:
                    return False, "%s ↔ %s cách %.3f mm" % (a, b, d)
        if low is None:
            return False, "không có cặp nào cách nhau dưới %g mm" % near if near is not None else "cần hai chi tiết khác nhau"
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
