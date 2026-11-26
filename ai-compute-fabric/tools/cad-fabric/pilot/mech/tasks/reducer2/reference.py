"""Hand-written solution used only to prove the grader: it must pass everything, and each planted FAULT must make it fail."""
import math, os
import build123d as bd
from bd_warehouse.gear import SpurGear

F = os.environ.get("FAULT", "")
PARAMS = {
    "stage1": {"module": 2.0, "z_pinion": 17, "z_wheel": 60, "face_width": 20.0, "z_center": -20.0},
    "stage2": {"module": 2.5, "z_pinion": 17, "z_wheel": 40 if F == "ratio" else 49, "face_width": 20.0 if F == "bending" else 28.0, "z_center": 10.0},
    "axes": {"in": [0.0, 0.0], "mid": [77.0, 0.0], "out": [0.0, 0.0]},
    "bearings": {"in_a": "6002", "in_b": "6002", "mid_a": "6004", "mid_b": "6004", "out_a": "6005", "out_b": "6005"},
    "split_z": 0.0,
}
s1, s2 = PARAMS["stage1"], PARAMS["stage2"]
PARAMS["axes"]["out"] = [77.0 + s2["module"] * (s2["z_pinion"] + s2["z_wheel"]) / 2, 0.0]
DS = {"in": 15.0, "mid": 20.0, "out": 25.0}
if F == "life":
    DS["mid"] = 17.0; PARAMS["bearings"].update(mid_a="6003", mid_b="6003")
if F == "torsion":
    DS["out"] = 20.0; PARAMS["bearings"].update(out_a="6004", out_b="6004")
WIDTH = {"6002": (32, 9), "6003": (35, 10), "6004": (42, 12), "6005": (47, 12)}
KEY = {15.0: (5, 5, 3.0), 17.0: (5, 5, 3.0), 20.0: (6, 6, 3.5), 25.0: (8, 7, 4.0)}
CAV = (-35.0, 29.0)


def cyl(c, r, z0, z1):
    return bd.Pos(c[0], c[1], (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)


def box(x0, x1, y0, y1, z0, z1):
    return bd.Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * bd.Box(x1 - x0, y1 - y0, z1 - z0)


def raw_gear(m, z, fw, tooth_at):
    g = SpurGear(module=m, tooth_count=z, pressure_angle=20, thickness=fw).solids()[0]
    b = g.bounding_box(); g = bd.Pos(0, 0, -(b.min.Z + b.max.Z) / 2) * g
    pts = [(v.X, v.Y) for v in g.vertices()]; rmax = max(math.hypot(*p) for p in pts)
    tips = [math.atan2(y, x) for x, y in pts if math.hypot(x, y) > rmax - 0.05]
    phase = math.atan2(sum(math.sin(z * a) for a in tips), sum(math.cos(z * a) for a in tips)) / z
    g = (g & cyl((0, 0), m * (z + 2) / 2, -fw, fw)).solids()[0]
    return bd.Rot(0, 0, math.degrees(tooth_at - phase)) * g


def build():
    ax = {k: tuple(v) for k, v in PARAMS["axes"].items()}; out = {}
    gears = []
    for i, (st, role, shaft) in enumerate((("stage1", "p", "in"), ("stage1", "w", "mid"), ("stage2", "p", "mid"), ("stage2", "w", "out")), 1):
        s = PARAMS[st]; m, fw, zc = s["module"], s["face_width"], s["z_center"]; z = s["z_pinion"] if role == "p" else s["z_wheel"]
        pin, wheel = ("in", "mid") if st == "stage1" else ("mid", "out")
        th = math.atan2(ax[wheel][1] - ax[pin][1], ax[wheel][0] - ax[pin][0])
        tooth = th if role == "p" else th + math.pi + (0 if (F == "phase" and i == 4) else math.pi / z)
        a = ax[shaft]; d = DS[shaft]; w, h, t1 = KEY[d]
        g = bd.Pos(a[0], a[1], zc) * raw_gear(m, z, fw, tooth)
        gw = w + 1.0 if (F == "loose_key" and i == 2) else w
        g = g - cyl(a, d / 2, zc - fw, zc + fw) - box(a[0], a[0] + d / 2 - t1 + h + 0.3, a[1] - gw / 2, a[1] + gw / 2, zc - fw, zc + fw)
        out["gear_%d" % i] = g.solids()[0]
        L = fw * (0.5 if (F == "short_key" and i == 3) else 0.9)
        out["key_%d" % i] = box(a[0] + d / 2 - t1, a[0] + d / 2 - t1 + h, a[1] - w / 2, a[1] + w / 2, zc - L / 2, zc + L / 2)
        gears.append((shaft, zc, L, w, t1))
    brg = {}
    for code, des in PARAMS["bearings"].items():
        shaft, side = code.split("_"); od, B = WIDTH[des]; z0, z1 = (CAV[0] - B, CAV[0]) if side == "a" else (CAV[1], CAV[1] + B)
        brg[code] = (od, z0, z1)
        out["bearing_" + code] = (cyl(ax[shaft], od / 2, z0, z1) - cyl(ax[shaft], DS[shaft] / 2, z0, z1)).solids()[0]
    top, bottom = CAV[1] + 19, CAV[0] - 19
    ends = {"in": (brg["in_a"][1], 60.0 if F == "short_shaft" else top + 27), "mid": (brg["mid_a"][1], brg["mid_b"][2]), "out": (bottom - 31, brg["out_b"][2])}
    for shaft, d in DS.items():
        a = ax[shaft]; s = cyl(a, d / 2, *ends[shaft]) + cyl(a, d / 2 + 3, -10, -4)
        if F == "blocked" and shaft == "mid":
            s = s + cyl(a, d / 2 + 3, -35, -30)
        for sh, zc, L, w, t1 in gears:
            if sh == shaft:
                s = s - box(a[0] + d / 2 - t1, a[0] + d, a[1] - w / 2, a[1] + w / 2, zc - L / 2, zc + L / 2)
        out["shaft_" + shaft] = s.solids()[0]
    for name, shaft, z0, z1 in (("in_low", "in", -35, -30), ("in_high", "in", -4, 29), ("mid_low", "mid", -35, -30), ("mid_high", "mid", 24, 29), ("out_low", "out", -35, -10), ("out_high", "out", 24, 29)):
        if (F == "no_spacer" and name == "in_low") or (F == "blocked" and name == "mid_low"):
            continue
        a = ax[shaft]; out["spacer_" + name] = (cyl(a, DS[shaft] / 2 + 3, z0, z1) - cyl(a, DS[shaft] / 2, z0, z1)).solids()[0]
    xo = ax["out"][0]; half_y = 70.0 if F == "thin_wall" else 85.0
    bolts = [(-26, 78), (-26, -78), (100, 78), (100, -78), (xo + 68, 78), (xo + 68, -78)]
    if F == "thin_wall":
        bolts = [(-26, 55), (-26, -55), (40, 62), (40, -62), (xo + 76, 40), (xo + 76, -40)]
    radius = {"in": 23.0, "mid": 66.0, "out": 67.75 if F != "ratio" else 56.5}
    cav = (-32.0, 26.0) if F == "tight_cavity" else CAV
    for name, lo, hi in (("housing_base", bottom, 0.0), ("housing_cover", 0.0, top)):
        h = box(-35, xo + (90 if F == "thin_wall" else 82), -half_y, half_y, lo, hi)
        for shaft, r in radius.items():
            h = h - cyl(ax[shaft], r, max(lo, cav[0]), min(hi, cav[1]))
        for code, (od, z0, z1) in brg.items():
            shaft, side = code.split("_")
            if (side == "a") != (name == "housing_base"):
                continue
            a = ax[shaft]; s0, s1 = (z0, CAV[0] + 0.5) if side == "a" else (CAV[1] - 0.5, z1)
            if F == "no_shoulder" and code == "mid_a":
                s0 = bottom - 1
            h = h - cyl(a, od / 2, s0, s1)
            through = (shaft == "in" and side == "b") or (shaft == "out" and side == "a")
            r = DS[shaft] / 2 + 0.1 if (F == "shaft_rub" and shaft == "in" and through) else od / 2 - 2
            if side == "a":
                h = h - cyl(a, r, bottom - 1 if through else z0 - 1, z0)
            else:
                h = h - cyl(a, r, z1, top + 1 if through else z1 + 1)
        for k, (x, y) in enumerate(bolts):
            if F == "five_bolts" and k == 5:
                continue
            h = h - (cyl((x, y), 3.3, -1, top + 1) if name == "housing_cover" else cyl((x, y), 2.5, -14, 1))
        out[name] = h.solids()[0]
    for k, v in out.items():
        v.label = k
    return bd.Compound(label="reducer2", children=list(out.values()))
