"""Hand-written solution used only to prove the grader: it must pass everything, and each planted FAULT must make it fail."""
import os
import build123d as bd
from bd_warehouse.gear import SpurGear

FAULT = os.environ.get("FAULT", "")


def cyl(x, y, r, z0, z1):
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)


def gear(teeth, x, bore, turn):
    g = SpurGear(module=2, tooth_count=teeth, pressure_angle=20, thickness=15)
    s = bd.Pos(x, 0, 0) * (bd.Rot(0, 0, turn) * g.solids()[0])
    return s - cyl(x, 0, bore / 2, -10, 10)


def trapezoid_gear(teeth, x, bore, turn):
    """Looks like a gear and has the right pitch thickness, but the flanks are straight lines (not involute)."""
    import math
    rp, pts = teeth * 1.0, []
    ra, rf, t = rp + 2, rp - 2.5, math.tan(math.radians(20))
    for k in range(teeth):
        c = 2 * math.pi * k / teeth
        for r, sgn in ((rf, -1), (ra, -1), (ra, 1), (rf, 1)):
            half = (math.pi / 2 - 0.05) - (r - rp) * t                     # half arc thickness at radius r
            a = c + sgn * half / r
            pts.append((r * math.cos(a), r * math.sin(a)))
    face = bd.make_face(bd.Polyline(*pts, close=True))
    s = bd.Pos(x, 0, -7.5) * (bd.Rot(0, 0, turn) * bd.extrude(face, 15, dir=(0, 0, 1)))
    return s - cyl(x, 0, bore / 2, -10, 10)


def build():
    out = {}
    out["pinion"] = gear(19 if FAULT == "teeth" else 20, 0, 12, 0)
    out["gear"] = gear(40, 60, 15, 0 if FAULT == "phase" else 4.5)
    if FAULT == "trapezoid":
        out["pinion"], out["gear"] = trapezoid_gear(20, 0, 12, 0), trapezoid_gear(40, 60, 15, 4.5)
    out["shaft_in"] = cyl(0, 0, 6, -19.5, 40 if FAULT == "short_shaft" else 50)
    out["shaft_out"] = cyl(60, 0, 7.5, -50, 20.5)
    for n, x, bore, od, z0, z1 in (("bearing_in_a", 0, 12, 28, -19.5, -11.5), ("bearing_in_b", 0, 12, 28, 11.5, 19.5),
                                   ("bearing_out_a", 60, 15, 32, -20.5, -11.5), ("bearing_out_b", 60, 15, 32, 11.5, 20.5)):
        out[n] = cyl(x, 0, od / 2, z0, z1) - cyl(x, 0, bore / 2, z0, z1)
    bolts = [(-28, 48), (-28, -48), (20, 50), (20, -50), (108, 50), (108, -50)]
    cavity_z = 8.5 if FAULT == "tight_cavity" else 10
    for name, sign in (("housing_base", -1), ("housing_cover", 1)):
        lo, hi = sorted((0, sign * 26))
        h = bd.Pos(40, 0, (lo + hi) / 2) * bd.Box(150, 116, 26)
        z = lambda a, b: sorted((sign * a, sign * b))
        h = h - cyl(0, 0, 24.5, *z(0, cavity_z)) - cyl(60, 0, 44.5, *z(0, cavity_z))
        for x, od, bore, outer, exits in ((0, 28, 12, 19.5, sign > 0), (60, 32, 15, 20.5, sign < 0)):
            end = 26 if (FAULT == "no_shoulder" and x == 0 and sign < 0) else outer
            h = h - cyl(x, 0, od / 2, *z(cavity_z, end))
            h = h - cyl(x, 0, bore / 2 + (0.1 if FAULT == "shaft_rub" else 1), *z(outer, 27 if exits else outer + 2))
        for i, (x, y) in enumerate(bolts):
            if FAULT == "five_bolts" and i == 5:
                continue
            h = h - (cyl(x, y, 2.75, *z(0, 26)) if sign > 0 else cyl(x, y, 2.1, *z(0, 12)))
        out[name] = h
    kids = []
    for n, s in out.items():
        s = s.solids()[0]; s.label = n; kids.append(s)
    return bd.Compound(label="reducer", children=kids)
