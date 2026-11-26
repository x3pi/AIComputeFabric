import math
import build123d as bd
from bd_warehouse.gear import SpurGear

PARAMS = {
    "stage1": {"module": 2.0, "z_pinion": 20, "z_wheel": 60, "face_width": 20.0, "z_center": 32.0},
    "stage2": {"module": 2.5, "z_pinion": 18, "z_wheel": 60, "face_width": 25.0, "z_center": 57.5},
    "axes": {"in": [0.0, 0.0], "mid": [80.0, 0.0], "out": [177.5, 0.0]},
    "bearings": {"in_a": "6001", "in_b": "6001", "mid_a": "6004", "mid_b": "6004",
                 "out_a": "6005", "out_b": "6005"},
    "split_z": 46.0,
}

BEARINGS = {
    "6001": (12, 28, 8, 5.40), "6201": (12, 32, 10, 7.28), "6002": (15, 32, 9, 5.85),
    "6202": (15, 35, 11, 8.06), "6003": (17, 35, 10, 6.37), "6203": (17, 40, 12, 9.95),
    "6004": (20, 42, 12, 9.95), "6204": (20, 47, 14, 13.5), "6005": (25, 47, 12, 11.9),
    "6205": (25, 52, 15, 14.8), "6006": (30, 55, 13, 13.8), "6206": (30, 62, 16, 20.3),
}

P_KW, N1 = 0.75, 1400.0
SHAFT_D = {"in": 12.0, "mid": 20.0, "out": 25.0}
KEYS = {12.0: (4, 4, 2.5), 20.0: (6, 6, 3.5), 25.0: (8, 7, 4.0)}  # b, h, t1
SPACER_OD = {"in": 18.0, "mid": 28.0, "out": 33.0}

# housing z layout
Z_BOT, WALL_IN_LO, WALL_IN_HI, Z_TOP = 0.0, 17.0, 75.0, 92.0
CAV_X = (-26.0, 259.0)
CAV_Y = 81.5
WALL = 8.0
FLANGE = 14.0
BASE_FL_Z0, COVER_FL_Z1 = 26.0, 58.0
BOLT_XS = [-20.0, 116.5, 253.0]
THIN = 0.12        # tooth thickness reduction at pitch circle per gear
KEY_SIDE = 0.02
KEY_TOP = 0.2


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
    assert len(s) == 1, (label, len(s))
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
    assert len(th) == 1, len(th)
    g = th[0]
    rtip = max(math.hypot(v.X, v.Y) for v in g.vertices())
    rroot = min(math.hypot(v.X, v.Y) for v in g.vertices())
    print(f"gear m={m} z={z}: tip r={rtip:.4f} (nom {m*(z+2)/2}), root r={rroot:.4f} (nom {m*(z-2.5)/2})")
    assert rtip <= m * (z + 2) / 2 + 0.03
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

    # ---------- design checks ----------
    T1 = 9550 * P_KW / N1 * 1000
    i1 = s1["z_wheel"] / s1["z_pinion"]
    i2 = s2["z_wheel"] / s2["z_pinion"]
    T2, T3 = T1 * i1, T1 * i1 * i2
    n2, n3 = N1 / i1, N1 / i1 / i2
    print(f"T1={T1:.0f} T2={T2:.0f} T3={T3:.0f} Nmm, i={i1*i2:.4f}")
    assert abs(i1 * i2 - 10) / 10 <= 0.03
    for st, T in ((s1, T1), (s2, T2)):
        m, zp, b = st["module"], st["z_pinion"], st["face_width"]
        assert 8 * m <= b <= 12 * m and 2 <= st["z_wheel"] / zp <= 5
        Ft = 2 * T / (m * zp)
        sig = 1.5 * Ft / (b * m * (0.484 - 2.87 / zp))
        print(f"bending sigma = {sig:.1f} MPa")
        assert sig <= 60
    for k, T in (("in", T1), ("mid", T2), ("out", T3)):
        dmin = (16 * T / (math.pi * 20)) ** (1 / 3)
        print(f"shaft {k}: d={SHAFT_D[k]} min {dmin:.2f}")
        assert SHAFT_D[k] >= dmin
    a1 = s1["module"] * (s1["z_pinion"] + s1["z_wheel"]) / 2
    a2 = s2["module"] * (s2["z_pinion"] + s2["z_wheel"]) / 2
    assert abs(ax["mid"][0] - ax["in"][0] - a1) < 1e-9 and abs(ax["out"][0] - ax["mid"][0] - a2) < 1e-9

    Fn1 = 2 * T1 / (s1["module"] * s1["z_pinion"]) / math.cos(math.radians(20))
    Fn2 = 2 * T2 / (s2["module"] * s2["z_pinion"]) / math.cos(math.radians(20))

    # bearing z ranges
    bz = {}
    for sh in ("in", "mid", "out"):
        Ba = BEARINGS[PARAMS["bearings"][sh + "_a"]][2]
        Bb = BEARINGS[PARAMS["bearings"][sh + "_b"]][2]
        bz[sh + "_a"] = (WALL_IN_LO - Ba, WALL_IN_LO)
        bz[sh + "_b"] = (WALL_IN_HI, WALL_IN_HI + Bb)
    loads = {"in": [(Fn1, s1["z_center"])], "mid": [(Fn1, s1["z_center"]), (Fn2, s2["z_center"])],
             "out": [(Fn2, s2["z_center"])]}
    speeds = {"in": N1, "mid": n2, "out": n3}
    for sh in ("in", "mid", "out"):
        for me, ot in (("a", "b"), ("b", "a")):
            zt = sum(bz[f"{sh}_{me}"]) / 2
            zo = sum(bz[f"{sh}_{ot}"]) / 2
            F = 1.5 * sum(Fn * abs(zo - zg) / abs(zo - zt) for Fn, zg in loads[sh])
            C = BEARINGS[PARAMS["bearings"][f"{sh}_{me}"]][3]
            L = (C * 1000 / F) ** 3 * 1e6 / (60 * speeds[sh])
            print(f"bearing {sh}_{me}: F={F:.0f} N L10h={L:.0f} h")
            assert L >= 20000

    parts = []

    # ---------- gears ----------
    def gear_z(st):
        return st["z_center"] - st["face_width"] / 2, st["z_center"] + st["face_width"] / 2

    specs = [  # label, stage, teeth, role, shaft
        ("gear_1", s1, s1["z_pinion"], "p", "in"),
        ("gear_2", s1, s1["z_wheel"], "w", "mid"),
        ("gear_3", s2, s2["z_pinion"], "p", "mid"),
        ("gear_4", s2, s2["z_wheel"], "w", "out"),
    ]
    forms = {}
    gears = {}
    keyinfo = {}
    for lab, st, z, role, sh in specs:
        m, b = st["module"], st["face_width"]
        g, c = _tooth_form(m, z, b)
        p = 360.0 / z
        rot = -c if role == "p" else 180 + p / 2 - c
        form = bd.Rot(0, 0, rot) * g
        forms[lab] = (form, rot, g)
        d = SHAFT_D[sh]
        kb, kh, t1 = KEYS[d]
        groove_top = d / 2 - t1 + kh + KEY_TOP
        root_r = m * (z - 2.5) / 2
        assert root_r - groove_top >= 1.5 * m, lab
        body = form - _cyl(d / 2, -1, b + 1) - _box(-(kb / 2 + KEY_SIDE), kb / 2 + KEY_SIDE, 0, groove_top, -1, b + 1)
        z0, z1 = gear_z(st)
        x, y = ax[sh]
        gears[lab] = _one(bd.Pos(x, y, z0) * body, lab)
        keyinfo[lab] = (sh, d, kb, kh, t1, z0, z1, b)

    # mesh checks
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
            assert ov < 1e-4
        gap = fp.distance_to(bd.Pos(a, 0, 0) * fw)
        print(f"mesh {pl}/{wl}: flank gap at rest {gap:.3f}")
        assert 0 < gap <= 0.3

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

    shaft_ends = {"in": (bz["in_a"][0] - 1, Z_TOP + 28.0),
                  "mid": (bz["mid_a"][0] - 1, bz["mid_b"][1] + 1),
                  "out": (Z_BOT - 32.0, bz["out_b"][1] + 1)}
    for sh in ("in", "mid", "out"):
        x, y = ax[sh]
        s = _cyl(SHAFT_D[sh] / 2, *shaft_ends[sh], x, y)
        for kw in keyways[sh]:
            s = s - kw
        parts.append(_one(s, "shaft_" + sh))

    # ---------- bearings ----------
    for key, (z0, z1) in bz.items():
        sh = key.split("_")[0]
        d, D, B, C = BEARINGS[PARAMS["bearings"][key]]
        assert d == SHAFT_D[sh]
        x, y = ax[sh]
        parts.append(_one(_ring(d / 2, D / 2, z0, z1, x, y), "bearing_" + key))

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
        parts.append(_one(_ring(SHAFT_D[sh] / 2, SPACER_OD[sh] / 2, z0, z1, x, y), "spacer_" + name))

    # ---------- housing ----------
    ox0, ox1 = CAV_X[0] - WALL, CAV_X[1] + WALL
    oy = CAV_Y + WALL
    fy = oy + FLANGE
    bolt_y = oy + FLANGE / 2
    base = _box(ox0, ox1, -oy, oy, Z_BOT, split) + _box(ox0, ox1, -fy, fy, BASE_FL_Z0, split)
    base = base - _box(CAV_X[0], CAV_X[1], -CAV_Y, CAV_Y, WALL_IN_LO, split + 1)
    cover = _box(ox0, ox1, -oy, oy, split, Z_TOP) + _box(ox0, ox1, -fy, fy, split, COVER_FL_Z1)
    cover = cover - _box(CAV_X[0], CAV_X[1], -CAV_Y, CAV_Y, split - 1, WALL_IN_HI)
    through = {"in_b", "out_a"}
    cuts_b, cuts_c = [], []
    for key, (z0, z1) in bz.items():
        sh = key.split("_")[0]
        d, D, B, C = BEARINGS[PARAMS["bearings"][key]]
        x, y = ax[sh]
        rr = d / 2 + 1.5
        assert D / 2 - rr >= 1.5
        if key.endswith("_a"):
            cuts_b.append(_cyl(D / 2, z0, z1 + 1, x, y))
            cuts_b.append(_cyl(rr, Z_BOT - 1 if key in through else z0 - 3, z0 + 0.5, x, y))
        else:
            cuts_c.append(_cyl(D / 2, z0 - 1, z1, x, y))
            cuts_c.append(_cyl(rr, z1 - 0.5, Z_TOP + 1 if key in through else z1 + 3, x, y))
    for bx in BOLT_XS:
        for by in (-bolt_y, bolt_y):
            cuts_b.append(_cyl(2.5, split - 14.0, split + 1, bx, by))
            cuts_c.append(_cyl(3.3, split - 1, COVER_FL_Z1 + 1, bx, by))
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
    assert max(hb.size.X, hb.size.Y) <= 320 and min(hb.size.X, hb.size.Y) <= 220 and hb.size.Z <= 120

    parts += list(gears.values()) + [base, cover]
    return bd.Compound(label="two_stage_reducer", children=parts)
