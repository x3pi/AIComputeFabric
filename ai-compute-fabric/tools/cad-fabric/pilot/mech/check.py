"""Grader for spec.md. Reads the exported BREPs only and measures them on the OpenCascade kernel. -> JSON on stdout."""
import json, math, os, sys
import build123d as bd

NAMES = ["pinion", "gear", "shaft_in", "shaft_out", "bearing_in_a", "bearing_in_b", "bearing_out_a", "bearing_out_b", "housing_base", "housing_cover"]
parts, results = {}, []
for n in NAMES:
    p = os.path.join(sys.argv[1], n + ".brep")
    if os.path.isfile(p):
        parts[n] = bd.import_brep(p)


def check(name):
    def deco(fn):
        try:
            ok, detail = fn()
        except Exception as e:                                                  # noqa: BLE001
            ok, detail = False, "cannot judge: %s: %s" % (type(e).__name__, str(e)[:120])
        results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:240]})
        return fn
    return deco


def vol(a, b):
    r = a & b
    if r is None:
        return 0.0
    if isinstance(r, (list, tuple)):
        return sum(x.volume for x in r)
    return r.volume


def pieces(a, b):
    r = a & b
    if r is None:
        return []
    if isinstance(r, (list, tuple)):
        return [s for x in r for s in x.solids()]
    return list(r.solids())


def ring(cx, cy, r0, r1, z0, z1):
    c = bd.Pos(cx, cy, (z0 + z1) / 2) * bd.Cylinder(r1, z1 - z0)
    return c - (bd.Pos(cx, cy, (z0 + z1) / 2) * bd.Cylinder(r0, z1 - z0)) if r0 > 0 else c


def filled(part, region):
    return vol(part, region) / region.volume


def box_of(n):
    return parts[n].bounding_box()


def near(a, b, t=0.05):
    return abs(a - b) <= t


for n in NAMES:
    @check("part_%s_one_valid_solid" % n)
    def _(n=n):
        s = parts[n]
        return len(s.solids()) == 1 and s.is_valid and s.volume > 0, "solids=%d valid=%s" % (len(s.solids()), s.is_valid)

for n, z, x, bore in (("pinion", 20, 0, 12), ("gear", 40, 60, 15)):
    m, alpha = 2.0, math.radians(20)
    rp = m * z / 2; ra = rp + m; rb = rp * math.cos(alpha)

    def thick(r, n=n, x=x, z=z):
        ps = pieces(parts[n], ring(x, 0, r - 0.01, r + 0.01, -7.5, 7.5))
        return len(ps), sum(p.volume for p in ps) / (z * 15 * 0.02)

    @check(n + "_face_width")
    def _(n=n):
        b = box_of(n)
        return near(b.min.Z, -7.5) and near(b.max.Z, 7.5), "z %.3f..%.3f" % (b.min.Z, b.max.Z)

    @check(n + "_tip_diameter")
    def _(n=n, x=x, ra=ra):
        out = vol(parts[n], ring(x, 0, ra + 0.03, ra + 3, -9, 9)); at = vol(parts[n], ring(x, 0, ra - 0.1, ra, -7.5, 7.5))
        return out < 0.01 and at > 0.1, "outside=%.3f at_tip=%.3f (expected diameter %.1f)" % (out, at, 2 * ra)

    @check(n + "_tooth_count")
    def _(thick=thick, rp=rp, z=z):
        c, _s = thick(rp)
        return c == z, "teeth cut by the pitch circle: %d, expected %d" % (c, z)

    @check(n + "_pitch_thickness")
    def _(thick=thick, rp=rp):
        _c, s = thick(rp)
        return math.pi - 0.35 <= s <= math.pi + 0.02, "arc thickness at pitch circle %.3f (nominal %.3f, backlash up to 0.35)" % (s, math.pi)

    @check(n + "_involute_flank")
    def _(thick=thick, rp=rp, rb=rb, alpha=alpha):
        inv = lambda a: math.tan(a) - a
        sp = thick(rp)[1]; out = []
        for r in (rp + 1.4, max(rp - 0.9, rb + 0.25)):
            want = r * (sp / rp + 2 * (inv(alpha) - inv(math.acos(rb / r)))); got = thick(r)[1]
            out.append((abs(got - want), "r=%.2f got %.3f want %.3f" % (r, got, want)))
        return all(e <= 0.08 for e, _d in out), "; ".join(d for _e, d in out)

    @check(n + "_bore")
    def _(n=n, x=x, bore=bore):
        inside = vol(parts[n], ring(x, 0, 0, bore / 2 - 0.02, -7.5, 7.5)); around = filled(parts[n], ring(x, 0, bore / 2 + 0.02, bore / 2 + 0.6, -7.4, 7.4))
        return inside < 0.01 and around > 0.99, "material inside bore %.3f mm3, filled just outside %.3f" % (inside, around)


@check("gears_mesh_while_turning")
def _():
    worst_v, worst_d = 0.0, 0.0
    ax_p, ax_g = bd.Axis((0, 0, 0), (0, 0, 1)), bd.Axis((60, 0, 0), (0, 0, 1))
    for i in range(12):
        t = i * 1.5
        a = parts["pinion"].rotate(ax_p, t); b = parts["gear"].rotate(ax_g, -t / 2)
        worst_v = max(worst_v, vol(a, b)); worst_d = max(worst_d, a.distance_to(b))
    return worst_v <= 0.5 and worst_d <= 0.3, "max overlap %.3f mm3, max gap %.3f mm over one pitch" % (worst_v, worst_d)


for n, x, d in (("shaft_in", 0, 12), ("shaft_out", 60, 15)):
    @check(n + "_diameter_and_axis")
    def _(n=n, x=x, d=d):
        b = box_of(n); L = b.max.Z - b.min.Z
        ok = near(b.min.X, x - d / 2, 0.02) and near(b.max.X, x + d / 2, 0.02) and near(b.min.Y, -d / 2, 0.02) and near(b.max.Y, d / 2, 0.02)
        full = parts[n].volume / (math.pi * d * d / 4 * L)
        return ok and full > 0.999, "x %.3f..%.3f y %.3f..%.3f, cylinder fill %.4f" % (b.min.X, b.max.X, b.min.Y, b.max.Y, full)

    @check(n + "_length")
    def _(n=n):
        b = box_of(n)
        ok = (b.max.Z >= 46 - 0.001 and b.min.Z <= -19.5 + 0.001) if n == "shaft_in" else (b.min.Z <= -46 + 0.001 and b.max.Z >= 20.5 - 0.001)
        return ok, "z %.3f..%.3f" % (b.min.Z, b.max.Z)

    @check(n + "_clear_of_housing")
    def _(n=n):
        ds = [parts[n].distance_to(parts[h]) for h in ("housing_base", "housing_cover")]
        return min(ds) >= 0.249, "distance to base %.3f, cover %.3f" % tuple(ds)

BEARINGS = (("bearing_in_a", 0, 12, 28, -19.5, -11.5), ("bearing_in_b", 0, 12, 28, 11.5, 19.5),
            ("bearing_out_a", 60, 15, 32, -20.5, -11.5), ("bearing_out_b", 60, 15, 32, 11.5, 20.5))
for n, x, bore, od, z0, z1 in BEARINGS:
    half = "housing_base" if z0 < 0 else "housing_cover"

    @check(n + "_dimensions")
    def _(n=n, x=x, bore=bore, od=od, z0=z0, z1=z1):
        want = math.pi * (od * od - bore * bore) / 4 * (z1 - z0); b = box_of(n)
        ok = near(b.min.Z, z0, 0.02) and near(b.max.Z, z1, 0.02) and near(b.min.X, x - od / 2, 0.02) and near(b.max.X, x + od / 2, 0.02) and abs(parts[n].volume - want) / want < 0.001
        return ok, "volume %.1f want %.1f, z %.2f..%.2f" % (parts[n].volume, want, b.min.Z, b.max.Z)

    @check(n + "_seat")
    def _(x=x, od=od, z0=z0, z1=z1, half=half):
        out = filled(parts[half], ring(x, 0, od / 2 + 0.02, od / 2 + 1.0, z0 + 0.05, z1 - 0.05)); inn = vol(parts[half], ring(x, 0, 0.5, od / 2 - 0.02, z0 + 0.05, z1 - 0.05))
        return out >= 0.95 and inn < 0.05, "material around seat %.3f (need 0.95), material inside seat %.3f mm3" % (out, inn)

    @check(n + "_shoulder")
    def _(x=x, od=od, z0=z0, z1=z1, half=half):
        a, b = ((z0 - 0.5, z0 - 0.02) if z0 < 0 else (z1 + 0.02, z1 + 0.5))
        f = filled(parts[half], ring(x, 0, od / 2 - 1.5, od / 2 - 0.1, a, b))
        return f >= 0.9, "shoulder material behind the outer face %.3f (need 0.9)" % f


@check("housing_split_and_faces")
def _():
    a, b = box_of("housing_base"), box_of("housing_cover"); gap = parts["housing_base"].distance_to(parts["housing_cover"])
    return near(a.max.Z, 0, 0.001) and near(b.min.Z, 0, 0.001) and near(a.min.Z, -26) and near(b.max.Z, 26) and gap <= 0.001, "base z %.3f..%.3f cover z %.3f..%.3f gap %.4f" % (a.min.Z, a.max.Z, b.min.Z, b.max.Z, gap)


for g in ("pinion", "gear"):
    @check(g + "_housing_clearance")
    def _(g=g):
        ds = [parts[g].distance_to(parts[h]) for h in ("housing_base", "housing_cover")]
        return min(ds) >= 1.999, "distance to base %.3f, cover %.3f" % tuple(ds)


def holes(part, radius):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    found = []
    for f in part.faces():
        s = BRepAdaptor_Surface(f.wrapped)
        if s.GetType() != GeomAbs_Cylinder:
            continue
        cy = s.Cylinder(); d = cy.Axis().Direction(); p = cy.Location()
        if abs(cy.Radius() - radius) > 0.011 or abs(abs(d.Z()) - 1) > 1e-6:
            continue
        b = f.bounding_box()
        hit = next((h for h in found if math.hypot(h[0] - p.X(), h[1] - p.Y()) < 0.05), None)
        if hit:
            hit[2], hit[3] = min(hit[2], b.min.Z), max(hit[3], b.max.Z)
        else:
            found.append([p.X(), p.Y(), b.min.Z, b.max.Z])
    return found


@check("bolt_holes_six_in_each_half_and_coaxial")
def _():
    c, b = holes(parts["housing_cover"], 2.75), holes(parts["housing_base"], 2.1)
    match = all(any(math.hypot(x - u, y - v) <= 0.05 for u, v, *_r in b) for x, y, *_s in c)
    return len(c) == 6 and len(b) == 6 and match, "cover %d, base %d, coaxial %s" % (len(c), len(b), match)


@check("bolt_holes_depth_and_wall")
def _():
    c, b = holes(parts["housing_cover"], 2.75), holes(parts["housing_base"], 2.1); bad = []
    if len(c) != 6 or len(b) != 6:
        return False, "needs six holes in each half first"
    for x, y, z0, z1 in b:
        if vol(parts["housing_base"], ring(x, y, 0, 2.05, -10, -0.01)) > 0.01:
            bad.append("base hole (%.1f,%.1f) shallower than 10" % (x, y))
        if filled(parts["housing_base"], ring(x, y, 2.15, 3.6, -9.9, -0.05)) < 0.99:
            bad.append("base hole (%.1f,%.1f) wall < 1.5" % (x, y))
    for x, y, z0, z1 in c:
        if z0 > 0.01 or vol(parts["housing_cover"], ring(x, y, 0, 2.7, 0.01, 30)) > 0.01:
            bad.append("cover hole (%.1f,%.1f) not a through hole from z=0" % (x, y))
        if filled(parts["housing_cover"], ring(x, y, 2.8, 4.25, 0.05, z1 - 0.05)) < 0.99:
            bad.append("cover hole (%.1f,%.1f) wall < 1.5" % (x, y))
    return not bad, "; ".join(bad) or "ok"


@check("no_two_parts_share_volume")
def _():
    if len(parts) < len(NAMES):
        return False, "missing parts: %s" % ", ".join(sorted(set(NAMES) - set(parts)))
    bad = []
    for i, a in enumerate(NAMES):
        for b in NAMES[i + 1:]:
            v = vol(parts[a], parts[b])
            if v > (0.5 if {a, b} == {"pinion", "gear"} else 0.01):
                bad.append("%s/%s %.2f" % (a, b, v))
    return not bad, "; ".join(bad) or "ok"


print("GRADE " + json.dumps({"passed": sum(r["ok"] for r in results), "total": len(results), "results": results}))
