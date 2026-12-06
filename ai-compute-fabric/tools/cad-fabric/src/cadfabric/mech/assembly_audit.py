"""assembly_audit.py — 6-gate OpenCASCADE B-Rep assembly verification for cadfabric v0.18.0.

Standalone CLI:
    python assembly_audit.py <out_dir> [--strict]
Emits:
    <out_dir>/audit.json
    GRADE {"passed": ..., "total": ..., "results": [...]}
"""
from collections import deque
import fnmatch
import glob
import json
import math
import os
import sys

bd = None
BRepAlgoAPI_Common = None
BRepPrimAPI_MakeBox = None
BRepClass3d_SolidClassifier = None
BRepExtrema_DistShapeShape = None
BRepGProp = None
GProp_GProps = None
TopAbs_IN = None
TopAbs_ON = None
gp_Pnt = None


def _occt():
    """Lazy-import build123d & OpenCASCADE so host CLI/tests can import engine without CAD kernel installed."""
    global bd, BRepAlgoAPI_Common, BRepPrimAPI_MakeBox, BRepClass3d_SolidClassifier
    global BRepExtrema_DistShapeShape, BRepGProp, GProp_GProps, TopAbs_IN, TopAbs_ON, gp_Pnt
    if bd is not None:
        return
    import build123d as _bd
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common as _Common
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox as _MakeBox
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier as _Classifier
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape as _Dist
    from OCP.BRepGProp import BRepGProp as _GProp
    from OCP.GProp import GProp_GProps as _Props
    from OCP.TopAbs import TopAbs_IN as _In, TopAbs_ON as _On
    from OCP.gp import gp_Pnt as _Pnt
    bd = _bd
    BRepAlgoAPI_Common = _Common
    BRepPrimAPI_MakeBox = _MakeBox
    BRepClass3d_SolidClassifier = _Classifier
    BRepExtrema_DistShapeShape = _Dist
    BRepGProp = _GProp
    GProp_GProps = _Props
    TopAbs_IN = _In
    TopAbs_ON = _On
    gp_Pnt = _Pnt


_NON_STRUCTURAL_HINTS = ("LED", "ACCENT", "GLASS", "BADGE", "DECAL", "TRIM")

_RULE_KEYS = (
    "max_gap", "min_contact_span_mm", "min_engage_mm", "max_overlap_mm3",
    "require_wrap", "check_bolts", "wrap_mode", "min_wrap_sectors", "min_wrap_quads",
)

BUILTIN_MATE_RULES = {
    "rigid_flush": {"max_gap": 0.05, "min_contact_span_mm": 1.5, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": False},
    "rigid_bolted": {"max_gap": 0.05, "min_contact_span_mm": 1.5, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": True},
    "rigid_bolted_pin": {"max_gap": 0.65, "min_contact_span_mm": 0.0, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": False},
    "press_fit": {"max_gap": 0.05, "min_contact_span_mm": 1.5, "min_engage_mm": 0.0, "max_overlap_mm3": 15.0, "require_wrap": False, "check_bolts": False},
    "weld": {"max_gap": 0.10, "min_contact_span_mm": 1.5, "min_engage_mm": 0.0, "max_overlap_mm3": 2.0, "require_wrap": False, "check_bolts": False},
    "adhesive": {"max_gap": 0.15, "min_contact_span_mm": 2.0, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": False},
    "wood_joint": {"max_gap": 0.15, "min_contact_span_mm": 2.0, "min_engage_mm": 0.0, "max_overlap_mm3": 1.0, "require_wrap": False, "check_bolts": False},
    "snap_fit": {"max_gap": 0.35, "min_contact_span_mm": 1.0, "min_engage_mm": 0.0, "max_overlap_mm3": 2.0, "require_wrap": False, "check_bolts": False},
    "threaded": {"max_gap": 0.40, "min_contact_span_mm": 1.0, "min_engage_mm": 0.0, "max_overlap_mm3": 5.0, "require_wrap": False, "check_bolts": False},
    "spring": {"max_gap": 0.50, "min_contact_span_mm": 0.5, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": False},
    "belt_gear": {"max_gap": 1.00, "min_contact_span_mm": 1.0, "min_engage_mm": 0.0, "max_overlap_mm3": 2.0, "require_wrap": False, "check_bolts": False},
    "cylindrical_slide": {"max_gap": 0.65, "min_contact_span_mm": 0.0, "min_engage_mm": 4.0, "max_overlap_mm3": 0.5, "require_wrap": True, "wrap_mode": "slide", "min_wrap_sectors": 5, "min_wrap_quads": 3, "check_bolts": False},
    "revolute_bearing": {"max_gap": 0.65, "min_contact_span_mm": 0.0, "min_engage_mm": 4.0, "max_overlap_mm3": 0.5, "require_wrap": True, "wrap_mode": "revolute", "min_wrap_sectors": 5, "min_wrap_quads": 3, "check_bolts": False},
    "captive_rod": {"max_gap": 0.65, "min_contact_span_mm": 0.0, "min_engage_mm": 4.0, "max_overlap_mm3": 0.5, "require_wrap": True, "wrap_mode": "captive", "min_wrap_sectors": 4, "min_wrap_quads": 2, "check_bolts": False},
}
_DEFAULT_MATE_RULE = {"max_gap": 0.25, "min_contact_span_mm": 0.5, "min_engage_mm": 0.0, "max_overlap_mm3": 0.5, "require_wrap": False, "check_bolts": False}
MATE_RULES = {}
MATE_VALIDATORS = {}


def register_mate_kind(kind, validator=None, rule=None):
    """Register a custom mate `kind` rule dict and/or validator callable `validator(ctx) -> [err_str, ...]`."""
    k = str(kind or "").strip()
    if not k:
        raise ValueError("mate kind must be non-empty")
    if isinstance(rule, dict):
        MATE_RULES[k] = dict(rule)
    if callable(validator):
        MATE_VALIDATORS[k] = validator


def unregister_mate_kind(kind):
    """Remove a previously registered custom mate `kind` rule/validator."""
    k = str(kind or "").strip()
    MATE_RULES.pop(k, None)
    MATE_VALIDATORS.pop(k, None)


def _resolve_mate_rule(kind, spec=None, meta_rules=None):
    k = str(kind or "rigid_flush").strip()
    out = dict(_DEFAULT_MATE_RULE)
    for src in (BUILTIN_MATE_RULES.get(k), MATE_RULES.get(k), (meta_rules or {}).get(k) if isinstance(meta_rules, dict) else None):
        if isinstance(src, dict):
            out.update(src)
    if isinstance(spec, dict):
        for rk in _RULE_KEYS:
            if rk in spec and spec[rk] is not None:
                out[rk] = spec[rk]
    return out


def _axis_tuple(axis):
    if isinstance(axis, str):
        m = {
            "x": (1.0, 0.0, 0.0), "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0),
            "y": (0.0, 1.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0),
            "z": (0.0, 0.0, 1.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0),
        }
        return m.get(axis.strip().lower(), (0.0, 0.0, 1.0))
    vx, vy, vz = (float(axis[0]), float(axis[1]), float(axis[2]))
    n = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
    return (vx / n, vy / n, vz / n)


def _ortho_basis(axis_vec):
    ax, ay, az = axis_vec
    ref = (1.0, 0.0, 0.0) if abs(ax) < 0.8 else (0.0, 1.0, 0.0)
    # u = axis x ref
    ux = ay * ref[2] - az * ref[1]
    uy = az * ref[0] - ax * ref[2]
    uz = ax * ref[1] - ay * ref[0]
    un = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    u = (ux / un, uy / un, uz / un)
    # v = axis x u
    vx = ay * u[2] - az * u[1]
    vy = az * u[0] - ax * u[2]
    vz = ax * u[1] - ay * u[0]
    vn = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
    v = (vx / vn, vy / vn, vz / vn)
    return u, v


def _bbox_tuple(shape):
    bb = shape.bounding_box()
    return (
        float(bb.min.X), float(bb.min.Y), float(bb.min.Z),
        float(bb.max.X), float(bb.max.Y), float(bb.max.Z),
    )


def _aabb_overlap(ba, bb, pad=0.0):
    return not (
        ba[0] - pad > bb[3] or bb[0] - pad > ba[3]
        or ba[1] - pad > bb[4] or bb[1] - pad > ba[4]
        or ba[2] - pad > bb[5] or bb[2] - pad > ba[5]
    )


def _aabb_contact_spans(ba, bb, pad=0.25):
    return (
        max(0.0, min(ba[3], bb[3]) - max(ba[0], bb[0]) + 2.0 * pad),
        max(0.0, min(ba[4], bb[4]) - max(ba[1], bb[1]) + 2.0 * pad),
        max(0.0, min(ba[5], bb[5]) - max(ba[2], bb[2]) + 2.0 * pad),
    )


def _common_vol(shape_a, shape_b):
    _occt()
    try:
        alg = BRepAlgoAPI_Common(shape_a.wrapped, shape_b.wrapped)
        alg.Build()
        if not alg.IsDone():
            return 0.0
        sh = alg.Shape()
        if sh.IsNull():
            return 0.0
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(sh, g)
        return abs(float(g.Mass()))
    except Exception:
        return 0.0


def _min_dist(shape_a, shape_b):
    _occt()
    ex = BRepExtrema_DistShapeShape(shape_a.wrapped, shape_b.wrapped)
    ex.Perform()
    if ex.IsDone() and ex.NbSolution() > 0:
        return float(ex.Value())
    return 1e9


def _solid_vol(shape):
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.wrapped, g)
    return abs(float(g.Mass()))


def _point_inside_or_on(shape, pt, tol=1e-3):
    clf = BRepClass3d_SolidClassifier(shape.wrapped, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])), tol)
    st = clf.State()
    return st == TopAbs_IN or st == TopAbs_ON


def _slice_bbox_along_axis(shape, shape_bb, axis_vec, t_lo, t_hi):
    """Compute tight AABB of `shape` clipped to scalar projection range [t_lo, t_hi] along major Cartesian axis."""
    ax_idx = max(range(3), key=lambda k: abs(axis_vec[k]))
    if abs(axis_vec[ax_idx]) > 0.99:
        lo = [shape_bb[0] - 2.0, shape_bb[1] - 2.0, shape_bb[2] - 2.0]
        hi = [shape_bb[3] + 2.0, shape_bb[4] + 2.0, shape_bb[5] + 2.0]
        s = 1.0 if axis_vec[ax_idx] > 0 else -1.0
        a_v, b_v = s * t_lo, s * t_hi
        lo[ax_idx], hi[ax_idx] = min(a_v, b_v), max(a_v, b_v)
        try:
            slab = BRepPrimAPI_MakeBox(gp_Pnt(*lo), gp_Pnt(*hi)).Shape()
            alg = BRepAlgoAPI_Common(shape.wrapped, slab)
            alg.Build()
            if alg.IsDone() and not alg.Shape().IsNull():
                sub = bd.Shape(alg.Shape())
                sb = _bbox_tuple(sub)
                if sb[3] > sb[0] and sb[4] > sb[1] and sb[5] > sb[2]:
                    return sb
        except Exception:
            pass
    return shape_bb


def _axis_frame_slice(shape, axis_vec, u, t_lo, t_hi):
    """For an axis that is not along X, Y or Z: (centre in world, radius) of `shape` clipped to [t_lo, t_hi] along the axis,
    measured in the axis' own frame (a world box of a tilted rod is wider than the rod). None when it cannot be measured."""
    try:
        from OCP.gp import gp_Ax3, gp_Dir, gp_Trsf
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        tr = gp_Trsf()
        tr.SetTransformation(gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*axis_vec), gp_Dir(*u)))      # world -> axis frame (x = u, z = axis)
        local = bd.Shape(BRepBuilderAPI_Transform(shape.wrapped, tr, True).Shape())
        lb = _bbox_tuple(local)
        slab = BRepPrimAPI_MakeBox(gp_Pnt(lb[0] - 2.0, lb[1] - 2.0, t_lo), gp_Pnt(lb[3] + 2.0, lb[4] + 2.0, t_hi)).Shape()
        alg = BRepAlgoAPI_Common(local.wrapped, slab)
        alg.Build()
        if not alg.IsDone() or alg.Shape().IsNull():
            return None
        sb = _bbox_tuple(bd.Shape(alg.Shape()))
        if not (sb[3] > sb[0] and sb[4] > sb[1]):
            return None
        cx, cy, cz = 0.5 * (sb[0] + sb[3]), 0.5 * (sb[1] + sb[4]), 0.5 * (sb[2] + sb[5])
        back = gp_Pnt(cx, cy, cz).Transformed(tr.Inverted())
        return (back.X(), back.Y(), back.Z()), max(0.5 * (sb[3] - sb[0]), 0.5 * (sb[4] - sb[1]))
    except Exception:
        return None


def _proj_range(bb, axis_vec):
    """Projection interval [t_min, t_max] of AABB corners onto unit `axis_vec`."""
    ax, ay, az = axis_vec
    xs = (bb[0], bb[3])
    ys = (bb[1], bb[4])
    zs = (bb[2], bb[5])
    vals = [x * ax + y * ay + z * az for x in xs for y in ys for z in zs]
    return min(vals), max(vals)


def _match_labels(pattern, names):
    pat = str(pattern or "")
    if not pat:
        return []
    return [n for n in names if fnmatch.fnmatchcase(n, pat)]


def _expand_mates(raw_mates, names):
    """Expand wildcard patterns in MATES entries into concrete (a, b, spec) records."""
    expanded = []
    for idx, m in enumerate(raw_mates or []):
        if not isinstance(m, dict):
            continue
        as_ = _match_labels(m.get("a"), names)
        bs_ = _match_labels(m.get("b"), names)
        if not as_ or not bs_:
            expanded.append({"a": str(m.get("a", "")), "b": str(m.get("b", "")), "spec": m, "missing": True, "idx": idx})
            continue
        # Zip 1-to-1 when cardinalities match (>1) unless `cartesian` requested, else cartesian product
        if len(as_) == len(bs_) and len(as_) > 1 and not m.get("cartesian"):
            pairs = list(zip(as_, bs_))
        else:
            pairs = [(pa, pb) for pa in as_ for pb in bs_ if pa != pb]
        for pa, pb in pairs:
            expanded.append({"a": pa, "b": pb, "spec": m, "missing": False, "idx": idx})
    return expanded


def _radial_enclosure_score(outer_shape, center_pt, u, v, r_start, r_end):
    """Cast 8 radial rays from center_pt + r*dir(theta) checking how many angular sectors hit `outer_shape`."""
    hits = 0
    quads = [False, False, False, False]
    steps = max(4, int(math.ceil((r_end - r_start) / 0.6)))
    for k in range(8):
        th = k * (math.pi / 4.0)
        cu, sv = math.cos(th), math.sin(th)
        dx = cu * u[0] + sv * v[0]
        dy = cu * u[1] + sv * v[1]
        dz = cu * u[2] + sv * v[2]
        hit_k = False
        for s in range(steps + 1):
            r = r_start + (r_end - r_start) * (s / steps)
            pt = (center_pt[0] + r * dx, center_pt[1] + r * dy, center_pt[2] + r * dz)
            if _point_inside_or_on(outer_shape, pt):
                hit_k = True
                break
        if hit_k:
            hits += 1
            quads[k // 2] = True
    return hits, sum(1 for q in quads if q)


def audit_brep_dir(out_dir, strict_unannotated=False):
    """Run 6 deterministic B-Rep assembly checks on `<out_dir>/*.brep` + optional `<out_dir>/meta.json`."""
    _occt()
    breps = sorted(glob.glob(os.path.join(out_dir, "*.brep")))
    parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in breps}
    names = sorted(parts)
    boxes = {n: _bbox_tuple(parts[n]) for n in names}

    meta_path = os.path.join(out_dir, "meta.json")
    meta = {}
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, encoding="utf-8") as mf:
                meta = json.load(mf) or {}
        except Exception:
            meta = {}

    raw_mates = meta.get("MATES") or []
    meta_rules = meta.get("MATE_RULES") or {}
    ground_pats = meta.get("GROUND") or []
    has_annotations = bool(raw_mates or ground_pats)
    expanded_mates = _expand_mates(raw_mates, names)

    # Index declared mates by unordered pair
    pair_mates = {}
    for rec in expanded_mates:
        if rec["missing"]:
            continue
        key = tuple(sorted((rec["a"], rec["b"])))
        pair_mates.setdefault(key, []).append(rec["spec"])
    # Bolts listed inside `rigid_bolted` mates automatically pair with both parts
    for rec in expanded_mates:
        if rec["missing"]:
            continue
        m = rec["spec"]
        for bp in m.get("bolts") or []:
            for bname in _match_labels(bp, names):
                for host in (rec["a"], rec["b"]):
                    if bname != host:
                        pair_mates.setdefault(tuple(sorted((bname, host))), []).append(
                            {"a": host, "b": bname, "kind": "rigid_bolted_pin", "max_gap": 0.65}
                        )

    # Cache close-pair distances and common volumes
    dist_cache = {}
    vol_cache = {}

    def get_dist(a, b):
        key = tuple(sorted((a, b)))
        if key not in dist_cache:
            dist_cache[key] = _min_dist(parts[key[0]], parts[key[1]])
        return dist_cache[key]

    def get_vol(a, b):
        key = tuple(sorted((a, b)))
        if key not in vol_cache:
            vol_cache[key] = _common_vol(parts[key[0]], parts[key[1]])
        return vol_cache[key]

    # Gate 1: No illegal shared volume
    overlap_hits = []
    for i, a in enumerate(names):
        ba = boxes[a]
        for b in names[i + 1:]:
            bb = boxes[b]
            if not _aabb_overlap(ba, bb, pad=0.0):
                continue
            v = get_vol(a, b)
            if v <= 0.5:
                continue
            specs = pair_mates.get(tuple(sorted((a, b))), [])
            allowed = max(
                (float(_resolve_mate_rule(s.get("kind"), s, meta_rules).get("max_overlap_mm3", 0.5)) for s in specs),
                default=0.5,
            )
            if v > allowed:
                overlap_hits.append("%s/%s %.1f" % (a, b, v))
    gate1 = {"check": "no_shared_volume", "ok": not overlap_hits, "detail": "; ".join(overlap_hits[:10]) or "ok"}

    # Stop early with legacy check if unannotated and not in strict mode
    if not has_annotations and not strict_unannotated:
        return {"has_annotations": False, "results": [gate1]}

    # Precompute close-pair distances for connectivity & load-path graphs
    adj_all = {n: [] for n in names}
    for i, a in enumerate(names):
        ba = boxes[a]
        for b in names[i + 1:]:
            bb = boxes[b]
            if not _aabb_overlap(ba, bb, pad=2.0):
                continue
            d = get_dist(a, b)
            specs = pair_mates.get(tuple(sorted((a, b))), [])
            max_gap = max(
                (float(_resolve_mate_rule(s.get("kind"), s, meta_rules).get("max_gap", 0.05)) for s in specs),
                default=0.05,
            )
            if d <= max_gap:
                adj_all[a].append((b, d))
                adj_all[b].append((a, d))

    # Resolve GROUND nodes
    ground_nodes = []
    for gp in ground_pats:
        ground_nodes.extend(_match_labels(gp, names))
    ground_nodes = sorted(set(ground_nodes))
    if not ground_nodes and names:
        min_z = min(boxes[n][2] for n in names)
        cands = [n for n in names if boxes[n][2] <= min_z + 2.0]
        ground_nodes = [max(cands, key=lambda n: _solid_vol(parts[n]))]

    # Gate 2: Connectivity to ground (detect floating parts)
    visited = set(ground_nodes)
    q = deque(ground_nodes)
    while q:
        cur = q.popleft()
        for nb, _ in adj_all[cur]:
            if nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = [n for n in names if n not in visited]
    float_diag = []
    for fn in floating[:8]:
        # Report closest neighbor in assembly to aid pinpointing floating gaps
        best_nb, best_d = None, 1e9
        bf = boxes[fn]
        # Candidate closest by bbox distance first
        cands = sorted(
            [o for o in names if o != fn],
            key=lambda o: max(0.0, boxes[o][0] - bf[3], bf[0] - boxes[o][3])
            + max(0.0, boxes[o][1] - bf[4], bf[1] - boxes[o][4])
            + max(0.0, boxes[o][2] - bf[5], bf[2] - boxes[o][5]),
        )[:6]
        for o in cands:
            d = get_dist(fn, o)
            if d < best_d:
                best_d, best_nb = d, o
        float_diag.append("FLOATING:%s(nearest=%s,gap=%.2fmm)" % (fn, best_nb or "?", best_d))
    gate2 = {
        "check": "assembly_connected_to_ground",
        "ok": (not floating) and bool(ground_nodes),
        "detail": "; ".join(float_diag) if float_diag else ("ok (%d parts rooted at %s)" % (len(names), ",".join(ground_nodes[:3]))),
    }

    # Gate 3: Mate contact, flush surface overlap, bolt engagement, and custom/skill mate validators
    mate_errs = []
    checked_mates = 0
    for rec in expanded_mates:
        if rec["missing"]:
            mate_errs.append("missing_mate_parts:%s/%s" % (rec["a"], rec["b"]))
            continue
        pa, pb, m = rec["a"], rec["b"], rec["spec"]
        kind = str(m.get("kind") or "rigid_flush")
        rule = _resolve_mate_rule(kind, m, meta_rules)
        checked_mates += 1
        d = get_dist(pa, pb)
        ba, bb = boxes[pa], boxes[pb]

        mg = float(rule.get("max_gap", 0.25))
        if d > mg:
            mate_errs.append("%s(%s/%s):gap=%.2fmm>%.2f" % (kind, pa, pb, d, mg))

        min_span = float(rule.get("min_contact_span_mm", 0.0))
        if min_span > 0.0 and d <= mg:
            spans = sorted(_aabb_contact_spans(ba, bb, pad=0.25), reverse=True)
            if spans[1] < min_span:
                mate_errs.append("%s(%s/%s):point_or_edge_touch(span2=%.2fmm<%.1f)" % (kind, pa, pb, spans[1], min_span))

        min_eng = float(rule.get("min_engage_mm", 0.0))
        if rule.get("require_wrap") or min_eng > 0.0:
            ax = _axis_tuple(m.get("axis", "z"))
            a0, a1 = _proj_range(ba, ax)
            b0, b1 = _proj_range(bb, ax)
            ov = min(a1, b1) - max(a0, b0)
            if ov < min_eng:
                mate_errs.append("%s(%s/%s):axial_engage=%.2fmm<%.1f" % (kind, pa, pb, ov, min_eng))

        if rule.get("check_bolts") or m.get("bolts"):
            bolts = []
            for bp in m.get("bolts") or []:
                bolts.extend(_match_labels(bp, names))
            if m.get("bolts") and not bolts:
                mate_errs.append("%s(%s/%s):no_bolts_found(%s)" % (kind, pa, pb, m.get("bolts")))
            for blt in bolts:
                da, db = get_dist(blt, pa), get_dist(blt, pb)
                if da > 0.65 or db > 0.65:
                    mate_errs.append("bolt(%s@%s/%s):loose(da=%.2f,db=%.2f)" % (blt, pa, pb, da, db))
                bblt = boxes[blt]
                spans_both = any(
                    min(bblt[k + 3], ba[k + 3]) > max(bblt[k], ba[k]) - 0.1
                    and min(bblt[k + 3], bb[k + 3]) > max(bblt[k], bb[k]) - 0.1
                    for k in range(3)
                )
                if not spans_both:
                    mate_errs.append("bolt(%s):does_not_span_both(%s,%s)" % (blt, pa, pb))

        validator = MATE_VALIDATORS.get(kind)
        if callable(validator):
            try:
                verrs = validator({
                    "a": pa, "b": pb, "kind": kind, "spec": m, "rule": rule,
                    "dist": d, "box_a": ba, "box_b": bb, "part_a": parts[pa], "part_b": parts[pb],
                    "parts": parts, "boxes": boxes, "meta": meta,
                    "get_dist": get_dist, "get_vol": get_vol,
                })
                for e in (verrs or ()):
                    if e:
                        mate_errs.append(str(e))
            except Exception as exc:
                mate_errs.append("%s(%s/%s):validator_error(%s)" % (kind, pa, pb, exc))

    gate3 = {
        "check": "mates_contact_and_clearance",
        "ok": not mate_errs,
        "detail": "; ".join(mate_errs[:10]) if mate_errs else ("ok (%d mates)" % checked_mates),
    }

    # Gate 4: True 3D geometric wrapping / enclosure check (for joints with `require_wrap=True`)
    eng_errs = []
    checked_eng = 0
    for rec in expanded_mates:
        if rec["missing"]:
            continue
        pa, pb, m = rec["a"], rec["b"], rec["spec"]
        kind = str(m.get("kind") or "")
        rule = _resolve_mate_rule(kind, m, meta_rules)
        if not rule.get("require_wrap"):
            continue
        wrap_mode = str(rule.get("wrap_mode") or ("captive" if kind == "captive_rod" else ("slide" if kind == "cylindrical_slide" else "revolute")))
        checked_eng += 1
        ax = _axis_tuple(m.get("axis", "z"))
        u, v = _ortho_basis(ax)
        ba, bb = boxes[pa], boxes[pb]
        a0, a1 = _proj_range(ba, ax)
        b0, b1 = _proj_range(bb, ax)
        ov0, ov1 = max(a0, b0), min(a1, b1)
        if ov1 <= ov0:
            eng_errs.append("no_overlap(%s/%s)" % (pa, pb))
            continue

        # Identify inner vs outer member
        if wrap_mode == "captive":
            holder_n, inner_n = pa, pb
        elif wrap_mode == "slide":
            inner_n, holder_n = pa, pb
        else:
            if m.get("outer") == pa or m.get("inner") == pb:
                holder_n, inner_n = pa, pb
            elif m.get("outer") == pb or m.get("inner") == pa:
                holder_n, inner_n = pb, pa
            else:
                su_a = abs((ba[3] - ba[0]) * u[0] + (ba[4] - ba[1]) * u[1] + (ba[5] - ba[2]) * u[2])
                sv_a = abs((ba[3] - ba[0]) * v[0] + (ba[4] - ba[1]) * v[1] + (ba[5] - ba[2]) * v[2])
                su_b = abs((bb[3] - bb[0]) * u[0] + (bb[4] - bb[1]) * u[1] + (bb[5] - bb[2]) * u[2])
                sv_b = abs((bb[3] - bb[0]) * v[0] + (bb[4] - bb[1]) * v[1] + (bb[5] - bb[2]) * v[2])
                if su_a * sv_a <= su_b * sv_b:
                    inner_n, holder_n = pa, pb
                else:
                    inner_n, holder_n = pb, pa

        # Clip inner part to overlap slice so asymmetric outer lugs do not skew centerline
        ib_slice = _slice_bbox_along_axis(parts[inner_n], boxes[inner_n], ax, ov0, ov1)
        ic = (0.5 * (ib_slice[0] + ib_slice[3]), 0.5 * (ib_slice[1] + ib_slice[4]), 0.5 * (ib_slice[2] + ib_slice[5]))
        ru = 0.5 * (ib_slice[3] - ib_slice[0]) * abs(u[0]) + 0.5 * (ib_slice[4] - ib_slice[1]) * abs(u[1]) + 0.5 * (ib_slice[5] - ib_slice[2]) * abs(u[2])
        rv = 0.5 * (ib_slice[3] - ib_slice[0]) * abs(v[0]) + 0.5 * (ib_slice[4] - ib_slice[1]) * abs(v[1]) + 0.5 * (ib_slice[5] - ib_slice[2]) * abs(v[2])
        r_inner = max(ru, rv)
        if max(abs(c) for c in ax) <= 0.99:                   # tilted axis: measure in the axis frame
            framed = _axis_frame_slice(parts[inner_n], ax, u, ov0, ov1)
            if framed:
                ic, r_inner = framed
        r_start = r_inner + 0.05
        r_end = r_inner + float(m.get("wall_probe_mm", 8.0))

        # Determine scalar stations along axis
        if wrap_mode == "captive":
            r0, r1 = _proj_range(boxes[inner_n], ax)
            end_in = min(3.0, 0.2 * max(1.0, r1 - r0))
            stations = [r0 + end_in, r1 - end_in]
        else:
            stations = [0.5 * (ov0 + ov1)]

        ic_t = ic[0] * ax[0] + ic[1] * ax[1] + ic[2] * ax[2]
        min_sectors = int(rule.get("min_wrap_sectors", 4 if wrap_mode == "captive" else 5))
        min_quads = int(rule.get("min_wrap_quads", 2 if wrap_mode == "captive" else 3))
        for st in stations:
            dt = st - ic_t
            pt = (ic[0] + dt * ax[0], ic[1] + dt * ax[1], ic[2] + dt * ax[2])
            hits, nquads = _radial_enclosure_score(parts[holder_n], pt, u, v, r_start, r_end)
            if (hits < min_sectors or nquads < min_quads) and wrap_mode == "revolute":
                # Fallback when `inner_n` carries an asymmetric arm/bridge in overlap slab: test coaxiality around `holder_n` bore center
                hb_slice = _slice_bbox_along_axis(parts[holder_n], boxes[holder_n], ax, ov0, ov1)
                hc = (0.5 * (hb_slice[0] + hb_slice[3]), 0.5 * (hb_slice[1] + hb_slice[4]), 0.5 * (hb_slice[2] + hb_slice[5]))
                hc_t = hc[0] * ax[0] + hc[1] * ax[1] + hc[2] * ax[2]
                hdt = st - hc_t
                hpt = (hc[0] + hdt * ax[0], hc[1] + hdt * ax[1], hc[2] + hdt * ax[2])
                hru = 0.5 * (hb_slice[3] - hb_slice[0]) * abs(u[0]) + 0.5 * (hb_slice[4] - hb_slice[1]) * abs(u[1]) + 0.5 * (hb_slice[5] - hb_slice[2]) * abs(u[2])
                hrv = 0.5 * (hb_slice[3] - hb_slice[0]) * abs(v[0]) + 0.5 * (hb_slice[4] - hb_slice[1]) * abs(v[1]) + 0.5 * (hb_slice[5] - hb_slice[2]) * abs(v[2])
                r_probe = max(hru, hrv, 12.0) + 4.0
                in_hits, in_quads = _radial_enclosure_score(parts[inner_n], hpt, u, v, 0.5, r_probe)
                out_hits, out_quads = _radial_enclosure_score(parts[holder_n], hpt, u, v, 0.5, r_probe)
                if in_hits >= min_sectors and in_quads >= min_quads:
                    hits, nquads = out_hits, out_quads
            if (hits < min_sectors or nquads < min_quads) and wrap_mode == "revolute":
                # The other way round: a tube or roller turning on a pin of the other part (a roller on its axle in a fork).
                # The pin is solid on the axis of the turning part, and the turning part closes round it.
                pin_hits, _ = _radial_enclosure_score(parts[holder_n], pt, u, v, 0.2, 0.4)
                ring_hits, ring_quads = _radial_enclosure_score(parts[inner_n], pt, u, v, 0.45, r_inner + 0.05)
                if _point_inside_or_on(parts[holder_n], pt) and pin_hits == 8 and ring_hits >= min_sectors and ring_quads >= min_quads:
                    hits, nquads = ring_hits, ring_quads
            if hits < min_sectors or nquads < min_quads:
                eng_errs.append(
                    "%s(%s in %s):not_wrapped(sectors=%d/%d,quads=%d/%d at t=%.1f)"
                    % (kind, inner_n, holder_n, hits, min_sectors, nquads, min_quads, st)
                )

    gate4 = {
        "check": "mechanical_engagement",
        "ok": not eng_errs,
        "detail": "; ".join(eng_errs[:10]) if eng_errs else ("ok (%d wrapped joints)" % checked_eng),
    }

    # Gate 5: Structural load-path verification (load endpoints must reach GROUND without cosmetic/glass bridges)
    materials = meta.get("MATERIALS") or {}

    def _is_non_structural(part_name):
        up = part_name.upper()
        if any(h in up for h in _NON_STRUCTURAL_HINTS):
            return True
        for pat, minfo in materials.items():
            if fnmatch.fnmatchcase(part_name, str(pat)):
                mname = str(minfo.get("name", minfo) if isinstance(minfo, dict) else minfo).lower()
                if "glass" in mname:
                    return True
                break
        return False

    ep_pats = meta.get("LOAD_ENDPOINTS") or []
    endpoints = []
    for ep in ep_pats:
        endpoints.extend(_match_labels(ep, names))
    endpoints = sorted(set(endpoints))
    lp_errs = []
    if endpoints and ground_nodes:
        # BFS backwards from ground using structural nodes (endpoints may be rubber pads, non-endpoint nodes must be structural)
        svis = set(ground_nodes)
        sq = deque(ground_nodes)
        while sq:
            cur = sq.popleft()
            if cur in endpoints and cur not in ground_nodes:
                continue  # endpoint is a terminal load receiver
            for nb, _ in adj_all[cur]:
                if nb in svis:
                    continue
                if nb not in endpoints and _is_non_structural(nb):
                    continue
                svis.add(nb)
                if nb in endpoints or not _is_non_structural(nb):
                    sq.append(nb)
        for ep in endpoints:
            if ep not in svis:
                lp_errs.append("no_structural_load_path(%s->GROUND)" % ep)
    gate5 = {
        "check": "load_path_integrity",
        "ok": not lp_errs,
        "detail": "; ".join(lp_errs[:10]) if lp_errs else ("ok (%d load endpoints)" % len(endpoints)),
    }

    # Gate 6: Kinematic sweep clearance for linear slides/mates declaring `stroke: [min_mm, max_mm]`
    sweep_errs = []
    checked_sweeps = 0
    for rec in expanded_mates:
        if rec["missing"]:
            continue
        pa, pb, m = rec["a"], rec["b"], rec["spec"]
        stroke = m.get("stroke")
        if not stroke or not isinstance(stroke, (list, tuple)) or len(stroke) != 2:
            continue
        checked_sweeps += 1
        ax = _axis_tuple(m.get("axis", "y"))
        ba = boxes[pa]
        a0, a1 = _proj_range(ba, ax)
        min_eng = float(m.get("min_engage_mm", 5.0))
        holders = [hm["a"] for hm in expanded_mates if hm["spec"].get("kind") == "captive_rod" and hm["b"] == pa and not hm["missing"]]
        for dshift in (float(stroke[0]), float(stroke[1])):
            moved = bd.Pos(dshift * ax[0], dshift * ax[1], dshift * ax[2]) * parts[pb]
            mb = _bbox_tuple(moved)
            m0, m1 = _proj_range(mb, ax)
            ov = min(a1, m1) - max(a0, m0)
            if ov < min_eng:
                sweep_errs.append("slide_off_rail(%s@%.1fmm:engage=%.2f<%.1f)" % (pb, dshift, ov, min_eng))
            for h in holders:
                if _aabb_overlap(mb, boxes[h], pad=0.0):
                    v = _common_vol(moved, parts[h])
                    if v > 0.5:
                        sweep_errs.append("slide_crash(%s@%.1fmm into %s:vol=%.1f)" % (pb, dshift, h, v))
    gate6 = {
        "check": "kinematic_sweep_clearance",
        "ok": not sweep_errs,
        "detail": "; ".join(sweep_errs[:10]) if sweep_errs else ("ok (%d strokes)" % checked_sweeps),
    }

    return {
        "has_annotations": True,
        "results": [gate1, gate2, gate3, gate4, gate5, gate6],
    }


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: assembly_audit.py <out_dir> [--strict]", file=sys.stderr)
        sys.exit(2)
    out_dir = os.path.abspath(args[0])
    strict = "--strict" in args[1:]
    res = audit_brep_dir(out_dir, strict_unannotated=strict)
    results = res["results"]
    summary = {
        "passed": sum(1 for r in results if r["ok"]),
        "total": len(results),
        "results": results,
    }
    try:
        with open(os.path.join(out_dir, "audit.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
    except Exception:
        pass
    print("GRADE " + json.dumps(summary))
    sys.exit(0 if summary["passed"] == summary["total"] else 1)


if __name__ == "__main__":
    main()
