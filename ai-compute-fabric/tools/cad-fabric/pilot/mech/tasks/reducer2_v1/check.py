"""Grader for spec.md. Reads the exported BREPs and the declared PARAMS, measures on the OpenCascade kernel. -> "GRADE {json}" on stdout."""
import glob, json, math, os, sys
import build123d as bd
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.GProp import GProp_GProps

SHAFTS = {"in": ["gear_1"], "mid": ["gear_2", "gear_3"], "out": ["gear_4"]}
STAGE_OF = {"gear_1": ("stage1", "z_pinion", "in"), "gear_2": ("stage1", "z_wheel", "mid"), "gear_3": ("stage2", "z_pinion", "mid"), "gear_4": ("stage2", "z_wheel", "out")}
BRGS = ["in_a", "in_b", "mid_a", "mid_b", "out_a", "out_b"]
NAMES = ["shaft_in", "shaft_mid", "shaft_out", "gear_1", "gear_2", "gear_3", "gear_4", "key_1", "key_2", "key_3", "key_4"] + ["bearing_" + b for b in BRGS] + ["housing_base", "housing_cover"]
CATALOG = {"6001": (12, 28, 8, 5.40), "6201": (12, 32, 10, 7.28), "6002": (15, 32, 9, 5.85), "6202": (15, 35, 11, 8.06), "6003": (17, 35, 10, 6.37), "6203": (17, 40, 12, 9.95),
           "6004": (20, 42, 12, 9.95), "6204": (20, 47, 14, 13.5), "6005": (25, 47, 12, 11.9), "6205": (25, 52, 15, 14.8), "6006": (30, 55, 13, 13.8), "6206": (30, 62, 16, 20.3)}
KEYS = [(10, 12, 4, 4, 2.5), (12, 17, 5, 5, 3.0), (17, 22, 6, 6, 3.5), (22, 30, 8, 7, 4.0), (30, 38, 10, 8, 5.0)]
P_KW, N1, RATIO = 0.55, 1400.0, 12.5

d = sys.argv[1]
parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(d, "*.brep"))}
spacers = sorted(n for n in parts if n.startswith("spacer_"))
try:
    PAR = json.load(open(os.path.join(d, "params.json"))) or {}
except Exception:                                                                # noqa: BLE001
    PAR = {}
results = []


def check(name, fn):
    try:
        ok, detail = fn()
    except Exception as e:                                                      # noqa: BLE001
        ok, detail = False, "cannot judge: %s: %s" % (type(e).__name__, str(e)[:120])
    results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:240]})


def vol(a, b):
    p = GProp_GProps(); BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(a.wrapped, b.wrapped).Shape(), p); return abs(p.Mass())


def length_inside(p0, p1, solid):
    e = bd.Edge.make_line(p0, p1); p = GProp_GProps(); BRepGProp.LinearProperties_s(BRepAlgoAPI_Common(e.wrapped, solid.wrapped).Shape(), p); return p.Mass()


def ring(c, r0, r1, z0, z1, turn=0.0):
    s = bd.Cylinder(r1, z1 - z0)
    if r0 > 0:
        s = s - bd.Cylinder(r0, z1 - z0)
    return bd.Pos(c[0], c[1], (z0 + z1) / 2) * (bd.Rot(0, 0, turn) * s)


def bb(n):
    return parts[n].bounding_box()


def near(a, b, t=0.05):
    return abs(a - b) <= t


def axis(s):
    return (float(PAR["axes"][s][0]), float(PAR["axes"][s][1]))


def stage(k):
    s = PAR[k]; return float(s["module"]), int(s["z_pinion"]), int(s["z_wheel"]), float(s["face_width"]), float(s["z_center"])


def torque(shaft):
    """N*mm"""
    t = 9550 * P_KW / N1 * 1000; i1 = stage("stage1")[2] / stage("stage1")[1]; i2 = stage("stage2")[2] / stage("stage2")[1]
    return t * {"in": 1, "mid": i1, "out": i1 * i2}[shaft]


def rpm(shaft):
    i1 = stage("stage1")[2] / stage("stage1")[1]; i2 = stage("stage2")[2] / stage("stage2")[1]
    return N1 / {"in": 1, "mid": i1, "out": i1 * i2}[shaft]


def shaft_dia(s, z):
    a = axis(s); r = parts["shaft_" + s] & ring(a, 0, 200, z - 0.1, z + 0.1)
    solids = [x for y in (r if isinstance(r, (list, tuple)) else [r]) for x in y.solids()] if r is not None else []
    if not solids:
        return 0.0
    b = bd.Compound(solids).bounding_box(); return max(b.size.X, b.size.Y)


def housing_vol(region):
    return vol(parts["housing_base"], region) + vol(parts["housing_cover"], region)


def housing_box():
    a, b = bb("housing_base"), bb("housing_cover")
    return (min(a.min.X, b.min.X), max(a.max.X, b.max.X), min(a.min.Y, b.min.Y), max(a.max.Y, b.max.Y), min(a.min.Z, b.min.Z), max(a.max.Z, b.max.Z))


def gear_info(g):
    k, zk, s = STAGE_OF[g]; m, zp, zw, fw, zc = stage(k); z = zp if zk == "z_pinion" else zw
    return m, z, fw, zc, s, axis(s)


def spacers_on(s):
    a = axis(s)
    return [n for n in spacers if near((bb(n).min.X + bb(n).max.X) / 2, a[0], 0.1) and near((bb(n).min.Y + bb(n).max.Y) / 2, a[1], 0.1)]


# ---- declared design and parts
def c_params():
    for k in ("stage1", "stage2"):
        stage(k)
    for s in SHAFTS:
        axis(s)
    assert all(PAR["bearings"][b] in CATALOG for b in BRGS), "unknown bearing designation"
    float(PAR["split_z"]); return True, "ok"


check("params_declared", c_params)
for n in NAMES:
    check("part_%s_one_valid_solid" % n, lambda n=n: (len(parts[n].solids()) == 1 and parts[n].is_valid and parts[n].volume > 0, "solids=%d valid=%s" % (len(parts[n].solids()), parts[n].is_valid)))


def c_spacers():
    homeless = [n for n in spacers if not any(n in spacers_on(s) for s in SHAFTS)]
    bad = [n for n in spacers if len(parts[n].solids()) != 1 or not parts[n].is_valid]
    other = sorted(set(parts) - set(NAMES) - set(spacers))
    return not (homeless or bad or other), "off-axis %s invalid %s unknown parts %s" % (homeless, bad, other)


check("spacers_valid_and_on_a_shaft", c_spacers)


# ---- design calculations
def c_ratio():
    a, b = stage("stage1"), stage("stage2"); i = a[2] / a[1] * b[2] / b[1]
    return abs(i - RATIO) / RATIO <= 0.03 + 1e-9, "i = %.3f" % i


check("total_ratio", c_ratio)
check("stage_ratios", lambda: (all(2 - 1e-9 <= stage(k)[2] / stage(k)[1] <= 5 + 1e-9 for k in ("stage1", "stage2")), [round(stage(k)[2] / stage(k)[1], 3) for k in ("stage1", "stage2")]))
for k, (pin, wheel) in (("stage1", ("in", "mid")), ("stage2", ("mid", "out"))):
    def c_rules(k=k):
        m, zp, zw, fw, _zc = stage(k)
        return m in (1.5, 2.0, 2.5, 3.0) and min(zp, zw) >= 17 and 8 * m - 1e-6 <= fw <= 12 * m + 1e-6, "m=%s z=%d/%d b=%s" % (m, zp, zw, fw)

    def c_centre(k=k, pin=pin, wheel=wheel):
        m, zp, zw, _fw, _zc = stage(k); a, b = axis(pin), axis(wheel); dist = math.hypot(a[0] - b[0], a[1] - b[1])
        return near(dist, m * (zp + zw) / 2, 0.01), "axes %.3f apart, need %.3f" % (dist, m * (zp + zw) / 2)

    def c_bend(k=k, pin=pin):
        m, zp, _zw, fw, _zc = stage(k); ft = 2 * torque(pin) / (m * zp); s = 1.5 * ft / (fw * m * (0.484 - 2.87 / zp))
        return s <= 60.0, "pinion bending %.1f MPa (limit 60)" % s

    check(k + "_gear_rules", c_rules); check(k + "_centre_distance", c_centre); check(k + "_pinion_bending", c_bend)

for s, gs in SHAFTS.items():
    def c_strength(s=s, gs=gs):
        need = (16 * torque(s) / (math.pi * 20)) ** (1 / 3); zs = [gear_info(g)[3] for g in gs]
        if s != "mid":
            b, h = bb("shaft_" + s), housing_box()
            zs.append(b.max.Z - 0.3 if b.max.Z - h[5] > h[4] - b.min.Z else b.min.Z + 0.3)
        lo, hi = min(zs), max(zs); n = int((hi - lo) / 2) + 2
        worst = min(shaft_dia(s, lo + (hi - lo) * i / (n - 1)) for i in range(n))
        return worst >= need - 0.01, "smallest diameter %.2f, need %.2f" % (worst, need)

    check("shaft_%s_torsion_diameter" % s, c_strength)

for code in BRGS:
    def c_life(code=code):
        s, side = code.split("_"); n = "bearing_" + code; other = "bearing_%s_%s" % (s, "b" if side == "a" else "a")
        zt = (bb(n).min.Z + bb(n).max.Z) / 2; zo = (bb(other).min.Z + bb(other).max.Z) / 2; load = 0.0
        for g in SHAFTS[s]:
            k = STAGE_OF[g][0]; m, zp, _zw, _fw, zc = stage(k); pin = "in" if k == "stage1" else "mid"
            assert min(zt, zo) < zc < max(zt, zo) and (zt < zc) == (side == "a"), "bearing a must be below and b above every gear"
            load += 2 * torque(pin) / (m * zp) / math.cos(math.radians(20)) * abs(zo - zc) / abs(zo - zt)
        load *= 1.5; c = CATALOG[PAR["bearings"][code]][3]; life = (c * 1000 / load) ** 3 * 1e6 / (60 * rpm(s))
        return life >= 20000, "F=%.0f N, life %.0f h" % (load, life)

    check("bearing_%s_life" % code, c_life)


def c_envelope():
    h = housing_box(); x, y, z = h[1] - h[0], h[3] - h[2], h[5] - h[4]
    return max(x, y) <= 320.01 and min(x, y) <= 220.01 and z <= 120.01, "%.1f x %.1f x %.1f" % (x, y, z)


check("housing_envelope", c_envelope)

# ---- gear geometry
for g in STAGE_OF:
    def pieces_at(g, r, turn):
        m, z, fw, zc, _s, a = gear_info(g); res = parts[g] & ring(a, r - 0.01, r + 0.01, zc - fw / 2, zc + fw / 2, turn)
        return [x for y in (res if isinstance(res, (list, tuple)) else [res]) for x in y.solids()] if res is not None else []

    def thick(r, g=g, pieces_at=pieces_at):
        m, z, fw, _zc, _s, _a = gear_info(g); ps = pieces_at(g, r, 0.0); ps2 = pieces_at(g, r, 180.0 / z + 0.37)
        return min(len(ps), len(ps2)), sum(p.volume for p in ps) / (z * fw * 0.02)

    def c_face(g=g):
        _m, _z, fw, zc, _s, _a = gear_info(g); b = bb(g)
        return near(b.min.Z, zc - fw / 2) and near(b.max.Z, zc + fw / 2), "z %.3f..%.3f" % (b.min.Z, b.max.Z)

    def c_tip(g=g):
        m, z, fw, zc, _s, a = gear_info(g); ra = m * (z + 2) / 2
        out = vol(parts[g], ring(a, ra + 0.03, ra + 3, zc - fw, zc + fw)); at = vol(parts[g], ring(a, ra - 0.1, ra, zc - fw / 2, zc + fw / 2))
        return out < 0.01 and at > 0.1, "outside=%.3f at_tip=%.3f (expected diameter %.2f)" % (out, at, 2 * ra)

    def c_count(g=g, thick=thick):
        m, z = gear_info(g)[:2]; c = thick(m * z / 2)[0]
        return c == z, "teeth cut by the pitch circle: %d, declared %d" % (c, z)

    def c_pitch(g=g, thick=thick):
        m, z = gear_info(g)[:2]; s = thick(m * z / 2)[1]; nom = math.pi * m / 2
        return nom - 0.35 <= s <= nom + 0.02, "arc thickness at pitch circle %.3f (nominal %.3f)" % (s, nom)

    def c_involute(g=g, thick=thick):
        m, z = gear_info(g)[:2]; alpha = math.radians(20); rp = m * z / 2; rb = rp * math.cos(alpha); inv = lambda a: math.tan(a) - a
        sp = thick(rp)[1]; out = []
        for r in (rp + 0.7 * m, max(rp - 0.45 * m, rb + 0.12 * m)):
            want = r * (sp / rp + 2 * (inv(alpha) - inv(math.acos(rb / r)))); got = thick(r)[1]
            out.append((abs(got - want), "r=%.2f got %.3f want %.3f" % (r, got, want)))
        return all(e <= 0.08 for e, _d in out), "; ".join(x for _e, x in out)

    def c_bore(g=g):
        _m, _z, fw, zc, s, a = gear_info(g); ds = shaft_dia(s, zc)
        inside = vol(parts[g], ring(a, 0, ds / 2 - 0.02, zc - fw / 2, zc + fw / 2)); fill = ring(a, ds / 2 + 0.02, ds / 2 + 0.6, zc - fw / 2 + 0.1, zc + fw / 2 - 0.1); f = vol(parts[g], fill) / fill.volume
        return ds > 5 and inside < 0.05 and f >= 0.7, "shaft %.2f, gear material inside it %.3f mm3, filled just outside %.3f" % (ds, inside, f)

    for nm, fn in (("face_width", c_face), ("tip_diameter", c_tip), ("tooth_count", c_count), ("pitch_thickness", c_pitch), ("involute_flank", c_involute), ("bore_fits_shaft", c_bore)):
        check("%s_%s" % (g, nm), fn)

for k, pg, wg in (("stage1", "gear_1", "gear_2"), ("stage2", "gear_3", "gear_4")):
    def c_mesh(k=k, pg=pg, wg=wg):
        _m, zp, zw, _fw, _zc = stage(k); a, b = gear_info(pg)[5], gear_info(wg)[5]; worst_v = worst_d = 0.0
        for i in range(10):
            t = i * 36.0 / zp
            p = parts[pg].rotate(bd.Axis((a[0], a[1], 0), (0, 0, 1)), t); w = parts[wg].rotate(bd.Axis((b[0], b[1], 0), (0, 0, 1)), -t * zp / zw)
            worst_v = max(worst_v, vol(p, w)); worst_d = max(worst_d, p.distance_to(w))
        return worst_v <= 0.5 and worst_d <= 0.3, "max overlap %.3f mm3, max gap %.3f mm over one pitch" % (worst_v, worst_d)

    check(k + "_mesh_while_turning", c_mesh)

# ---- bearings
for code in BRGS:
    def c_dim(code=code):
        s, _side = code.split("_"); n = "bearing_" + code; bd_, od, w, _c = CATALOG[PAR["bearings"][code]]; a = axis(s); b = bb(n)
        want = math.pi * (od * od - bd_ * bd_) / 4 * w; ds = shaft_dia(s, (b.min.Z + b.max.Z) / 2)
        ok = near(b.size.Z, w) and near(b.min.X, a[0] - od / 2) and near(b.max.Y, a[1] + od / 2) and abs(parts[n].volume - want) / want < 0.001 and near(ds, bd_)
        return ok, "volume %.1f want %.1f, width %.2f, shaft %.2f for bore %d" % (parts[n].volume, want, b.size.Z, ds, bd_)

    def c_seat(code=code):
        s, _side = code.split("_"); a = axis(s); od = CATALOG[PAR["bearings"][code]][1]; b = bb("bearing_" + code)
        r = ring(a, od / 2 + 0.02, od / 2 + 1.0, b.min.Z + 0.05, b.max.Z - 0.05); out = housing_vol(r) / r.volume
        inn = housing_vol(ring(a, 0.5, od / 2 - 0.02, b.min.Z + 0.05, b.max.Z - 0.05))
        return out >= 0.95 and inn < 0.05, "material around seat %.3f (need 0.95), material inside seat %.3f mm3" % (out, inn)

    def c_shoulder(code=code):
        s, side = code.split("_"); a = axis(s); od = CATALOG[PAR["bearings"][code]][1]; b = bb("bearing_" + code)
        z0, z1 = (b.min.Z - 0.5, b.min.Z - 0.02) if side == "a" else (b.max.Z + 0.02, b.max.Z + 0.5)
        r = ring(a, od / 2 - 1.5, od / 2 - 0.1, z0, z1); f = housing_vol(r) / r.volume
        return f >= 0.9, "shoulder material behind the outer face %.3f (need 0.9)" % f

    check("bearing_%s_dimensions" % code, c_dim); check("bearing_%s_seat" % code, c_seat); check("bearing_%s_shoulder" % code, c_shoulder)

# ---- shafts
for s, gs in SHAFTS.items():
    def c_span(s=s):
        a = axis(s); b = bb("shaft_" + s); lo, hi = bb("bearing_%s_a" % s), bb("bearing_%s_b" % s)
        ok = near((b.min.X + b.max.X) / 2, a[0], 0.1) and near((b.min.Y + b.max.Y) / 2, a[1], 0.1) and b.min.Z <= lo.min.Z + 0.05 and b.max.Z >= hi.max.Z - 0.05
        return ok, "shaft z %.2f..%.2f, bearings %.2f..%.2f" % (b.min.Z, b.max.Z, lo.min.Z, hi.max.Z)

    def c_end(s=s):
        b = bb("shaft_" + s); h = housing_box(); stick = max(b.max.Z - h[5], h[4] - b.min.Z)
        if s == "mid":
            return b.max.Z <= h[5] + 0.001 and b.min.Z >= h[4] - 0.001, "protrudes %.2f (must stay inside)" % max(stick, 0)
        need = 25 if s == "in" else 30
        return stick >= need - 0.001, "protrudes %.2f, need %d" % (stick, need)

    def c_clear(s=s):
        ds = [parts["shaft_" + s].distance_to(parts[h]) for h in ("housing_base", "housing_cover")]
        return min(ds) >= 0.249, "distance to base %.3f, cover %.3f" % tuple(ds)

    check("shaft_%s_axis_and_span" % s, c_span); check("shaft_%s_end" % s, c_end); check("shaft_%s_clear_of_housing" % s, c_clear)

# ---- keys
for i, g in enumerate(STAGE_OF, 1):
    key = "key_%d" % i

    def local_key(g=g, key=key):
        a = gear_info(g)[5]; c = parts[key].center(bd.CenterOf.MASS); th = math.degrees(math.atan2(c.Y - a[1], c.X - a[0]))
        return bd.Pos(a[0], a[1], 0) * (bd.Rot(0, 0, -th) * (bd.Pos(-a[0], -a[1], 0) * parts[key])), a

    def c_key(g=g, key=key, local_key=local_key):
        _m, _z, fw, zc, s, _a = gear_info(g); ds = shaft_dia(s, zc); row = next(r for r in KEYS if r[0] < ds <= r[1] + 1e-6 or (r[0] == 10 and near(ds, 10)))
        _lo, _hi, w, h, t1 = row; k, a = local_key(); b = k.bounding_box(); L = b.size.Z
        ok = near(b.size.Y, w) and near(b.size.X, h) and near((b.min.Y + b.max.Y) / 2, a[1]) and near(b.min.X - a[0], ds / 2 - t1, 0.15) \
            and 0.8 * fw - 0.01 <= L <= fw + 0.01 and b.min.Z >= zc - fw / 2 - 0.05 and b.max.Z <= zc + fw / 2 + 0.05 and parts[key].volume >= 0.9 * w * h * L
        return ok, "radial %.2f width %.2f length %.2f inner radius %.2f; table for d=%.1f: %dx%d, inner radius %.2f" % (b.size.X, b.size.Y, L, b.min.X - a[0], ds, w, h, ds / 2 - t1)

    def c_lock(g=g, key=key):
        s, a = gear_info(g)[4:6]; ax = bd.Axis((a[0], a[1], 0), (0, 0, 1)); out = {}
        for what in (g, "shaft_" + s):
            out[what] = min(vol(parts[what].rotate(ax, t), parts[key]) for t in (2.0, -2.0))
        return min(out.values()) > 0.02, "overlap with the key after turning 2 deg: %s (0 means free to turn)" % {k: round(v, 3) for k, v in out.items()}

    def c_hub(g=g, local_key=local_key):
        m, z, fw, zc, _s, a = gear_info(g); rf = m * (z - 2.5) / 2; k, _a = local_key(); top = k.bounding_box().max.X - a[0]
        r = ring(a, rf - 1.5 * m, rf - 0.05, zc - fw / 2 + 0.05, zc + fw / 2 - 0.05); f = vol(parts[g], r) / r.volume
        return rf - top >= 1.5 * m - 0.01 and f >= 0.995, "root radius %.2f, key outer radius %.2f, hub ring filled %.4f" % (rf, top, f)

    check(key + "_size_and_seat", c_key); check(key + "_locks_gear_and_shaft", c_lock); check(g + "_hub_wall_over_keyway", c_hub)


# ---- axial location and assembly
def located(s, own, a, bore_r, face, sign):
    z0, z1 = sorted((face + sign * 0.1, face + sign * 0.3)); r = ring(a, bore_r + 0.1, bore_r + 1.0, z0, z1)
    others = ["shaft_" + s] + spacers_on(s) + [x for x in SHAFTS[s] + ["bearing_%s_a" % s, "bearing_%s_b" % s] if x != own]
    return sum(vol(parts[x], r) for x in others if x in parts) / r.volume


for g in STAGE_OF:
    def c_loc(g=g):
        _m, _z, _fw, zc, s, a = gear_info(g); ds = shaft_dia(s, zc); b = bb(g)
        lo, hi = located(s, g, a, ds / 2, b.min.Z, -1), located(s, g, a, ds / 2, b.max.Z, 1)
        return lo >= 0.25 and hi >= 0.25, "covered below %.2f, above %.2f (need 0.25)" % (lo, hi)

    check(g + "_located_both_faces", c_loc)
for code in BRGS:
    def c_inner(code=code):
        s, side = code.split("_"); n = "bearing_" + code; a = axis(s); r = CATALOG[PAR["bearings"][code]][0] / 2; b = bb(n)
        f = located(s, n, a, r, b.max.Z if side == "a" else b.min.Z, 1 if side == "a" else -1)
        return f >= 0.25, "inner ring face towards the gears covered %.2f (need 0.25)" % f

    check("bearing_%s_inner_located" % code, c_inner)


def coaxial_radius(n, a):
    found = []
    for f in parts[n].faces():
        su = BRepAdaptor_Surface(f.wrapped)
        if su.GetType() == GeomAbs_Cylinder:
            cy = su.Cylinder(); p = cy.Location()
            if abs(abs(cy.Axis().Direction().Z()) - 1) < 1e-6 and math.hypot(p.X() - a[0], p.Y() - a[1]) < 0.05:
                found.append(cy.Radius())
    return min(found)


for s, gs in SHAFTS.items():
    def c_slide(s=s, gs=gs):
        a = axis(s); sb = bb("shaft_" + s); stuck = []
        for n in gs + ["bearing_%s_a" % s, "bearing_%s_b" % s] + spacers_on(s):
            if n in gs:
                r = shaft_dia(s, gear_info(n)[3]) / 2
            elif n.startswith("bearing_"):
                r = CATALOG[PAR["bearings"][n[8:]]][0] / 2
            else:
                r = coaxial_radius(n, a)
            b = bb(n)
            up = vol(parts["shaft_" + s], ring(a, r + 0.02, 200, b.min.Z, sb.max.Z + 1)); down = vol(parts["shaft_" + s], ring(a, r + 0.02, 200, sb.min.Z - 1, b.max.Z))
            if min(up, down) > 0.5:
                stuck.append(n)
        return not stuck, "cannot be slid on from either end: %s" % stuck

    check("shaft_%s_parts_slide_on" % s, c_slide)


# ---- housing
def c_split():
    z = float(PAR["split_z"]); a, b = bb("housing_base"), bb("housing_cover"); gap = parts["housing_base"].distance_to(parts["housing_cover"])
    return near(a.max.Z, z, 0.001) and near(b.min.Z, z, 0.001) and gap <= 0.001, "base top %.3f cover bottom %.3f gap %.4f" % (a.max.Z, b.min.Z, gap)


check("housing_split", c_split)
for g in STAGE_OF:
    def c_gclear(g=g):
        ds = [parts[g].distance_to(parts[h]) for h in ("housing_base", "housing_cover")]
        return min(ds) >= 2.999, "distance to base %.3f, cover %.3f" % tuple(ds)

    def c_wall(g=g):
        m, z, _fw, zc, _s, a = gear_info(g); ra = m * (z + 2) / 2; zr = zc + 0.013; hs = (parts["housing_base"], parts["housing_cover"]); thin = []
        for i in range(36):
            t = math.radians(10 * i + 0.17); u = (math.cos(t), math.sin(t))
            got = sum(length_inside((a[0] + (ra + 0.1) * u[0], a[1] + (ra + 0.1) * u[1], zr), (a[0] + 600 * u[0], a[1] + 600 * u[1], zr), h) for h in hs)
            if got < 4.9:
                thin.append(10 * i)
        frac = [1.0, 1.0]
        for sign in ((-1, 1) if g in ("gear_2", "gear_4") else ()):
            good = 0
            for i in range(24):
                t = math.radians(15 * i + 0.31); p = (a[0] + 0.8 * ra * math.cos(t), a[1] + 0.8 * ra * math.sin(t))
                good += sum(length_inside((p[0], p[1], zc), (p[0], p[1], zc + sign * 400), h) for h in hs) >= 4.9
            frac[(sign + 1) // 2] = good / 24
        return not thin and min(frac) >= 0.7, "radial directions with less than 5: %s deg; axial coverage below %.2f above %.2f" % (thin[:8], frac[0], frac[1])

    check(g + "_housing_clearance", c_gclear); check(g + "_housing_wall", c_wall)


def holes(part, radius):
    found = []
    for f in part.faces():
        s = BRepAdaptor_Surface(f.wrapped)
        if s.GetType() != GeomAbs_Cylinder:
            continue
        cy = s.Cylinder(); p = cy.Location()
        if abs(cy.Radius() - radius) > 0.011 or abs(abs(cy.Axis().Direction().Z()) - 1) > 1e-6:
            continue
        b = f.bounding_box()
        hit = next((h for h in found if math.hypot(h[0] - p.X(), h[1] - p.Y()) < 0.05), None)
        if hit:
            hit[2], hit[3] = min(hit[2], b.min.Z), max(hit[3], b.max.Z)
        else:
            found.append([p.X(), p.Y(), b.min.Z, b.max.Z])
    return found


def c_bolts():
    c, b = holes(parts["housing_cover"], 3.3), holes(parts["housing_base"], 2.5)
    match = all(any(math.hypot(x - u, y - v) <= 0.05 for u, v, *_r in b) for x, y, *_s in c)
    return len(c) >= 6 and len(b) == len(c) and match, "cover %d, base %d, coaxial %s" % (len(c), len(b), match)


def c_bolt_depth():
    c, b = holes(parts["housing_cover"], 3.3), holes(parts["housing_base"], 2.5); z = float(PAR["split_z"]); top = housing_box()[5]; bad = []
    if len(c) < 6 or len(b) < 6:
        return False, "needs six holes in each half first"
    for x, y, _z0, _z1 in b:
        if vol(parts["housing_base"], ring((x, y), 0, 2.45, z - 12, z - 0.01)) > 0.01:
            bad.append("base hole (%.1f,%.1f) shallower than 12 from the split" % (x, y))
        r = ring((x, y), 2.55, 5.5, z - 11.9, z - 0.05)
        if vol(parts["housing_base"], r) / r.volume < 0.99:
            bad.append("base hole (%.1f,%.1f) material around < 3" % (x, y))
    for x, y, z0, z1 in c:
        if z0 > z + 0.01 or vol(parts["housing_cover"], ring((x, y), 0, 3.25, z + 0.01, top + 1)) > 0.01:
            bad.append("cover hole (%.1f,%.1f) not through from the split plane" % (x, y))
        r = ring((x, y), 3.35, 6.3, z + 0.05, z1 - 0.05)
        if vol(parts["housing_cover"], r) / r.volume < 0.99:
            bad.append("cover hole (%.1f,%.1f) material around < 3" % (x, y))
    return not bad, "; ".join(bad) or "ok"


check("bolt_holes_six_coaxial", c_bolts); check("bolt_holes_depth_and_wall", c_bolt_depth)


def c_overlap():
    if set(NAMES) - set(parts):
        return False, "missing parts: %s" % ", ".join(sorted(set(NAMES) - set(parts)))
    names = sorted(parts); boxes = {n: bb(n) for n in names}; bad = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            p, q = boxes[a], boxes[b]
            if p.min.X > q.max.X or q.min.X > p.max.X or p.min.Y > q.max.Y or q.min.Y > p.max.Y or p.min.Z > q.max.Z or q.min.Z > p.max.Z:
                continue
            v = vol(parts[a], parts[b])
            if v > (0.5 if {a, b} in ({"gear_1", "gear_2"}, {"gear_3", "gear_4"}) else 0.05):
                bad.append("%s/%s %.2f" % (a, b, v))
    return not bad, "; ".join(bad) or "ok"


check("no_two_parts_share_volume", c_overlap)
print("GRADE " + json.dumps({"passed": sum(r["ok"] for r in results), "total": len(results), "results": results}))
