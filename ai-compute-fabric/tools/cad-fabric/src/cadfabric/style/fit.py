"""Assembly fit stage of `cadfabric style`: data-driven, product-neutral fixes applied to the built parts before export.

Read from `<project>/style_fit.json` (absent = nothing changes). Every rule names parts by glob pattern, so the same stage
serves any styled product on any donor chassis. Steps, in this order:

  "split":     ["PATTERN", ...]          a part made of several separate solids becomes NAME_1, NAME_2, ... (largest first);
                                         for pieces that really are separate parts (two trim strips)
  "join":      [{"part", "d"}]           every extra solid of the part is tied to its largest solid by a round rod of
                                         diameter d between their nearest points (a floating boss, a loose lens barrel)
  "standoffs": [{"part", "to", "d"}]     the part gets a rod of diameter d from its nearest point to the nearest part matching
                                         "to" (built parts or chassis): a mount for a part that floats next to its support
  "clear":     [{"part", "of"}]          the solids matching "of" (usually the chassis) are subtracted from the part, so
                                         bodywork never shares volume with the frame (it may touch it); every cut is checked
                                         (new volume = old - overlap) and refused if the kernel got it wrong; pieces left
                                         loose under "drop_loose_pct" (default 2) % of the part are dropped, and said so

Every action and every kernel failure is logged in the returned list; a step the kernel cannot do leaves the part unchanged
and says so (the as-built check then still sees the problem)."""
from __future__ import annotations

import fnmatch
import json
import os

import numpy as np

FIT_FILE = "style_fit.json"
STEPS = ("split", "join", "standoffs", "clear")


def load(project_dir: str) -> dict:
    path = os.path.join(project_dir, FIT_FILE)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        rules = json.load(f)
    unknown = sorted(set(rules) - set(STEPS) - {"comment"})
    if unknown:
        raise ValueError("%s: unknown step(s) %s (known: %s)" % (FIT_FILE, unknown, ", ".join(STEPS)))
    return rules


def _match(names, pattern):
    return [n for n in names if fnmatch.fnmatchcase(n, pattern)]


def _solids(shape):
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from .flange_bside import shape_volume_mm3
    out, exp = [], TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        s = TopoDS.Solid_s(exp.Current())
        out.append((abs(shape_volume_mm3(s)), s))
        exp.Next()
    return [s for _, s in sorted(out, key=lambda x: -x[0])]


def _nearest(a, b):
    """-> (distance, point on a, point on b) or None."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    d = BRepExtrema_DistShapeShape(a, b)
    d.Perform()
    if not d.IsDone() or d.NbSolution() < 1:
        return None
    sols = []
    for i in range(1, d.NbSolution() + 1):            # equal-distance solutions: pick by a mirror-invariant rule, so a
        p, q = d.PointOnShape1(i), d.PointOnShape2(i)  # left part and its mirrored right part get mirrored mounts
        sols.append((round(p.X(), 3), round(abs(p.Y()), 3), round(p.Z(), 3), (p, q)))
    p, q = min(sols, key=lambda x: x[:3])[3]
    return d.Value(), np.array([p.X(), p.Y(), p.Z()]), np.array([q.X(), q.Y(), q.Z()])


def _rod(p, q, d, into_a, into_b):
    """A round rod of diameter d from p to q, extended `into_a` mm behind p and `into_b` mm past q."""
    from .flange_bside import brep_cyl
    v = q - p
    n = float(np.linalg.norm(v))
    if n < 1e-6:
        return None
    u = v / n
    return brep_cyl(d, n + into_a + into_b, at=tuple(p - into_a * u), axis=tuple(u))


def _filled(solid):
    """The solid bounded by its outer shell only (a tube's bore filled): bodywork may not sit inside a hollow frame tube either."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCP.BRepClass3d import BRepClass3d
    from OCP.BRepLib import BRepLib
    from .flange_bside import is_valid_shape
    shell = BRepClass3d.OuterShell_s(solid)
    if shell.IsNull():
        return solid
    mk = BRepBuilderAPI_MakeSolid(shell)
    if not mk.IsDone():
        return solid
    out = mk.Solid()
    BRepLib.OrientClosedSolid_s(out)
    return out if is_valid_shape(out) else solid


def _enclosed(solid, by, share=0.75):
    """True when `by` surrounds `solid`: straight lines from a point inside `solid` meet `by` in at least `share` of 26
    directions (the core left in a tube's bore meets it everywhere except along the axis; a part beside it, about half)."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid, g)
    c = g.CentreOfMass()
    if BRepClass3d_SolidClassifier(solid, c, 1e-6).State() != TopAbs_IN:   # hollow or bent piece: its centre is not in it
        return False
    hit = total = 0
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx == dy == dz == 0:
                    continue
                total += 1
                ix = IntCurvesFace_ShapeIntersector()
                ix.Load(by, 1e-6)
                ix.Perform(gp_Lin(gp_Pnt(c.X(), c.Y(), c.Z()), gp_Dir(dx, dy, dz)), 0.0, 1e6)
                hit += bool(ix.IsDone() and ix.NbPnt() > 0)
    return hit >= share * total


def _fuse_checked(a, b):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from .flange_bside import is_valid_shape
    op = BRepAlgoAPI_Fuse(a, b)
    if not op.IsDone() or not is_valid_shape(op.Shape()):
        return None
    return op.Shape()


def _box_gap(a, b):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    ba, bb = Bnd_Box(), Bnd_Box()
    BRepBndLib.Add_s(a, ba)
    BRepBndLib.Add_s(b, bb)
    return ba.Distance(bb)


def apply(parts: dict, chassis: dict, rules: dict, log=print) -> tuple[dict, list]:
    """-> (new parts dict, actions). `chassis` parts are only read (targets of standoffs and clear), never changed."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
    from .flange_bside import brep_compound, is_valid_shape, shape_volume_mm3
    parts = dict(parts)
    actions = []

    def note(kind, part, text, ok=True):
        actions.append({"step": kind, "part": part, "ok": ok, "detail": text})
        log("  [fit] %s %s: %s" % (kind, part, text))

    for pat in rules.get("split") or []:
        for n in _match(list(parts), pat):
            sols = _solids(parts[n])
            if len(sols) < 2:
                note("split", n, "one solid, nothing to split")
                continue
            del parts[n]
            for i, s in enumerate(sols, 1):
                parts["%s_%d" % (n, i)] = s
            note("split", n, "%d parts %s_1..%d" % (len(sols), n, len(sols)))

    for r in rules.get("join") or []:
        for n in _match(list(parts), r["part"]):
            sols = _solids(parts[n])
            if len(sols) < 2:
                continue
            main, done = sols[0], 1
            for s in sols[1:]:
                near = _nearest(main, s)
                rod = _rod(near[1], near[2], float(r["d"]), r["d"] / 2.0, r["d"] / 2.0) if near else None
                fused = _fuse_checked(_fuse_checked(main, rod) or main, s) if rod is not None else None
                if fused is not None and len(_solids(fused)) == 1:
                    main, done = _solids(fused)[0], done + 1
                else:
                    main = brep_compound([main, s])
                    note("join", n, "kernel could not tie a piece %.1f mm away" % (near[0] if near else -1), ok=False)
            parts[n] = main
            note("join", n, "%d/%d solids tied into one" % (done, len(sols)), ok=done == len(sols))

    everything = dict(chassis, **parts)
    for r in rules.get("standoffs") or []:
        for n in _match(list(parts), r["part"]):
            targets = [t for t in _match(list(everything), r["to"]) if t != n]
            best = None
            for t in targets:
                if _box_gap(parts[n], everything[t]) > (best[0] if best else 400.0):
                    continue
                near = _nearest(parts[n], everything[t])
                if near and (best is None or near[0] < best[0]):
                    best = (near[0], t, near[1], near[2])
            if best is None:
                note("standoffs", n, "no part matching %s within 400 mm" % r["to"], ok=False)
                continue
            if best[0] < 1e-3:
                note("standoffs", n, "already touches %s" % best[1])
                continue
            rod = _rod(best[2], best[3], float(r["d"]), r["d"] / 2.0, 0.0)
            fused = _fuse_checked(parts[n], rod) if rod is not None else None
            if fused is None:
                note("standoffs", n, "kernel could not add the %.1f mm rod to %s" % (best[0], best[1]), ok=False)
                continue
            parts[n] = fused
            everything[n] = fused
            note("standoffs", n, "rod d%g, %.1f mm to %s" % (r["d"], best[0], best[1]))

    for r in rules.get("clear") or []:
        others = _match(list(everything), r["of"])
        loose = float(r.get("drop_loose_pct", 2.0))
        for n in _match(list(parts), r["part"]):
            cur, cut, removed = parts[n], [], 0.0
            v0 = abs(shape_volume_mm3(cur))
            for t in others:
                if t == n or _box_gap(cur, everything[t]) > 0.0:
                    continue
                for k, piece in enumerate(_solids(everything[t])):        # one solid at a time: robust, and checkable
                    if _box_gap(cur, piece) > 0.0:
                        continue
                    piece = _filled(piece)                                   # closed inner voids filled
                    common = BRepAlgoAPI_Common(cur, piece)
                    vc = abs(shape_volume_mm3(common.Shape())) if common.IsDone() else 0.0
                    if vc < 1e-3:
                        continue
                    op = BRepAlgoAPI_Cut(cur, piece)
                    res = op.Shape() if op.IsDone() else None
                    vr = abs(shape_volume_mm3(res)) if res is not None else -1.0
                    vb = abs(shape_volume_mm3(cur))
                    if res is None or not is_valid_shape(res) or abs(vr - (vb - vc)) > 0.002 * vb + 1.0:
                        note("clear", n, "kernel gave a wrong result subtracting %s solid %d (overlap %.0f mm3): not applied" % (t, k, vc), ok=False)
                        continue
                    cur, removed = res, removed + vc
                    if t not in cut:
                        cut.append(t)
                    sols = _solids(cur)
                    if len(sols) > 1:                                        # material left inside an open tube's bore
                        inner = [x for x in sols if _enclosed(x, piece)]
                        if inner and len(inner) < len(sols):
                            removed += sum(abs(shape_volume_mm3(x)) for x in inner)
                            keep = [x for x in sols if x not in inner]
                            cur = keep[0] if len(keep) == 1 else brep_compound(keep)
                            note("clear", n, "%d piece(s) enclosed by %s solid %d (inside its bore) removed" % (len(inner), t, k))
            if not cut:
                continue
            sols = _solids(cur)
            if len(sols) > 1:
                keep = [x for x in sols if abs(shape_volume_mm3(x)) >= loose / 100.0 * v0]
                gone = len(sols) - len(keep)
                if gone:
                    note("clear", n, "%d loose piece(s) under %g%% of the part dropped (%.0f mm3)" % (
                        gone, loose, sum(abs(shape_volume_mm3(x)) for x in sols if x not in keep)))
                cur = keep[0] if len(keep) == 1 else brep_compound(keep)
                if len(keep) > 1:
                    note("clear", n, "the chassis cuts the part into %d large pieces" % len(keep), ok=False)
            parts[n] = cur
            everything[n] = cur
            note("clear", n, "subtracted %.0f mm3 of %s" % (removed, ", ".join(cut)))
    return parts, actions
