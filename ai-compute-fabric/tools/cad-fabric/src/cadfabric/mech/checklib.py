"""Adaptive product verification primitives for Mechanical CAD (`mech` mode).

Runs in two places:
1. Host (stdlib only): `inspect_auto_checker(source)` validates AST safety and extracts
   `AUTO_CHECKS`, `REQUIRED_PARTS`, and `REQUIRED_META` without importing `build123d`/`OCP`.
2. Judge Docker sandbox (`python check_auto.py out`): `Suite` and geometry/kinematic/fastener
   measurement helpers load exported `.brep` solids + `meta.json` and print `GRADE {json}`.
"""
import ast, fnmatch, glob, itertools, json, math, os, sys

try:
    from . import reqcheck
except ImportError:
    import reqcheck

AXES = {"x": 0, "y": 1, "z": 2}
WHOLE = "@all"
ALLOWED_IMPORTS = {
    "math", "json", "os", "sys", "glob", "re", "itertools", "fnmatch",
    "collections", "functools", "statistics", "build123d", "OCP", "hw",
    "checklib", "reqcheck",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "system", "popen"}

CHECKLIB_DOC = """`checklib` sandbox API (`import checklib`):
- `suite = checklib.Suite()` (loads `out/*.brep` into `suite.parts` dict `{name: Solid}` and `out/meta.json` into `suite.meta` dict)
- build123d 0.13 names are lower case and are NOT the CadQuery ones: `shape.volume`, `shape.faces()`, `shape.edges()`, `shape.solids()`, `shape.bounding_box()`; `face.geom_type == bd.GeomType.PLANE`, `face.normal_at()`, `face.center()`, `face.area`. There is no `.Volume`, `.Faces()`, `.common()` or `.BoundingBox()`; prefer the helpers below
- `suite.select(pattern)` -> sorted matching part names (`"@all"` or glob like `"bearing_*"`)
- `suite.check(check_id, fn_or_ok, text="", detail="")` -> calls `fn_or_ok()` safely; `fn` returns `(bool, str)`
- `suite.emit()` -> prints required `GRADE {...}` JSON line
- `checklib.select_parts(parts, pattern)` -> sorted part labels
- `checklib.bbox_extents(shape)` -> `((minX, minY, minZ), (maxX, maxY, maxZ), (dx, dy, dz))`
- `checklib.shared_volume(a, b)` -> intersection volume in mm^3 (`float`)
- `checklib.min_distance(a, b)` -> minimum solid-to-solid distance in mm (`float`)
- `checklib.cylindrical_features(shape, hole=None, diameter=None, tol=0.25)` -> list of `{hole, d, dir, centre, t0, t1, length, through}`
- `checklib.coaxial(shape_a, shape_b, diameter_a=None, diameter_b=None, angle_tol_deg=1.0, offset_tol=0.15, tol=0.35)` -> `(ok, detail)`
- `checklib.radial_fit(hole_shape, shaft_shape, nominal_d=None, min_clearance=0.0, max_clearance=0.5, offset_tol=0.2, tol=1.0)` -> `(ok, detail)`
- `checklib.bolt_circle(shape, count, pcd, hole_d, axis="z", centre_2d=None, through=None, tol=0.25)` -> `(ok, detail)`
- `checklib.screw_engagement(parts, screw_name, screw_spec, min_shank_fill=0.5, check_head_seat=True)` -> `(ok, detail)`
- `checklib.link_connected(parts, part_names, max_gap=0.3)` -> `(ok, detail)`
- `checklib.pose_interferences(parts, links, joints, pose, limit_mm3=1.0)` -> `(ok, detail)`
- `checklib.center_of_mass(parts, densities=None, fixed_masses_g=None, default_density=1.25)` -> `(total_mass_g, (cx, cy, cz))`
- `checklib.support_polygon_margin(com_xy, support_points_xy)` -> signed margin in mm (`>= 0` inside support polygon)"""


# ---------------- 1. Host AST validation & contract extraction ----------------
def _literal_string_list(node):
    try:
        val = ast.literal_eval(node)
    except (ValueError, TypeError):
        return None
    if not isinstance(val, (list, tuple)):
        return None
    return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]


def _literal_checks(node):
    try:
        val = ast.literal_eval(node)
    except (ValueError, TypeError):
        return None
    if not isinstance(val, (list, tuple)):
        return None
    out = []
    for item in val:
        if isinstance(item, dict):
            cid = str(item.get("id") or ("C%d" % (len(out) + 1))).strip()[:30]
            txt = str(item.get("text") or item.get("name") or cid).strip()[:300]
            how = str(item.get("how") or item.get("detail") or txt).strip()[:240]
            out.append({"id": cid, "text": txt, "how": how})
    return out


def _literal_meta(node):
    try:
        val = ast.literal_eval(node)
    except (ValueError, TypeError):
        return None
    if not isinstance(val, dict):
        return None
    return {str(k).strip(): str(v).strip()[:300] for k, v in val.items() if str(k).strip()}


def _scan_suite_calls(tree):
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "check"):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
            continue
        cid = node.args[0].value.strip()[:30]
        if not cid:
            continue
        txt = cid
        for kw in node.keywords:
            if kw.arg == "text" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                txt = kw.value.value.strip()[:300] or cid
                break
        if len(node.args) >= 3 and isinstance(node.args[2], ast.Constant) and isinstance(node.args[2].value, str):
            txt = node.args[2].value.strip()[:300] or txt
        out.append({"id": cid, "text": txt, "how": txt[:240]})
    return out


def inspect_auto_checker(source):
    """Validate `check_auto.py` AST safety on host and extract checks, part labels, and META contract.

    -> {ok, error, checks: [{id, text, how}], parts: [str], meta: {key: desc}}.
    """
    src = str(source or "")
    if not src.strip():
        return {"ok": False, "error": "check_auto.py is empty", "checks": [], "parts": [], "meta": {}}
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        lns = src.splitlines()
        bad_ln = lns[e.lineno - 1].strip()[:120] if e.lineno and 1 <= e.lineno <= len(lns) else ""
        detail = "SyntaxError at line %s: %s%s" % (e.lineno or 1, e.msg, (" — `%s`" % bad_ln) if bad_ln else "")
        return {"ok": False, "error": detail, "checks": [], "parts": [], "meta": {}}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return {"ok": False, "error": "disallowed import: %s" % alias.name, "checks": [], "parts": [], "meta": {}}
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if node.level or mod not in ALLOWED_IMPORTS:
                return {"ok": False, "error": "disallowed import from: %s" % (node.module or "."), "checks": [], "parts": [], "meta": {}}
        elif isinstance(node, ast.Call):
            fn = None
            if isinstance(node.func, ast.Name):
                fn = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fn = node.func.attr
            if fn in FORBIDDEN_CALLS:
                return {"ok": False, "error": "forbidden call: %s()" % fn, "checks": [], "parts": [], "meta": {}}

    if ".emit(" not in src and "GRADE " not in src:
        return {"ok": False, "error": "script must call suite.emit() or print GRADE {...}", "checks": [], "parts": [], "meta": {}}

    checks, parts, meta = [], [], {}
    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        names = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
        if "AUTO_CHECKS" in names:
            c = _literal_checks(stmt.value)
            if c is None:
                return {"ok": False, "error": "AUTO_CHECKS must be a literal list of dicts", "checks": [], "parts": [], "meta": {}}
            checks = c
        elif "REQUIRED_PARTS" in names:
            p = _literal_string_list(stmt.value)
            if p is None:
                return {"ok": False, "error": "REQUIRED_PARTS must be a literal list of strings", "checks": [], "parts": [], "meta": {}}
            parts = p
        elif "REQUIRED_META" in names:
            m = _literal_meta(stmt.value)
            if m is None:
                return {"ok": False, "error": "REQUIRED_META must be a literal dict", "checks": [], "parts": [], "meta": {}}
            meta = m

    if not checks:
        checks = _scan_suite_calls(tree)
    if not checks:
        return {"ok": False, "error": "AUTO_CHECKS list is empty and no suite.check(...) calls found", "checks": [], "parts": [], "meta": {}}
    return {"ok": True, "error": "", "checks": checks, "parts": sorted(set(parts)), "meta": meta}


# ---------------- 2. Sandbox Harness ----------------
def load_context(out_dir=None):
    """Inside the sandbox: load `<out_dir>/*.brep` solids and `meta.json` -> (parts, meta)."""
    import build123d as bd
    d = out_dir or (sys.argv[1] if len(sys.argv) > 1 else "out")
    parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in sorted(glob.glob(os.path.join(d, "*.brep")))}
    meta_path = os.path.join(d, "meta.json")
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f) or {}
    except (OSError, ValueError):
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    return parts, meta


class Suite:
    """Test runner inside the `judge` sandbox that safely isolates check failures and prints GRADE JSON."""

    def __init__(self, out_dir=None):
        self.out_dir = out_dir or (sys.argv[1] if len(sys.argv) > 1 else "out")
        self.parts, self.meta = load_context(self.out_dir)
        self.results = []

    def select(self, pattern):
        return select_parts(self.parts, pattern)

    def check(self, check_id, fn_or_ok, text="", detail=""):
        cid = str(check_id or ("C%d" % (len(self.results) + 1))).strip()[:30]
        label = ("%s %s" % (cid, text)).strip()[:160] if text else cid
        try:
            res = fn_or_ok() if callable(fn_or_ok) else fn_or_ok
            if isinstance(res, tuple) and len(res) == 2:
                ok, det = bool(res[0]), str(res[1])
            else:
                ok = bool(res)
                det = str(detail) if detail else ("ok" if ok else "failed")
        except Exception as e:  # noqa: BLE001
            ok = False
            det = "cannot measure: %s: %s" % (type(e).__name__, str(e)[:180])
        self.results.append({"check": label, "id": cid, "ok": bool(ok), "detail": det[:300]})
        return ok

    def emit(self, **extra):
        payload = {"passed": sum(1 for r in self.results if r["ok"]), "total": len(self.results), "results": self.results}
        payload.update(extra)
        print("GRADE " + json.dumps(payload, ensure_ascii=False))


# ---------------- 3. Geometry, Fit, Fastener & Kinematics Primitives ----------------
def select_parts(parts, pattern):
    if pattern == WHOLE:
        return sorted(parts)
    return sorted(n for n in parts if fnmatch.fnmatchcase(n, pattern))


def bbox_extents(shape):
    """-> ((minX, minY, minZ), (maxX, maxY, maxZ), (dx, dy, dz))"""
    b = shape.bounding_box()
    lo = (float(b.min.X), float(b.min.Y), float(b.min.Z))
    hi = (float(b.max.X), float(b.max.Y), float(b.max.Z))
    return lo, hi, (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])


def _aabb_apart(box_a, box_b, gap=0.0):
    (alo, ahi, _), (blo, bhi, _) = box_a, box_b
    return any(alo[i] > bhi[i] + gap or blo[i] > ahi[i] + gap for i in range(3))


def shared_volume(shape_a, shape_b):
    """Intersection volume in mm^3 between two shapes (fast AABB reject)."""
    if _aabb_apart(bbox_extents(shape_a), bbox_extents(shape_b), 0.0):
        return 0.0
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(shape_a.wrapped, shape_b.wrapped).Shape(), props)
    return abs(float(props.Mass()))


def min_distance(shape_a, shape_b):
    return float(shape_a.distance_to(shape_b))


def cylindrical_features(shape, hole=None, diameter=None, tol=0.25):
    """Return full-turn cylindrical features (holes and outer shafts/bosses) with `length` added."""
    feats = reqcheck.round_features(shape)
    out = []
    for f in feats:
        if hole is not None and f["hole"] != bool(hole):
            continue
        if diameter is not None and abs(f["d"] - float(diameter)) > float(tol) + 1e-9:
            continue
        item = dict(f)
        item["length"] = abs(f["t1"] - f["t0"])
        out.append(item)
    return out


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    m = math.sqrt(_dot(a, a))
    return (a[0] / m, a[1] / m, a[2] / m) if m > 1e-12 else (0.0, 0.0, 1.0)


def _axis_angle_and_offset(c0, d0, c1, d1):
    u0, u1 = _norm(d0), _norm(d1)
    cos_t = min(1.0, max(0.0, abs(_dot(u0, u1))))
    angle_deg = math.degrees(math.acos(cos_t))
    n = _cross(u0, u1)
    nm = math.sqrt(_dot(n, n))
    diff = _sub(c1, c0)
    if nm > 1e-5:
        offset = abs(_dot(diff, n)) / nm
    else:
        along = _dot(diff, u0)
        perp = _sub(diff, _scale(u0, along))
        offset = math.sqrt(_dot(perp, perp))
    return angle_deg, offset


def coaxial(shape_a, shape_b, diameter_a=None, diameter_b=None, angle_tol_deg=1.0, offset_tol=0.15, tol=0.35):
    """Check whether a cylindrical feature on `shape_a` is coaxial with one on `shape_b`."""
    fa = cylindrical_features(shape_a, diameter=diameter_a, tol=tol)
    fb = cylindrical_features(shape_b, diameter=diameter_b, tol=tol)
    if not fa or not fb:
        return False, "không tìm thấy đủ mặt trụ tròn (%d trên A, %d trên B)" % (len(fa), len(fb))
    best = None
    for a in fa:
        for b in fb:
            ang, off = _axis_angle_and_offset(a["centre"], a["dir"], b["centre"], b["dir"])
            score = (max(0.0, ang - angle_tol_deg) * 10.0 + off, ang, off, a["d"], b["d"])
            if best is None or score[0] < best[0]:
                best = score
            if ang <= angle_tol_deg + 1e-9 and off <= offset_tol + 1e-9:
                return True, "đồng trục: lệch %.3f mm, góc %.3f° (Ø%.2f ↔ Ø%.2f)" % (off, ang, a["d"], b["d"])
    _, ang, off, da, db = best
    return False, "lệch trục %.3f mm / %.2f° (yêu cầu ≤ %.3f mm, ≤ %.2f°; Ø%.2f ↔ Ø%.2f)" % (off, ang, offset_tol, angle_tol_deg, da, db)


def _axial_overlap(fa, fb):
    u = _norm(fa["dir"])
    pa = sorted((_dot(_add(fa["centre"], _scale(fa["dir"], fa["t0"])), u),
                 _dot(_add(fa["centre"], _scale(fa["dir"], fa["t1"])), u)))
    pb = sorted((_dot(_add(fb["centre"], _scale(fb["dir"], fb["t0"])), u),
                 _dot(_add(fb["centre"], _scale(fb["dir"], fb["t1"])), u)))
    return min(pa[1], pb[1]) - max(pa[0], pb[0])


def radial_fit(hole_shape, shaft_shape, nominal_d=None, min_clearance=0.0, max_clearance=0.5, offset_tol=0.2, tol=1.0):
    """Measure diametral clearance (hole_d - shaft_d) between matching coaxial hole & outer cylinder."""
    holes = cylindrical_features(hole_shape, hole=True, diameter=nominal_d, tol=tol)
    shafts = cylindrical_features(shaft_shape, hole=False, diameter=nominal_d, tol=tol)
    if not holes or not shafts:
        return False, "thiếu lỗ (%d) hoặc trục (%d) đúng vùng Ø" % (len(holes), len(shafts))
    cands = []
    for h in holes:
        for s in shafts:
            ang, off = _axis_angle_and_offset(h["centre"], h["dir"], s["centre"], s["dir"])
            ov = _axial_overlap(h, s)
            if ang <= 1.5 and off <= offset_tol + 1e-9 and ov > 0.1:
                cands.append((off, h["d"] - s["d"], h["d"], s["d"], ov))
    if not cands:
        return False, "không có cặp lỗ/trụ nào đồng trục & chồng lấn dọc trục (lỗ=%s, trục=%s)" % (
            ", ".join("Ø%.2f" % x["d"] for x in holes[:4]), ", ".join("Ø%.2f" % x["d"] for x in shafts[:4]))
    cands.sort(key=lambda x: x[0])
    off, clr, hd, sd, ov = cands[0]
    ok = (min_clearance - 1e-6 <= clr <= max_clearance + 1e-6)
    return ok, "khe hở Ø%.3f - Ø%.3f = %+.3f mm (yêu cầu [%+.3f, %+.3f], lệch %.3f mm, dài khớp %.1f mm)" % (
        hd, sd, clr, min_clearance, max_clearance, off, ov)


def bolt_circle(shape, count, pcd, hole_d, axis="z", centre_2d=None, through=None, tol=0.25):
    """Verify `count` holes of `hole_d` evenly pitched on Pitch Circle Diameter `pcd` along `axis`."""
    if axis not in AXES:
        return False, "axis phải là x, y hoặc z"
    k = AXES[axis]
    other = [i for i in range(3) if i != k]
    holes = [f for f in cylindrical_features(shape, hole=True, diameter=hole_d, tol=tol) if abs(f["dir"][k]) > 0.999]
    if through is not None:
        holes = [f for f in holes if f["through"] == bool(through)]
    if not holes:
        return False, "không có lỗ Ø%g nào theo trục %s" % (hole_d, axis)
    pts = [(f["centre"][other[0]], f["centre"][other[1]]) for f in holes]
    if centre_2d is not None:
        cx, cy = float(centre_2d[0]), float(centre_2d[1])
    else:
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
    target_r = float(pcd) / 2.0
    on_pcd = [(p, math.hypot(p[0] - cx, p[1] - cy)) for p in pts if abs(math.hypot(p[0] - cx, p[1] - cy) - target_r) <= tol + 1e-9]
    if len(on_pcd) != int(count):
        radii = ", ".join("R%.2f" % math.hypot(p[0] - cx, p[1] - cy) for p in pts[:8])
        return False, "tìm thấy %d/%d lỗ trên vòng PCD Ø%g tâm (%.1f, %.1f) (R hiện có: %s)" % (len(on_pcd), count, pcd, cx, cy, radii)
    if int(count) >= 3:
        angs = sorted(math.degrees(math.atan2(p[1] - cy, p[0] - cx)) % 360.0 for p, _ in on_pcd)
        step_exp = 360.0 / int(count)
        gaps = [(angs[(i + 1) % len(angs)] - angs[i]) % 360.0 for i in range(len(angs))]
        bad_g = [round(g, 1) for g in gaps if abs(g - step_exp) > 4.0]
        if bad_g:
            return False, "góc chia bu-lông chưa đều (cần %.1f°, đo được bước lệch %s°)" % (step_exp, bad_g)
    return True, "%d lỗ Ø%g đạt PCD Ø%g" % (count, hole_d, pcd)


def _oriented_ring(origin, direction, r0, r1, a, b):
    import build123d as bd
    local_ring = bd.Pos(0, 0, (a + b) / 2.0) * (bd.Cylinder(r1, b - a) - bd.Cylinder(r0, b - a))
    pl = bd.Plane(origin=tuple(float(v) for v in origin), z_dir=tuple(_norm(direction)))
    return (pl * local_ring).solids()[0]


def screw_engagement(parts, screw_name, screw_spec, min_shank_fill=0.5, check_head_seat=True):
    """Verify fastener tip engages >= `min_shank_fill` in non-screw solid material and head sits on support."""
    if screw_name not in parts:
        return False, "thiếu vít %s" % screw_name
    d = float(screw_spec["d"])
    length = float(screw_spec["L"])
    origin = screw_spec["origin"]
    direction = screw_spec.get("dir") or screw_spec.get("z")
    if not direction:
        return False, "%s thiếu vector hướng dir" % screw_name
    tip = _oriented_ring(origin, direction, d / 2.0 + 0.05, d / 2.0 + 0.8, max(length - 3.5, 0.0), max(length - 0.4, 0.5))
    if tip.volume <= 1e-6:
        return False, "%s thông số d/L không hợp lệ" % screw_name
    non_screws = [n for n in parts if not n.startswith("screw_")]
    best_fill = max((shared_volume(parts[n], tip) / tip.volume for n in non_screws), default=0.0)
    if best_fill < min_shank_fill:
        return False, "%s chưa ăn ren đủ (độ bám thân %.2f < %.2f)" % (screw_name, best_fill, min_shank_fill)
    if check_head_seat:
        head_r = _oriented_ring(origin, direction, d / 2.0 + 0.1, max(d / 2.0 + 0.35, 0.85 * d), 0.02, 0.35)
        seat_fill = sum(shared_volume(parts[n], head_r) for n in non_screws) / head_r.volume
        if seat_fill < 0.35:
            return False, "%s mũ vít chưa tựa mặt đỡ (tiếp xúc %.2f < 0.35)" % (screw_name, seat_fill)
    return True, "%s ăn khớp đạt (%.2f)" % (screw_name, best_fill)


def link_connected(parts, part_names, max_gap=0.3):
    """Verify all parts in `part_names` form one connected solid group within `max_gap` mm."""
    ns = [n for n in part_names if n in parts]
    miss = [n for n in part_names if n not in parts]
    if miss:
        return False, "thiếu chi tiết trong nhóm: %s" % ", ".join(miss[:6])
    if len(ns) <= 1:
        return bool(ns), "ok" if ns else "nhóm rỗng"
    parent = {n: n for n in ns}
    boxes = {n: bbox_extents(parts[n]) for n in ns}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in itertools.combinations(ns, 2):
        if find(a) != find(b) and not _aabb_apart(boxes[a], boxes[b], max_gap) and min_distance(parts[a], parts[b]) <= max_gap:
            parent[find(a)] = find(b)
    roots = {}
    for n in ns:
        roots.setdefault(find(n), []).append(n)
    if len(roots) == 1:
        return True, "%d chi tiết liên kết liền khối" % len(ns)
    groups = sorted(roots.values(), key=len, reverse=True)
    return False, "bị tách %d cụm rời nhau: %s" % (len(groups), [g[:3] for g in groups[:4]])


def _transform_part(shape, link, links_map, joints, pose):
    import build123d as bd
    cur = link
    chain = []
    seen = set()
    by_child = {q.get("child"): (jid, q) for jid, q in (joints or {}).items() if isinstance(q, dict) and q.get("child")}
    while cur and cur in by_child and cur not in seen:
        seen.add(cur)
        jid, q = by_child[cur]
        chain.append((jid, q))
        cur = q.get("parent")
    s = shape
    applied = []
    for jid, q in chain:
        val = float((pose or {}).get(jid, 0.0))
        if not val:
            continue
        jtype = str(q.get("type") or "revolute").lower()
        ax = tuple(float(c) for c in q["axis"])
        if jtype == "prismatic":
            u = _norm(ax)
            s = bd.Pos(u[0] * val, u[1] * val, u[2] * val) * s
        else:
            org = tuple(float(c) for c in q["origin"])
            s = s.rotate(bd.Axis(org, ax), val)
        applied.append((jid, val))
    return s, tuple(applied)


def pose_interferences(parts, links, joints, pose, limit_mm3=1.0):
    """Rotate/translate kinematic chain for `pose` ({joint_id: deg_or_mm}) and detect new collisions."""
    names = sorted(parts)
    posed = {n: _transform_part(parts[n], (links or {}).get(n, ""), links, joints, pose) for n in names}
    boxes = {n: bbox_extents(posed[n][0]) for n in names}
    moved = [n for n in names if posed[n][1]]
    if not moved:
        moved = names
    bad, done = [], set()
    for a in moved:
        for b in names:
            if a == b or (b, a) in done or posed[a][1] == posed[b][1] or _aabb_apart(boxes[a], boxes[b], 0.0):
                continue
            done.add((a, b))
            v = shared_volume(posed[a][0], posed[b][0])
            if v > limit_mm3:
                bad.append("%s/%s %.1f mm³" % (a, b, v))
                if len(bad) >= 6:
                    return False, "va chạm khi chuyển động: " + "; ".join(bad)
    if bad:
        return False, "va chạm khi chuyển động: " + "; ".join(bad)
    return True, "không va chạm (%d khớp dịch chuyển)" % len(pose or {})


def center_of_mass(parts, densities=None, fixed_masses_g=None, default_density=1.25):
    """Compute overall (total_mass_g, (cx, cy, cz)) from part volumes & g/cm^3 densities."""
    dens = densities or {}
    fixed = fixed_masses_g or {}
    total_m = sx = sy = sz = 0.0
    for n, shape in parts.items():
        if n in fixed:
            m = float(fixed[n])
        else:
            d = float(dens.get(n, default_density))
            m = abs(float(shape.volume)) * d / 1000.0
        c = shape.center()
        total_m += m
        sx += m * float(c.X)
        sy += m * float(c.Y)
        sz += m * float(c.Z)
    if total_m <= 1e-9:
        return 0.0, (0.0, 0.0, 0.0)
    return total_m, (sx / total_m, sy / total_m, sz / total_m)


def support_polygon_margin(com_xy, support_points_xy):
    """Signed distance in mm from `com_xy` to polygon edge (>= 0 means strictly inside convex polygon)."""
    pts = [(float(p[0]), float(p[1])) for p in support_points_xy]
    if len(pts) < 3:
        return -999.0
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    pts.sort(key=lambda p: math.atan2(p[1] - my, p[0] - mx))
    cx, cy = float(com_xy[0]), float(com_xy[1])
    margin = 1e9
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        L = math.hypot(x1 - x0, y1 - y0)
        if L <= 1e-9:
            continue
        margin = min(margin, ((x1 - x0) * (cy - y0) - (y1 - y0) * (cx - x0)) / L)
    return margin

