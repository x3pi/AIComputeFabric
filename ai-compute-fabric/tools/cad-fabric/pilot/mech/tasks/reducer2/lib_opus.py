import math
import build123d as bd
from bd_warehouse.gear import SpurGear

# === EDIT THESE ===
P_KW = 0.75            # input power [kW]
N1 = 1400.0            # input speed [rpm]
RATIO = 10.0           # required total ratio n1/n3 (allowed +-3 %)
STAGE1 = {"module": 2.0, "z_pinion": 20, "z_wheel": 60, "face_width": 20.0}   # module in 1.5/2/2.5/3
STAGE2 = {"module": 2.5, "z_pinion": 18, "z_wheel": 60, "face_width": 25.0}
SHAFT_D = {"in": 12.0, "mid": 20.0, "out": 25.0}      # must be a bearing bore: 12/15/17/20/25/30
BEARING_CHOICE = {"in_a": "6001", "in_b": "6001", "mid_a": "6004", "mid_b": "6004",
                  "out_a": "6005", "out_b": "6005"}
# === END OF EDIT BLOCK (everything below is derived) ===

BEARINGS = {
    "6001": (12, 28, 8, 5.40), "6201": (12, 32, 10, 7.28), "6002": (15, 32, 9, 5.85),
    "6202": (15, 35, 11, 8.06), "6003": (17, 35, 10, 6.37), "6203": (17, 40, 12, 9.95),
    "6004": (20, 42, 12, 9.95), "6204": (20, 47, 14, 13.5), "6005": (25, 47, 12, 11.9),
    "6205": (25, 52, 15, 14.8), "6006": (30, 55, 13, 13.8), "6206": (30, 62, 16, 20.3),
}
KEY_TABLE = [(10, 12, (4, 4, 2.5)), (12, 17, (5, 5, 3.0)), (17, 22, (6, 6, 3.5)),
             (22, 30, (8, 7, 4.0)), (30, 38, (10, 8, 5.0))]   # d range -> b, h, t1
SH = ("in", "mid", "out")

# fixed rules / design constants (not duty dependent)
LIFE_H, SIGMA_ALLOW, TAU_ALLOW, KS = 20000.0, 60.0, 20.0, 1.5
Z_BOT = 0.0
SHOULDER_T = 5.0     # housing wall behind each bearing
AX_CLR = 5.0         # gear face to housing wall
STAGE_GAP = 3.0      # gear_2 to gear_3 on shaft_mid (spacer)
RAD_CLR = 4.0        # gear tip to housing wall
WALL = 8.0
FLANGE = 14.0
SEAT_RIM = 5.0       # wall material around a bearing seat
BASE_FL_T, COVER_FL_T, BOLT_DEPTH = 20.0, 12.0, 14.0
IN_PROTRUDE, OUT_PROTRUDE = 28.0, 32.0
MAX_LONG, MAX_SHORT, MAX_Z = 320.0, 220.0, 120.0
THIN = 0.12        # tooth thickness reduction at pitch circle per gear
KEY_SIDE = 0.02
KEY_TOP = 0.2


def _key_for(d):
    for lo, hi, v in KEY_TABLE:
        if lo < d <= hi:
            return v
    return None


def _spacer_od(sh):
    d = SHAFT_D[sh]
    Dmin = min(BEARINGS[BEARING_CHOICE[sh + "_a"]][1], BEARINGS[BEARING_CHOICE[sh + "_b"]][1])
    return round(2 * (d + 0.35 * (Dmin - d))) / 2


def _layout():
    s1, s2 = STAGE1, STAGE2
    m1, m2 = s1["module"], s2["module"]
    a1 = m1 * (s1["z_pinion"] + s1["z_wheel"]) / 2
    a2 = m2 * (s2["z_pinion"] + s2["z_wheel"]) / 2
    rt = {"gear_1": m1 * (s1["z_pinion"] + 2) / 2, "gear_2": m1 * (s1["z_wheel"] + 2) / 2,
          "gear_3": m2 * (s2["z_pinion"] + 2) / 2, "gear_4": m2 * (s2["z_wheel"] + 2) / 2}
    gax = {"gear_1": "in", "gear_2": "mid", "gear_3": "mid", "gear_4": "out"}
    BR = {k: BEARINGS[v] for k, v in BEARING_CHOICE.items()}
    Ba = max(BR[s + "_a"][2] for s in SH)
    Bb = max(BR[s + "_b"][2] for s in SH)
    wall_lo = Z_BOT + Ba + SHOULDER_T
    g1z0 = wall_lo + AX_CLR
    g1z1 = g1z0 + s1["face_width"]
    g3z0 = g1z1 + STAGE_GAP
    g3z1 = g3z0 + s2["face_width"]
    wall_hi = g3z1 + AX_CLR
    z_top = wall_hi + Bb + SHOULDER_T
    split = (wall_lo + wall_hi) / 2
    sp = {sh: _spacer_od(sh) for sh in SH}
    Dmax = {sh: max(BR[sh + "_a"][1], BR[sh + "_b"][1]) for sh in SH}
    need_io = max(rt["gear_4"] + sp["in"] / 2, rt["gear_1"] + sp["out"] / 2,
                  (Dmax["in"] + Dmax["out"]) / 2 + 1) + 2

    def geom(phi):
        ph = math.radians(phi)
        axes = {"in": (0.0, 0.0), "mid": (a1, 0.0),
                "out": (a1 + a2 * math.cos(ph), a2 * math.sin(ph))}
        circ = [(axes[gax[g]], rt[g]) for g in rt]
        cav = (min(p[0] - r for p, r in circ) - RAD_CLR, max(p[0] + r for p, r in circ) + RAD_CLR,
               min(p[1] - r for p, r in circ) - RAD_CLR, max(p[1] + r for p, r in circ) + RAD_CLR)
        seats = [(axes[s], Dmax[s] / 2 + SEAT_RIM) for s in SH]
        out = (min(cav[0] - WALL, min(p[0] - r for p, r in seats)),
               max(cav[1] + WALL, max(p[0] + r for p, r in seats)),
               min(cav[2] - WALL, min(p[1] - r for p, r in seats)),
               max(cav[3] + WALL, max(p[1] + r for p, r in seats)))
        size = (out[1] - out[0], out[3] - out[2] + 2 * FLANGE)
        return axes, cav, out, size

    best = None
    for phi in range(0, 181):
        axes, cav, out, size = geom(phi)
        if math.hypot(*axes["out"]) < need_io:
            continue
        over = max(0.0, max(size) - MAX_LONG) + max(0.0, min(size) - MAX_SHORT)
        if best is None or over < best[0] - 1e-9:
            best = (over, phi, axes, cav, out, size)
        if over == 0:
            break
    if best is None:
        best = (1e9, 0) + geom(0)
    over, phi, axes, cav, out, size = best
    return dict(a1=a1, a2=a2, rt=rt, wall_lo=wall_lo, wall_hi=wall_hi, z_top=z_top, split=split,
                zc1=(g1z0 + g1z1) / 2, zc2=(g3z0 + g3z1) / 2, g1z=(g1z0, g1z1), g3z=(g3z0, g3z1),
                sp=sp, need_io=need_io, phi=float(phi), axes=axes, cav=cav, out=out, size=size,
                over=over)


LAY = _layout()
PARAMS = {
    "stage1": {**STAGE1, "z_center": LAY["zc1"]},
    "stage2": {**STAGE2, "z_center": LAY["zc2"]},
    "axes": {k: [v[0], v[1]] for k, v in LAY["axes"].items()},
    "bearings": dict(BEARING_CHOICE),
    "split_z": LAY["split"],
}


def _cyl(r, z0, z1, x=0.0, y=0.0):
    return bd.Pos(x, y, z0) * bd.Cylinder(r, z1 - z0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))


def _box(x0, x1, y0, y1, z0, z1):
    return bd.Pos(x0, y0, z0) * bd.Box(x1 - x0, y1 - y0, z1 - z0, align=(bd.Align.MIN,) * 3)


def _ring(ri, ro, z0, z1, x, y):
    return _cyl(ro, z0, z1, x, y) - _cyl(ri, z0 - 1, z1 + 1, x, y)


def _solids(r):
    if r is None:
        return []
    if isinstance(r, (list, tuple)):
        out = []
        for x in r:
            out += list(x.solids())
        return out
    return list(r.solids())


def _one(shape, label):
    s = _solids(shape)
    assert len(s) == 1, f"{label}: boolean gave {len(s)} solids (expected 1) - internal geometry error"
    s = s[0]
    s.label = label
    return s


def _overlap(a, b):
    return sum(s.volume for s in _solids(a.intersect(b)))


def _tooth_form(m, z, b):
    g = SpurGear(m, z, 20, b).solids()[0]
    g = bd.Pos(0, 0, -g.bounding_box().min.Z) * g
    rp = m * z / 2
    d = math.degrees(THIN / 2 / rp)
    th = _solids((bd.Rot(0, 0, d) * g).intersect(bd.Rot(0, 0, -d) * g))
    assert len(th) == 1, f"thinning gear m={m} z={z} gave {len(th)} solids - internal"
    g = th[0]
    rtip = max(math.hypot(v.X, v.Y) for v in g.vertices())
    rroot = min(math.hypot(v.X, v.Y) for v in g.vertices())
    print(f"gear m={m} z={z}: tip r={rtip:.4f} (nom {m*(z+2)/2}), root r={rroot:.4f} (nom {m*(z-2.5)/2})")
    assert rtip <= m * (z + 2) / 2 + 0.03, f"gear m={m} z={z}: tip r {rtip:.3f} > {m*(z+2)/2+0.03:.3f}"
    p = 360.0 / z
    n = 180
    ins = []
    for k in range(n):
        a = math.radians(k * p / n)
        ins.append(g.is_inside(bd.Vector(rp * math.cos(a), rp * math.sin(a), b / 2)))
    k0 = next(k for k in range(n) if ins[k] and not ins[k - 1])
    L = 0
    while ins[(k0 + L) % n]:
        L += 1
    centre = (k0 + (L - 1) / 2) * p / n
    thick = L * p / n * math.pi / 180 * rp
    print(f"   tooth centre {centre:.3f} deg, pitch thickness ~{thick:.3f} (nom {math.pi*m/2:.3f})")
    return g, centre


def build():
    s1, s2 = PARAMS["stage1"], PARAMS["stage2"]
    ax = PARAMS["axes"]
    split = PARAMS["split_z"]
    rt = LAY["rt"]
    WALL_IN_LO, WALL_IN_HI, Z_TOP = LAY["wall_lo"], LAY["wall_hi"], LAY["z_top"]
    cav, outer = LAY["cav"], LAY["out"]
    print(f"layout: phi={LAY['phi']} deg, axes={ax}, z: wall_lo={WALL_IN_LO} wall_hi={WALL_IN_HI} "
          f"top={Z_TOP} split={split}, zc1={s1['z_center']} zc2={s2['z_center']}")

    # ---------- design checks ----------
    for nm, st in (("STAGE1", s1), ("STAGE2", s2)):
        m = st["module"]
        assert m in (1.5, 2.0, 2.5, 3.0), f"{nm}['module']={m}: use one of 1.5, 2, 2.5, 3"
        for k in ("z_pinion", "z_wheel"):
            assert st[k] >= 17, f"{nm}['{k}']={st[k]} < 17: increase it to >= 17"
        r = st["z_wheel"] / st["z_pinion"]
        assert 2 <= r <= 5, f"{nm} ratio {r:.3f} outside 2..5: change {nm}['z_wheel'] (now {st['z_wheel']}) " \
                            f"to {math.ceil(2*st['z_pinion'])}..{math.floor(5*st['z_pinion'])}"
        b = st["face_width"]
        assert 8 * m <= b <= 12 * m, f"{nm}['face_width']={b} must be within 8m..12m = {8*m}..{12*m}"
    T1 = 9550 * P_KW / N1 * 1000
    i1 = s1["z_wheel"] / s1["z_pinion"]
    i2 = s2["z_wheel"] / s2["z_pinion"]
    T2, T3 = T1 * i1, T1 * i1 * i2
    n2, n3 = N1 / i1, N1 / i1 / i2
    print(f"T1={T1:.0f} T2={T2:.0f} T3={T3:.0f} Nmm, i={i1*i2:.4f} (target {RATIO})")
    zw2_sug = round(RATIO / i1 * s2["z_pinion"])
    assert abs(i1 * i2 - RATIO) / RATIO <= 0.03, \
        f"total ratio {i1*i2:.3f} outside RATIO {RATIO}+-3% [{0.97*RATIO:.3f},{1.03*RATIO:.3f}]: " \
        f"{'decrease' if i1*i2 > RATIO else 'increase'} STAGE2['z_wheel'] (now {s2['z_wheel']}, try {zw2_sug}) " \
        f"or STAGE1['z_wheel']"
    for nm, st, T in (("STAGE1", s1, T1), ("STAGE2", s2, T2)):
        m, zp, b = st["module"], st["z_pinion"], st["face_width"]
        Ft = 2 * T / (m * zp)
        Y = 0.484 - 2.87 / zp
        sig = KS * Ft / (b * m * Y)
        breq = KS * Ft / (SIGMA_ALLOW * m * Y)
        print(f"{nm} bending sigma = {sig:.1f} MPa (b needed {breq:.1f})")
        assert sig <= SIGMA_ALLOW, \
            f"{nm} pinion bending {sig:.1f} > {SIGMA_ALLOW} MPa: increase {nm}['face_width'] from {b} to >= " \
            f"{breq:.1f} (max 12m={12*m}); if above max, increase {nm}['module'] or z_pinion"
    for k, T in (("in", T1), ("mid", T2), ("out", T3)):
        dmin = (16 * T / (math.pi * TAU_ALLOW)) ** (1 / 3)
        print(f"shaft {k}: d={SHAFT_D[k]} min {dmin:.2f}")
        assert SHAFT_D[k] >= dmin, f"SHAFT_D['{k}']={SHAFT_D[k]} < {dmin:.2f}: increase it to the next bearing " \
                                   f"bore >= {dmin:.2f} and change BEARING_CHOICE['{k}_a'/'{k}_b'] to match"
        assert _key_for(SHAFT_D[k]) is not None, f"SHAFT_D['{k}']={SHAFT_D[k]} outside key table 10<d<=38"
    a1, a2 = LAY["a1"], LAY["a2"]
    assert abs(math.dist(ax["mid"], ax["in"]) - a1) < 1e-9 and abs(math.dist(ax["out"], ax["mid"]) - a2) < 1e-9

    # spacing between gears and foreign shafts/spacers
    sp = LAY["sp"]
    assert a2 >= rt["gear_2"] + sp["out"] / 2 + 2, \
        f"gear_2 tip r {rt['gear_2']} hits shaft_out spacer (stage2 centre distance {a2} < " \
        f"{rt['gear_2'] + sp['out']/2 + 2:.1f}): increase STAGE2 module/teeth or decrease STAGE1['z_wheel']"
    assert a1 >= rt["gear_3"] + sp["in"] / 2 + 2, \
        f"gear_3 hits shaft_in spacer (a1={a1} < {rt['gear_3'] + sp['in']/2 + 2:.1f}): increase STAGE1 module/teeth"
    assert a1 - rt["gear_1"] >= SHAFT_D["mid"] / 2 + 1 and a2 - rt["gear_4"] >= SHAFT_D["mid"] / 2 + 1, \
        "pinion teeth too few for shaft_mid clearance: increase z_pinion"
    dio = math.hypot(*ax["out"])
    assert dio >= LAY["need_io"] - 1e-9, \
        f"shaft_in/shaft_out too close ({dio:.1f} < {LAY['need_io']:.1f}): reduce wheel sizes or increase a1"
    D = {k: BEARINGS[v][1] for k, v in BEARING_CHOICE.items()}
    assert a1 >= (max(D["in_a"], D["in_b"]) + max(D["mid_a"], D["mid_b"])) / 2 + 3, \
        "bearing seats of in/mid overlap: increase STAGE1 module or teeth, or choose smaller bearings"
    assert a2 >= (max(D["mid_a"], D["mid_b"]) + max(D["out_a"], D["out_b"])) / 2 + 3, \
        "bearing seats of mid/out overlap: increase STAGE2 module or teeth, or choose smaller bearings"

    Fn1 = 2 * T1 / (s1["module"] * s1["z_pinion"]) / math.cos(math.radians(20))
    Fn2 = 2 * T2 / (s2["module"] * s2["z_pinion"]) / math.cos(math.radians(20))

    # bearing z ranges
    bz = {}
    for sh in SH:
        Ba = BEARINGS[PARAMS["bearings"][sh + "_a"]][2]
        Bb = BEARINGS[PARAMS["bearings"][sh + "_b"]][2]
        bz[sh + "_a"] = (WALL_IN_LO - Ba, WALL_IN_LO)
        bz[sh + "_b"] = (WALL_IN_HI, WALL_IN_HI + Bb)
    loads = {"in": [(Fn1, s1["z_center"])], "mid": [(Fn1, s1["z_center"]), (Fn2, s2["z_center"])],
             "out": [(Fn2, s2["z_center"])]}
    speeds = {"in": N1, "mid": n2, "out": n3}
    for sh in SH:
        for me, ot in (("a", "b"), ("b", "a")):
            zt = sum(bz[f"{sh}_{me}"]) / 2
            zo = sum(bz[f"{sh}_{ot}"]) / 2
            F = KS * sum(Fn * abs(zo - zg) / abs(zo - zt) for Fn, zg in loads[sh])
            C = BEARINGS[PARAMS["bearings"][f"{sh}_{me}"]][3]
            L = (C * 1000 / F) ** 3 * 1e6 / (60 * speeds[sh])
            Creq = F / 1000 * (LIFE_H * 60 * speeds[sh] / 1e6) ** (1 / 3)
            print(f"bearing {sh}_{me}: F={F:.0f} N L10h={L:.0f} h (C {C} kN, need {Creq:.2f})")
            assert L >= LIFE_H, f"bearing {sh}_{me} L10h={L:.0f} < {LIFE_H:.0f} h: change BEARING_CHOICE" \
                                f"['{sh}_{me}'] to one with bore {SHAFT_D[sh]} and C >= {Creq:.2f} kN " \
                                f"(or increase SHAFT_D['{sh}'] to reach such a bearing)"

    parts = []

    # ---------- gears ----------
    def gear_z(st):
        return st["z_center"] - st["face_width"] / 2, st["z_center"] + st["face_width"] / 2

    specs = [  # label, stage, teeth, role, shaft, stage direction angle
        ("gear_1", s1, s1["z_pinion"], "p", "in", 0.0),
        ("gear_2", s1, s1["z_wheel"], "w", "mid", 0.0),
        ("gear_3", s2, s2["z_pinion"], "p", "mid", LAY["phi"]),
        ("gear_4", s2, s2["z_wheel"], "w", "out", LAY["phi"]),
    ]
    forms = {}
    gears = {}
    keyinfo = {}
    for lab, st, z, role, sh, theta in specs:
        m, b = st["module"], st["face_width"]
        g, c = _tooth_form(m, z, b)
        p = 360.0 / z
        rot = -c if role == "p" else 180 + p / 2 - c
        forms[lab] = (bd.Rot(0, 0, rot) * g, rot, g)
        form = bd.Rot(0, 0, rot + theta) * g
        d = SHAFT_D[sh]
        kb, kh, t1 = _key_for(d)
        groove_top = d / 2 - t1 + kh + KEY_TOP
        root_r = m * (z - 2.5) / 2
        assert root_r - groove_top >= 1.5 * m, \
            f"{lab}: material under root {root_r - groove_top:.2f} < 1.5m={1.5*m}: increase teeth/module of " \
            f"that gear (z={z}, m={m}) or decrease SHAFT_D['{sh}']={d}"
        body = form - _cyl(d / 2, -1, b + 1) - _box(-(kb / 2 + KEY_SIDE), kb / 2 + KEY_SIDE, 0, groove_top, -1, b + 1)
        z0, z1 = gear_z(st)
        x, y = ax[sh]
        gears[lab] = _one(bd.Pos(x, y, z0) * body, lab)
        keyinfo[lab] = (sh, d, kb, kh, t1, z0, z1, b)

    # mesh checks (in the stage's local frame)
    for pl, wl, st, a in (("gear_1", "gear_2", s1, a1), ("gear_3", "gear_4", s2, a2)):
        fp, rp_, gp = forms[pl]
        fw, rw_, gw = forms[wl]
        zp, zw = st["z_pinion"], st["z_wheel"]
        pitch = 360.0 / zp
        for t in (0.0, 0.25 * pitch, 0.5 * pitch, 0.75 * pitch):
            A = bd.Rot(0, 0, rp_ + t) * gp
            B = bd.Pos(a, 0, 0) * (bd.Rot(0, 0, rw_ - t * zp / zw) * gw)
            ov = _overlap(A, B)
            print(f"mesh {pl}/{wl} t={t:.2f}: overlap {ov:.5f}")
            assert ov < 1e-4, f"mesh {pl}/{wl} overlaps ({ov:.5f}) at t={t:.2f}: increase THIN (now {THIN}, max 0.35)"
        gap = fp.distance_to(bd.Pos(a, 0, 0) * fw)
        print(f"mesh {pl}/{wl}: flank gap at rest {gap:.3f}")
        assert 0 < gap <= 0.3, f"mesh {pl}/{wl}: flank gap {gap:.3f} not in (0, 0.3]: adjust THIN (now {THIN})"

    # ---------- keys and shafts ----------
    keyways = {"in": [], "mid": [], "out": []}
    for lab, (sh, d, kb, kh, t1, z0, z1, b) in keyinfo.items():
        L = 0.9 * b
        kz0 = (z0 + z1) / 2 - L / 2
        x, y = ax[sh]
        key = _box(x - kb / 2, x + kb / 2, y + d / 2 - t1, y + d / 2 - t1 + kh, kz0, kz0 + L)
        parts.append(_one(key, "key_" + lab[-1]))
        keyways[sh].append(_box(x - kb / 2 - KEY_SIDE, x + kb / 2 + KEY_SIDE, y + d / 2 - t1, y + d / 2 + 1,
                                kz0 - KEY_SIDE, kz0 + L + KEY_SIDE))

    shaft_ends = {"in": (bz["in_a"][0] - 1, Z_TOP + IN_PROTRUDE),
                  "mid": (bz["mid_a"][0] - 1, bz["mid_b"][1] + 1),
                  "out": (Z_BOT - OUT_PROTRUDE, bz["out_b"][1] + 1)}
    shafts = {}
    for sh in SH:
        x, y = ax[sh]
        s = _cyl(SHAFT_D[sh] / 2, *shaft_ends[sh], x, y)
        for kw in keyways[sh]:
            s = s - kw
        shafts[sh] = _one(s, "shaft_" + sh)
        parts.append(shafts[sh])

    # ---------- bearings ----------
    for key, (z0, z1) in bz.items():
        sh = key.split("_")[0]
        d, Dd, B, C = BEARINGS[PARAMS["bearings"][key]]
        assert d == SHAFT_D[sh], f"BEARING_CHOICE['{key}'] bore {d} != SHAFT_D['{sh}']={SHAFT_D[sh]}: " \
                                 f"choose a bearing with bore {SHAFT_D[sh]}"
        x, y = ax[sh]
        parts.append(_one(_ring(d / 2, Dd / 2, z0, z1, x, y), "bearing_" + key))

    # ---------- spacers ----------
    g1z, g3z = gear_z(s1), gear_z(s2)
    spacer_def = [
        ("in_low", "in", WALL_IN_LO, g1z[0]), ("in_high", "in", g1z[1], WALL_IN_HI),
        ("mid_low", "mid", WALL_IN_LO, g1z[0]), ("mid_center", "mid", g1z[1], g3z[0]),
        ("mid_high", "mid", g3z[1], WALL_IN_HI),
        ("out_low", "out", WALL_IN_LO, g3z[0]), ("out_high", "out", g3z[1], WALL_IN_HI),
    ]
    for name, sh, z0, z1 in spacer_def:
        x, y = ax[sh]
        parts.append(_one(_ring(SHAFT_D[sh] / 2, sp[sh] / 2, z0, z1, x, y), "spacer_" + name))

    # ---------- housing ----------
    ox0, ox1, oy0, oy1 = outer
    cx0, cx1, cy0, cy1 = cav
    fy0, fy1 = oy0 - FLANGE, oy1 + FLANGE
    base_fl_z0 = max(Z_BOT, split - BASE_FL_T)
    cover_fl_z1 = min(Z_TOP, split + COVER_FL_T)
    assert split - Z_BOT >= BOLT_DEPTH + 2, "split plane too low for bolt holes: increase face widths"
    base = _box(ox0, ox1, oy0, oy1, Z_BOT, split) + _box(ox0, ox1, fy0, fy1, base_fl_z0, split)
    base = base - _box(cx0, cx1, cy0, cy1, WALL_IN_LO, split + 1)
    cover = _box(ox0, ox1, oy0, oy1, split, Z_TOP) + _box(ox0, ox1, fy0, fy1, split, cover_fl_z1)
    cover = cover - _box(cx0, cx1, cy0, cy1, split - 1, WALL_IN_HI)
    through = {"in_b", "out_a"}
    cuts_b, cuts_c = [], []
    for key, (z0, z1) in bz.items():
        sh = key.split("_")[0]
        d, Dd, B, C = BEARINGS[PARAMS["bearings"][key]]
        x, y = ax[sh]
        rr = d / 2 + 1.5
        assert Dd / 2 - rr >= 1.5
        if key.endswith("_a"):
            cuts_b.append(_cyl(Dd / 2, z0, z1 + 1, x, y))
            cuts_b.append(_cyl(rr, Z_BOT - 1 if key in through else z0 - 3, z0 + 0.5, x, y))
        else:
            cuts_c.append(_cyl(Dd / 2, z0 - 1, z1, x, y))
            cuts_c.append(_cyl(rr, z1 - 0.5, Z_TOP + 1 if key in through else z1 + 3, x, y))
    bolt_xs = [ox0 + 14.0, (ox0 + ox1) / 2, ox1 - 14.0]
    assert FLANGE / 2 - 3.3 >= 3
    for bx in bolt_xs:
        for by in (oy0 - FLANGE / 2, oy1 + FLANGE / 2):
            cuts_b.append(_cyl(2.5, split - BOLT_DEPTH, split + 1, bx, by))
            cuts_c.append(_cyl(3.3, split - 1, cover_fl_z1 + 1, bx, by))
    for c in cuts_b:
        base = base - c
    for c in cuts_c:
        cover = cover - c
    base = _one(base, "housing_base")
    cover = _one(cover, "housing_cover")
    base.color = "#8090a0"
    cover.color = "#a0b0c0"
    hb = base.bounding_box().add(cover.bounding_box())
    print(f"housing size {hb.size.X:.1f} x {hb.size.Y:.1f} x {hb.size.Z:.1f}")
    L_, S_ = max(hb.size.X, hb.size.Y), min(hb.size.X, hb.size.Y)
    assert L_ <= MAX_LONG and S_ <= MAX_SHORT, \
        f"housing {L_:.1f} x {S_:.1f} exceeds {MAX_LONG} x {MAX_SHORT} even folded (phi={LAY['phi']}): " \
        f"decrease modules or z_wheel (largest wheel r {max(rt.values()):.1f})"
    assert hb.size.Z <= MAX_Z, f"housing height {hb.size.Z:.1f} > {MAX_Z}: decrease face widths or bearing widths"
    assert RAD_CLR >= 3 and AX_CLR >= 3 and WALL >= 5

    # shaft to housing clearance
    for sh, s in shafts.items():
        for h in (base, cover):
            dd = s.distance_to(h)
            assert dd >= 0.25, f"shaft_{sh} {dd:.3f} from {h.label}: internal layout error"

    # wheel axial backing: >= 70 % of circle at 0.8 tip radius has 5 mm of wall behind it
    for wl, sh in (("gear_2", "mid"), ("gear_4", "out")):
        x, y = ax[sh]
        r = 0.8 * rt[wl]
        for side, solid, zs in (("below", base, [WALL_IN_LO - 0.5, WALL_IN_LO - 2.5, WALL_IN_LO - 4.5]),
                                ("above", cover, [WALL_IN_HI + 0.5, WALL_IN_HI + 2.5, WALL_IN_HI + 4.5])):
            ok = 0
            N = 36
            for k in range(N):
                a = 2 * math.pi * (k + 0.5) / N
                px, py = x + r * math.cos(a), y + r * math.sin(a)
                if all(solid.is_inside(bd.Vector(px, py, zz)) for zz in zs):
                    ok += 1
            print(f"{wl} backing {side}: {ok/N:.2f}")
            assert ok / N >= 0.7, f"{wl} backing {side} only {ok/N:.2f}: other bearing seats cut the wall; " \
                                  f"change STAGE2 module/teeth to move the axes"

    parts += list(gears.values()) + [base, cover]
    return bd.Compound(label="two_stage_reducer", children=parts)
