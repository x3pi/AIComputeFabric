"""Detailed 3D models of the built-in standard parts (materials library -> "Xem 3D").

Dimensions come from the standard tables (ISO / DIN / EN) or the maker's catalog drawing named in
each entry. Every builder returns [(label, cq.Workplane, "#rrggbb"), ...]. Threads are drawn as plain
cylinders at the nominal diameter (no helix), as in most vendor CAD downloads; where a maker's
geometry varies (fittings, connectors, caster forks) the shape follows a typical catalog drawing and
NOTES says so.

This file is loaded by materials_3d.py inside a child process (python -I), so it imports nothing
from the package; the host only reads VARIANTS / DEFAULT / NOTES (no CadQuery import at module level).
"""
import math

STEEL = "#a9b0b8"
ZINC = "#bcc3cb"
BLACK_OXIDE = "#2e3136"
STAINLESS = "#c9cfd6"
BRASS = "#c9a24a"
RUBBER = "#1d2024"
ALU = "#cfd6de"
NYLON = "#ece7da"
PLASTIC = "#25282d"
CAST = "#5f6b76"


def _cq():
    import cadquery as cq
    return cq


# ------------------------------------------------------------------ geometry helpers

def wp(plane="XY"):
    return _cq().Workplane(plane)


def cyl(d, h, z=0.0, x=0.0, y=0.0):
    return wp().workplane(offset=z).center(x, y).circle(d / 2.0).extrude(h)


def ring(od, idv, h, z=0.0):
    return wp().workplane(offset=z).circle(od / 2.0).circle(idv / 2.0).extrude(h)


def rev(pts):
    """Revolve a closed (r, z) profile about the Z axis."""
    return wp("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))


def box(lx, ly, lz, x=0.0, y=0.0, z=0.0):
    return wp().box(lx, ly, lz, centered=(True, True, False)).translate((x, y, z))


def solid(shape):
    return _cq().Workplane("XY").add(shape)


def hexprism(s, h, z=0.0, ch_bot=True, ch_top=True, hole=0.0):
    """Hexagon across flats `s`, height `h`, 30 deg chamfers like ISO nuts / bolt heads."""
    e = s / math.cos(math.radians(30))
    body = wp().workplane(offset=z).polygon(6, e).extrude(h)
    if ch_bot or ch_top:
        r0, rc = 0.95 * s / 2.0, e / 2.0 + 0.02
        dz = (rc - r0) * math.tan(math.radians(30))
        pts = [(0, z)] + ([(r0, z), (rc, z + dz)] if ch_bot else [(rc, z)])
        pts += ([(rc, z + h - dz), (r0, z + h)] if ch_top else [(rc, z + h)]) + [(0, z + h)]
        body = body.intersect(rev(pts))
    if hole:
        body = body.cut(cyl(hole, h + 2, z - 1))
    return body


def shank(d, length, z_top=0.0, chamfer=None):
    """Threaded / plain shank hanging down from z_top, chamfered tip (nominal diameter)."""
    c = chamfer if chamfer is not None else max(0.3, 0.12 * d)
    return rev([(0, z_top), (d / 2, z_top), (d / 2, z_top - length + c), (d / 2 - c, z_top - length), (0, z_top - length)])


def sector(r1, r2, a0, a1, h, z=0.0, n=16):
    pts = [(r2 * math.cos(math.radians(a0 + (a1 - a0) * i / n)), r2 * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    pts += [(r1 * math.cos(math.radians(a1 - (a1 - a0) * i / n)), r1 * math.sin(math.radians(a1 - (a1 - a0) * i / n))) for i in range(n + 1)]
    return wp().workplane(offset=z).polyline(pts).close().extrude(h)


def fillet_where(body, r, pred):
    s = body.val()
    edges = [e for e in s.Edges() if pred(e)]
    return solid(s.fillet(r, edges)) if edges else body


def radial_holes(d, depth, z, angles, r_out):
    """Cylinders pointing radially inward (set screws, grease holes)."""
    out = None
    for a in angles:
        c = cyl(d, depth + 1, 0).rotate((0, 0, 0), (0, 1, 0), -90).translate((r_out + 0.5, 0, z)).rotate((0, 0, 0), (0, 0, 1), a)
        out = c if out is None else out.union(c)
    return out


def helix_sweep(profile_fn, radius, pitch, height, z0=0.0, angle=0.0):
    """Sweep a 2D section (drawn by profile_fn(workplane) around the local origin) along a helix."""
    cq = _cq()
    helix = cq.Wire.makeHelix(pitch, height, radius)
    t = (0.0, 2 * math.pi * radius, pitch)
    n = math.sqrt(sum(c * c for c in t))
    plane = cq.Plane(origin=(radius, 0, 0), xDir=(1, 0, 0), normal=(t[0] / n, t[1] / n, t[2] / n))
    sw = profile_fn(cq.Workplane(plane)).sweep(cq.Workplane("XY").add(helix), isFrenet=True)
    return sw.rotate((0, 0, 0), (0, 0, 1), angle).translate((0, 0, z0))


PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2.0, 16: 2.0, 20: 2.5, 24: 3.0}


def _md(v):
    """'M8×25' -> (8, 25.0); 'M8' -> (8, None)."""
    s = v.upper().replace("X", "×").lstrip("M")
    a, _, b = s.partition("×")
    d = float(a)
    return (int(d) if d.is_integer() else d), (float(b) if b else None)


# ------------------------------------------------------------------ fasteners

ISO4762 = {3: (5.5, 3, 2.5, 1.3), 4: (7, 4, 3, 2), 5: (8.5, 5, 4, 2.5), 6: (10, 6, 5, 3), 8: (13, 8, 6, 4),
           10: (16, 10, 8, 5), 12: (18, 12, 10, 6), 16: (24, 16, 14, 8)}            # dk, k, s, t


def b_iso4762(v, col):
    d, L = _md(v)
    dk, k, s, t = ISO4762[d]
    head = cyl(dk, k)
    head = fillet_where(head, 0.08 * dk, lambda e: e.Center().z > k - 0.01 and e.geomType() == "CIRCLE")
    head = head.cut(wp().workplane(offset=k - t).polygon(6, s / math.cos(math.radians(30))).extrude(t + 1))
    head = head.cut(rev([(0, k - t - 0.3 * s), (s / 2, k - t), (0, k - t)]))
    return [("screw", head.union(shank(d, L)), col)]


ISO4017 = {6: (10, 4), 8: (13, 5.3), 10: (16, 6.4), 12: (18, 7.5), 16: (24, 10), 20: (30, 12.5), 24: (36, 15)}   # s, k


def b_iso4017(v, col):
    d, L = _md(v)
    s, k = ISO4017[d]
    head = hexprism(s, k, ch_bot=False).union(cyl(0.9 * s, 0.4, -0.4 + 0.001))   # bearing face (dw) under the head
    return [("bolt", head.union(shank(d, L - 0.4, -0.4)), col)]


DIN7991 = {3: (6, 1.7, 2), 4: (8, 2.3, 2.5), 5: (10, 2.8, 3), 6: (12, 3.3, 4), 8: (16, 4.4, 5), 10: (20, 5.5, 6), 12: (24, 6.5, 8)}  # dk, k, s


def b_din7991(v, col):
    d, L = _md(v)
    dk, k, s = DIN7991[d]
    band = max(0.0, k - (dk - d) / 2.0)
    c = max(0.3, 0.12 * d)
    body = rev([(0, 0), (dk / 2, 0), (dk / 2, -band), (d / 2, -k), (d / 2, -L + c), (d / 2 - c, -L), (0, -L)])
    body = body.cut(wp().workplane(offset=-0.65 * k).polygon(6, s / math.cos(math.radians(30))).extrude(k))
    return [("screw", body, col)]


ISO4032 = {3: (5.5, 2.4), 4: (7, 3.2), 5: (8, 4.7), 6: (10, 5.2), 8: (13, 6.8), 10: (16, 8.4), 12: (18, 10.8), 16: (24, 14.8), 20: (30, 18)}


def _minor(d):
    return d - 1.0825 * PITCH.get(d, 0.15 * d)


def b_iso4032(v, col):
    d, _ = _md(v)
    s, m = ISO4032[d]
    nut = hexprism(s, m, hole=_minor(d))
    cs = rev([(_minor(d) / 2 - 0.01, -0.01), (d / 2 + 0.15 * d / 2, -0.01), (_minor(d) / 2 - 0.01, 0.12 * d)])
    nut = nut.cut(cs).cut(cs.mirror("XY").translate((0, 0, m)))
    return [("nut", nut, col)]


DIN985 = {4: (7, 5, 2.9), 5: (8, 5, 3.2), 6: (10, 6, 4.0), 8: (13, 8, 5.5), 10: (17, 10, 6.5), 12: (19, 12, 8.0), 16: (24, 16, 10.5), 20: (30, 20, 14.0)}  # s, h, hex height


def b_din985(v, col):
    d, _ = _md(v)
    s, h, m = DIN985[d]
    dc = 0.9 * s
    steel = hexprism(s, m, ch_top=False).union(cyl(dc, h - m, m))
    steel = fillet_where(steel, 0.25 * (h - m), lambda e: abs(e.Center().z - h) < 0.01 and e.geomType() == "CIRCLE")
    pocket = d + 0.55 * (dc - d)
    steel = steel.cut(cyl(_minor(d), h + 2, -1)).cut(cyl(pocket, h - m - 0.4, m + 0.2))
    insert = ring(pocket, 0.86 * d, h - m - 0.6, m + 0.3)
    return [("nut", steel, col), ("nylon insert", insert, NYLON)]


ISO7089 = {4: (4.3, 9, 0.8), 5: (5.3, 10, 1.0), 6: (6.4, 12, 1.6), 8: (8.4, 16, 1.6), 10: (10.5, 20, 2.0), 12: (13, 24, 2.5), 16: (17, 30, 3.0), 20: (21, 37, 3.0)}


def b_iso7089(v, col):
    d, _ = _md(v)
    d1, d2, h = ISO7089[d]
    w = ring(d2, d1, h)
    w = fillet_where(w, 0.25 * h, lambda e: e.geomType() == "CIRCLE" and abs(e.radius() - d2 / 2) < 0.01)
    return [("washer", w, col)]


DIN127B = {4: (4.1, 7.6, 0.9), 5: (5.1, 9.2, 1.2), 6: (6.1, 11.8, 1.6), 8: (8.2, 14.8, 2.0), 10: (10.2, 18.1, 2.2), 12: (12.2, 21.1, 2.5), 16: (16.2, 27.4, 3.5)}


def b_din127(v, col):
    d, _ = _md(v)
    d1, d2, s = DIN127B[d]
    b = (d2 - d1) / 2
    rm = (d1 + d2) / 4
    w = helix_sweep(lambda p: p.rect(b, s), rm, s * 1.15, s * 1.15 * 0.93, z0=s / 2)
    return [("spring washer", w, col)]


def b_iso2338(v, col):
    s = v.replace("Ø", "").replace("x", "×")
    d, L = (float(t) for t in s.split("×"))
    c = 0.15 * d
    body = rev([(0, 0), (d / 2 - c * math.tan(math.radians(15)) * 2, 0), (d / 2, c * 2), (d / 2, L - 0.3 * d), (d / 2 - 0.12 * d, L), (0, L)])
    return [("pin", body, col)]


DIN471 = {8: (0.8, 7.4, 3.2, 1.2), 10: (1.0, 9.3, 3.3, 1.5), 12: (1.0, 11.0, 3.3, 1.7), 15: (1.0, 13.8, 3.6, 1.7),
          20: (1.2, 18.5, 4.0, 2.0), 25: (1.2, 23.2, 4.4, 2.0), 30: (1.5, 27.9, 5.0, 2.0)}     # s, d3 (free), lug a, hole d5


def b_din471(v, col):
    d1 = int(v.lstrip("d"))
    s, d3, a, d5 = DIN471[d1]
    ri = d3 / 2
    bw = 0.11 * d1 + 0.9                                   # section width at the back
    ro, e = ri + 0.8 * bw, 0.2 * bw
    body = wp().center(0, -e).circle(ro).extrude(s).cut(cyl(d3, s + 2, -1))
    gap = 0.45 * d1
    lug_r = ri + 0.5 * a
    ang = math.degrees(math.asin(min(0.95, (gap / 2 + a / 2) / lug_r)))
    for sgn in (-1, 1):
        x, y = sgn * lug_r * math.sin(math.radians(ang)), lug_r * math.cos(math.radians(ang))
        body = body.union(cyl(a * 1.05, s, 0, x, y))
    body = body.cut(box(gap, ro, s + 2, 0, ri + ro / 2 - 0.3, -1).translate((0, -ro / 2 + 0.3 - 0.4, 0)))
    for sgn in (-1, 1):
        x, y = sgn * lug_r * math.sin(math.radians(ang)), lug_r * math.cos(math.radians(ang))
        body = body.cut(cyl(d5, s + 2, -1, x, y))
    return [("circlip", body, col)]


INSERT = {"M2×3": (3.6, 3.0, 1.6), "M3×5.7": (4.6, 5.7, 2.5), "M4×8.1": (6.3, 8.1, 3.3), "M5×9.5": (7.1, 9.5, 4.2)}


def b_insert(v, col):
    od, L, bore = INSERT[v]
    body = rev([(bore / 2, 0), (od / 2 - 0.35, 0), (od / 2, 0.35), (od / 2, L), (bore / 2, L)])
    body = body.cut(ring(od + 1, od - 0.5, 0.16 * L, 0.44 * L))          # middle relief groove
    cutters = []
    n = 12
    for z0, h, off in ((0.08 * L, 0.34 * L, 0.0), (0.62 * L, 0.36 * L, 15.0)):   # two knurl bands, staggered
        for i in range(n):
            g = box(0.9, 0.42 * od / 4, h, od / 2, 0, z0).rotate((0, 0, 0), (0, 0, 1), 360.0 * i / n + off)
            cutters.append(g.val())
    body = body.cut(solid(_cq().Compound.makeCompound(cutters)))
    return [("insert", body, col)]


TNUT = {"2020-M4": (10, 10, 4.5, 6, 4), "2020-M5": (10, 10, 4.5, 6, 5), "3030-M6": (12, 14, 6.0, 8, 6), "4040-M8": (16, 16, 7.5, 8, 8)}   # L, W, H, tongue, M


def b_tnut(v, col):
    L, W, H, tg, m = TNUT[v]
    hb = H - 1.6
    body = box(L, W, hb).intersect(cyl(math.hypot(L, W) * 0.86, hb))
    body = body.edges("|X and <Z").chamfer(min(1.4, hb * 0.45))
    body = body.union(box(L, tg - 0.2, 1.6, 0, 0, hb))
    body = body.cut(cyl(_minor(m), H + 2, -1))
    return [("t-nut", body, col)]


HASU = {"M12": (12, 160), "M16": (16, 190), "M20": (20, 245)}


def b_hasu(v, col):
    d, L = HASU[v]
    rod = cyl(d, L, -L + 15)
    rod = rod.cut(box(d * 2, d * 2, d * 2, 0, 0, 0).rotate((0, 0, 0), (1, 0, 0), 45).translate((0, -d * 0.2, -L + 15 - d * 1.2)))
    s, m = ISO4032[d]
    d1, d2, hw = ISO7089[d]
    return [("rod", rod, col), ("washer", ring(d2, d1, hw, 0), ZINC), ("nut", hexprism(s, m, hw, hole=_minor(d)), ZINC)]


# ------------------------------------------------------------------ bearings, guides, screws

BRG = {"608": (8, 22, 7, 0.3), "6202": (15, 35, 11, 0.6), "6204": (20, 47, 14, 1.0), "6206": (30, 62, 16, 1.0)}


def _ring_profile(r1, r2, z0, z1, c):
    return rev([(r1 + c, z0), (r2 - c, z0), (r2, z0 + c), (r2, z1 - c), (r2 - c, z1), (r1 + c, z1), (r1, z1 - c), (r1, z0 + c)])


def _ball_bearing(d, D, B, rch, z0=0.0, shield=STEEL):
    h = (D - d) / 2
    ri, ro = d / 2 + 0.30 * h, D / 2 - 0.30 * h
    inner = _ring_profile(d / 2, ri, z0, z0 + B, rch)
    outer = _ring_profile(ro, D / 2, z0, z0 + B, rch)
    t = max(0.25, 0.03 * B)
    sh = ring(2 * ro + 0.02, 2 * ri + 0.3, t, z0 + 0.25).union(ring(2 * ro + 0.02, 2 * ri + 0.3, t, z0 + B - 0.25 - t))
    sh = sh.union(ring(2 * ro + 0.02, 2 * ro - 1.0, B - 0.5 - 2 * t, z0 + 0.25 + t))           # fills the gap so the ring set reads as closed (2Z)
    return inner, outer, sh


def b_bearing(v, col):
    d, D, B, r = BRG[v]
    inner, outer, sh = _ball_bearing(d, D, B, r)
    return [("outer ring", outer, col), ("inner ring", inner, col), ("shields 2Z", sh, "#8d949c")]


UCP = {"UCP204": (20, 33.3, 127, 95, 38, 13, 19, 14, 65, 31.0, 12.7, 47),
       "UCP205": (25, 36.5, 140, 105, 38, 13, 19, 15, 71, 34.1, 14.3, 52),
       "UCP206": (30, 42.9, 165, 121, 48, 17, 20, 17, 83, 38.1, 15.9, 62)}   # d, H, L, J, A, N, N1, H1, H2, B, S, insert D


def b_ucp(v, col):
    d, H, L, J, A, N, N1, H1, H2, B, S, Di = UCP[v]
    base = box(L, A, H1).edges("|Z").fillet(A * 0.32)
    for sx in (-1, 1):
        base = base.cut(wp().center(sx * J / 2, 0).slot2D(N1, N, 0).extrude(H1 + 2).translate((0, 0, -1)))
    Ro = H2 - H
    wh = 0.82 * A
    housing = wp("XZ").workplane(offset=-wh / 2).center(0, H).circle(Ro).extrude(wh)
    web = box(1.25 * Ro, 0.55 * A, H - H1, 0, 0, H1)
    body = base.union(web).union(housing)
    body = body.cut(wp("XZ").workplane(offset=-A).center(0, H).circle(Di / 2).extrude(2 * A))
    body = body.union(cyl(6, 4, H + Ro - 1)).cut(cyl(2.5, 6, H + Ro - 2))
    nipple = hexprism(7, 3, H + Ro + 3).union(cyl(4, 3, H + Ro + 6)).union(wp().workplane(offset=H + Ro + 9.5).sphere(2.2))
    # insert bearing: spherical outer ring (approximated by a short cylinder) + wide inner ring with 2 set screws
    wo = 0.55 * B
    oring = wp("XZ").workplane(offset=-wo / 2).center(0, H).circle(Di / 2 - 0.05).circle(Di / 2 - 0.2 * (Di - d) / 2).extrude(wo)
    Ri = d / 2 + 0.33 * (Di - d) / 2
    iring = wp("XZ").workplane(offset=-(B - S)).center(0, H).circle(Ri).circle(d / 2).extrude(B)
    yc = (wo / 2 + (B - S)) / 2                       # middle of the collar on the wide side (y = -S .. B-S)
    screws = []
    for a in (-60, 60):
        g = cyl(5.0, 4.0, Ri - 3.0).translate((0, yc, H)).rotate((0, 0, H), (0, 1, H), a)
        iring = iring.cut(g)
        screws.append(cyl(4.6, 3.6, Ri - 3.4).translate((0, yc, H)).rotate((0, 0, H), (0, 1, H), a).val())
    iring = iring.union(solid(_cq().Compound.makeCompound(screws)))
    return [("housing", body, col), ("insert outer ring", oring, STEEL), ("insert inner ring", iring, STEEL), ("grease nipple", nipple, BRASS)]


def b_bushing(v, col):
    d, D, L = {"Ø20×20": (20, 23, 20), "Ø40×40": (40, 44, 40), "Ø60×40": (60, 65, 40), "Ø70×20": (70, 75, 20)}[v]
    t = (D - d) / 2
    c = min(0.5, t / 3)
    body = rev([(d / 2 + c, 0), (D / 2 - c, 0), (D / 2, c), (D / 2, L - c), (D / 2 - c, L), (d / 2 + c, L), (d / 2, L - c), (d / 2, c)])
    body = body.cut(box(0.3, t * 3, L + 2, 0, D / 2 - t / 2, -1))                               # wrapped seam
    pockets = []
    rows = max(2, int(L / 8))
    cols_n = max(8, int(math.pi * d / 7))
    for i in range(rows):
        z = L * (i + 0.5) / rows
        for j in range(cols_n):
            a = 360.0 * (j + 0.5 * (i % 2)) / cols_n + 5
            p = wp("YZ").circle(1.4).extrude(t * 0.55).translate((d / 2 - 0.05, 0, z)).rotate((0, 0, 0), (0, 0, 1), a)
            pockets.append(p.val())
    body = body.cut(solid(_cq().Compound.makeCompound(pockets)))
    return [("bushing", body, col)]


RAIL = {"MGN12C": dict(rw=12, rh=8, hd=3.5, hD=6, hh=4.5, P=25, E=10, bw=27, L=34.7, L1=21.7, H=13, H1=3, B=20, C=15, m=3, rail=200, race=1.0),
        "MGN12H": dict(rw=12, rh=8, hd=3.5, hD=6, hh=4.5, P=25, E=10, bw=27, L=45.4, L1=32.4, H=13, H1=3, B=20, C=20, m=3, rail=200, race=1.0),
        "HGH20CA": dict(rw=20, rh=17.5, hd=6, hD=9.5, hh=8.5, P=60, E=20, bw=44, L=77.5, L1=50.5, H=30, H1=4.6, B=32, C=36, m=5, rail=300, race=1.6)}


def _rail(g):
    rw, rh, Lr = g["rw"], g["rh"], g["rail"]
    rail = wp("YZ").center(0, rh / 2).rect(rw, rh).extrude(Lr)
    rail = rail.edges("|X and >Z").chamfer(0.5)
    for sy in (-1, 1):
        for zf in ((0.62,) if g["race"] < 1.5 else (0.45, 0.8)):
            rail = rail.cut(wp("YZ").center(sy * rw / 2, rh * zf).circle(g["race"]).extrude(Lr + 2).translate((-1, 0, 0)))
    xs = [g["E"] + i * g["P"] for i in range(int((Lr - 2 * g["E"]) // g["P"]) + 1)]
    for x in xs:
        rail = rail.cut(cyl(g["hd"], rh + 2, -1, x, 0)).cut(cyl(g["hD"], g["hh"] + 1, rh - g["hh"], x, 0))
    return rail


def b_rail(v, col):
    g = RAIL[v]
    rail = _rail(g)
    x0 = g["rail"] / 2 - g["L"] / 2
    K = g["H"] - g["H1"]
    ch_w, ch_h = g["rw"] + 0.6, g["rh"] - g["H1"] + 0.3
    blk = box(g["L1"], g["bw"], K, x0 + g["L"] / 2, 0, g["H1"]).cut(box(g["L1"] + 2, ch_w, ch_h, x0 + g["L"] / 2, 0, g["H1"] - 0.01))
    blk = blk.edges("|X and >Z").chamfer(0.6)
    cx = x0 + g["L"] / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            blk = blk.cut(cyl(g["m"] * 0.84, 6, g["H"] - 5.9, cx + sx * g["C"] / 2, sy * g["B"] / 2))
    capL = (g["L"] - g["L1"]) / 2
    caps, seals = [], []
    for sx in (-1, 1):
        xc = cx + sx * (g["L1"] / 2 + (capL - 1.2) / 2)
        cap = box(capL - 1.2, g["bw"] - 0.6, K - 0.6, xc, 0, g["H1"] + 0.3).cut(box(capL, ch_w, ch_h + 0.3, xc, 0, g["H1"] - 0.1))
        xs = cx + sx * (g["L"] / 2 - 0.6)
        seal = box(1.2, g["bw"] - 1.2, K - 1.0, xs, 0, g["H1"] + 0.4).cut(box(2, g["rw"] + 0.1, ch_h + 0.2, xs, 0, g["H1"] - 0.2))
        caps.append(cap)
        seals.append(seal)
    nip = wp("YZ").workplane(offset=cx - g["L"] / 2 - 4).center(0, g["H1"] + K * 0.6).circle(1.6).extrude(4)
    out = [("rail", rail, col), ("block", blk, STEEL), ("end cap", caps[0].union(caps[1]), PLASTIC), ("end seal", seals[0].union(seals[1]), "#b3261e"),
           ("grease nipple", nip, BRASS)]
    return out


LMUU = {"LM8UU": (8, 15, 24, 17.5, 1.1, 14.3), "LM10UU": (10, 19, 29, 22, 1.3, 18), "LM12UU": (12, 21, 30, 23, 1.3, 20), "LM20UU": (20, 32, 42, 30.5, 1.6, 30.5)}


def b_lmuu(v, col):
    d, D, L, Bg, W, D1 = LMUU[v]
    sleeve = _ring_profile(d / 2 + 0.22 * (D - d), D / 2, 0, L, 0.4)
    for z in (L / 2 - Bg / 2, L / 2 + Bg / 2 - W):
        sleeve = sleeve.cut(ring(D + 1, D1, W, z))
    retainer = ring(2 * (d / 2 + 0.22 * (D - d)) + 0.01, d + 0.4, L - 2.4, 1.2)
    seals = ring(2 * (d / 2 + 0.22 * (D - d)) + 0.01, d, 1.2, 0).union(ring(2 * (d / 2 + 0.22 * (D - d)) + 0.01, d, 1.2, L - 1.2))
    return [("sleeve", sleeve, col), ("ball retainer", retainer, PLASTIC), ("seals", seals, RUBBER)]


SFU = {"SFU1204": (12, 4, 24, 40, 10, 40, 32, 4.5, 30), "SFU1605": (16, 5, 28, 48, 10, 42, 38, 5.5, 40), "SFU2005": (20, 5, 36, 58, 10, 42, 47, 6.6, 44)}


def b_sfu(v, col):
    d, lead, Dn, A, Bf, Ln, W, X, Hf = SFU[v]
    Ls = 300.0
    screw = wp("YZ").circle(d / 2).extrude(Ls)
    # thread hint: shallow helical race (two visible grooves per lead would be heavy, so rings at the lead pitch)
    grooves = [ring(d + 1, d - 0.9, 0.9, 0).rotate((0, 0, 0), (0, 1, 0), 90).translate((x, 0, 0)).val() for x in [10 + i * lead for i in range(int((Ls - 20) / lead))]]
    screw = screw.cut(solid(_cq().Compound.makeCompound(grooves)))
    jd = d - 4
    ends = wp("YZ").workplane(offset=-39).circle(jd / 2).extrude(39.01).union(wp("YZ").workplane(offset=-54).circle((jd - 2) / 2).extrude(15.01))
    ends = ends.union(wp("YZ").workplane(offset=Ls - 0.01).circle((jd - 2) / 2).extrude(10))
    x0 = Ls * 0.35
    flange = wp("YZ").workplane(offset=x0).circle(A / 2).extrude(Bf)
    flange = flange.intersect(box(Bf + 2, Hf, A + 2, x0 + Bf / 2, 0, -A / 2 - 1))
    for i, a in enumerate((30, 90, 150, 210, 270, 330)):
        y, z = W / 2 * math.cos(math.radians(a)), W / 2 * math.sin(math.radians(a))
        flange = flange.cut(wp("YZ").workplane(offset=x0 - 1).center(y, z).circle(X / 2).extrude(Bf + 2))
    nut = flange.union(wp("YZ").workplane(offset=x0 + Bf).circle(Dn / 2).extrude(Ln - Bf))
    nut = nut.cut(wp("YZ").workplane(offset=x0 - 1).circle(d / 2 + 0.05).extrude(Ln + 2))
    wipers = ring(Dn - 4, d + 0.2, 1.5, 0).rotate((0, 0, 0), (0, 1, 0), 90).translate((x0 + Ln - 0.2, 0, 0))
    nip = cyl(5, 6, Dn / 2 - 0.5).translate((x0 + Bf + (Ln - Bf) / 2, 0, 0))
    return [("screw", screw.union(ends), col), ("ball nut", nut, STEEL), ("wiper", wipers, PLASTIC), ("grease nipple", nip, BRASS)]


def b_tr8(v, col):
    Ls = 300.0
    pitch = {"Tr8×2": 2, "Tr8×4": 2, "Tr8×8": 2}[v]
    screw = cyl(8, Ls)
    grooves = [ring(9, 6.6, pitch * 0.5, z).val() for z in [5 + i * pitch for i in range(int((Ls - 10) / pitch))]]
    screw = screw.cut(solid(_cq().Compound.makeCompound(grooves)))
    z0 = Ls * 0.6
    nut = cyl(22, 3.5, z0).union(cyl(10.2, 15, z0 - 11.5)).cut(cyl(8.1, 20, z0 - 13))
    for a in (45, 135, 225, 315):
        nut = nut.cut(cyl(3.5, 6, z0 - 1, 8 * math.cos(math.radians(a)), 8 * math.sin(math.radians(a))))
    return [("lead screw", screw, col), ("brass nut", nut, BRASS)]


# ------------------------------------------------------------------ motors and power transmission

def _d_shaft(d, L, z0, flat_len, flat_depth):
    sh = cyl(d, L, z0)
    sh = sh.faces(">Z").edges().chamfer(min(0.5, d * 0.08))
    if flat_len:
        sh = sh.cut(box(d, d, flat_len + 1, 0, d - flat_depth, z0 + L - flat_len))
    return sh


def b_nema17(v, col):
    BL = float(v.replace("L=", "").replace("mm", ""))
    w, cap = 42.3, 8.0
    body = box(w, w, BL - 2 * cap, 0, 0, -BL + cap).edges("|Z").chamfer(4.0)
    caps = box(w, w, cap, 0, 0, -cap).edges("|Z").chamfer(4.0).union(box(w, w, cap, 0, 0, -BL).edges("|Z").chamfer(4.0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            caps = caps.cut(cyl(2.5, 4.5, -4.5, sx * 15.5, sy * 15.5)).cut(cyl(5.5, 2.0, -BL - 0.01, sx * 15.5, sy * 15.5))
    screws = [cyl(5.2, 1.6, -BL - 0.4, sx * 15.5, sy * 15.5).val() for sx in (-1, 1) for sy in (-1, 1)]
    pilot = cyl(22, 2, 0)
    shaft = _d_shaft(5, 24, 2, 15, 0.5)
    conn = box(5.8, 16, 7, w / 2 + 2.9 - 0.01, 0, -BL + 1.5)
    return [("motor body", body, col), ("end caps", caps.union(pilot), ALU), ("shaft", shaft, STAINLESS),
            ("connector", conn, NYLON), ("screws", solid(_cq().Compound.makeCompound(screws)), BLACK_OXIDE)]


def b_nema23(v, col):
    BL = float(v.replace("L=", "").replace("mm", ""))
    w, pcd, fl = 57.2, 47.14, 4.8
    flange = box(w, w, fl, 0, 0, -fl).edges("|Z").fillet(3)
    body = box(w, w, BL - fl, 0, 0, -BL).edges("|Z").fillet(3)
    for sx in (-1, 1):
        for sy in (-1, 1):
            hx, hy = sx * pcd / 2, sy * pcd / 2
            flange = flange.cut(cyl(5.2, fl + 2, -fl - 1, hx, hy))
            c = (w / 2 - pcd / 2) + 5.5
            body = body.cut(cyl(11, BL, -BL - 1, hx, hy)).cut(box(c, c, BL, sx * (w / 2 - c / 2 + 0.01), sy * (w / 2 - c / 2 + 0.01), -BL - 1))
    pilot = cyl(38.1, 1.6, 0)
    shaft = _d_shaft(8, 21, 1.6, 15, 0.5)
    gland = wp("YZ").workplane(offset=w / 2 - 0.5).center(0, -BL + 10).circle(4.5).extrude(9)
    return [("motor body", body, col), ("flange", flange.union(pilot), ALU), ("shaft", shaft, STAINLESS), ("cable gland", gland, PLASTIC)]


SERVO = {"400W": (60, 70, 5.5, 50, 14, 30, 5, 7, 115), "750W": (80, 90, 6.6, 70, 19, 35, 6, 9, 140)}


def b_servo(v, col):
    F, pcd, hd, pd, sd, sl, kw, ft, BL = SERVO[v]
    flange = box(F, F, ft, 0, 0, -ft).edges("|Z").fillet(F * 0.12)
    for a in (45, 135, 225, 315):
        flange = flange.cut(cyl(hd, ft + 2, -ft - 1, pcd / 2 * math.cos(math.radians(a)), pcd / 2 * math.sin(math.radians(a))))
    body_len = BL - ft - 28
    body = box(F - 2, F - 2, body_len, 0, 0, -ft - body_len).edges("|Z").fillet(F * 0.2)
    enc = cyl(F * 0.92, 28, -BL).edges(">Z or <Z").fillet(2)
    pilot = cyl(pd, 3, 0)
    shaft = cyl(sd, sl, 3).faces(">Z").edges().chamfer(0.5)
    shaft = shaft.cut(box(kw, kw, sl - 5, 0, sd / 2, 3 + 2.5))
    key = box(kw, kw, sl - 7, 0, sd / 2 - kw / 2 + 0.25 * kw, 3 + 3.5).edges("|Z").fillet(kw * 0.45)
    conns = box(14, 14, 12, -F * 0.2, F / 2 + 6, -BL + 4).union(box(14, 12, 10, F * 0.22, F / 2 + 5, -BL + 5))
    return [("servo body", body, col), ("flange", flange.union(pilot), ALU), ("encoder cover", enc, col), ("shaft", shaft, STAINLESS),
            ("key", key, STEEL), ("connectors", conns, PLASTIC)]


GT2 = {"16T": (16, 9.68, 13, 10, 5), "20T": (20, 12.22, 16, 13, 5), "40T": (40, 24.95, 28, 18, 8)}   # teeth, OD, flange, hub d, bore


def b_gt2(v, col):
    z, od, fd, hd, bore = GT2[v]
    teeth_w, fl, hub_l = 7.0, 1.0, 7.0
    pulley = cyl(od, teeth_w, hub_l + fl)
    rg = 0.555
    rc = od / 2 + rg - 0.75
    cuts = [cyl(2 * rg, teeth_w + 2, hub_l + fl - 1, rc * math.cos(2 * math.pi * i / z), rc * math.sin(2 * math.pi * i / z)).val() for i in range(z)]
    pulley = pulley.cut(solid(_cq().Compound.makeCompound(cuts)))
    pulley = pulley.union(cyl(fd, fl, hub_l)).union(cyl(fd, fl, hub_l + fl + teeth_w)).union(cyl(hd, hub_l, 0))
    pulley = pulley.cut(cyl(bore, 40, -5))
    for a in (0, 90):
        pulley = pulley.cut(wp("YZ").center(0, hub_l / 2).circle(1.25).extrude(hd).rotate((0, 0, 0), (0, 0, 1), a))
    return [("pulley", pulley, col)]


def _gear_outline(m, z, alpha=20.0):
    a = math.radians(alpha)
    rp, rb, ra, rf = m * z / 2, m * z * math.cos(a) / 2, m * z / 2 + m, m * z / 2 - 1.25 * m
    inv_a = math.tan(a) - a
    half = math.pi / (2 * z) + inv_a                      # half tooth angle at the base circle
    tmax = math.sqrt((ra / rb) ** 2 - 1)
    flank = []
    for i in range(10):
        t = tmax * i / 9
        x, y = rb * (math.cos(t) + t * math.sin(t)), rb * (math.sin(t) - t * math.cos(t))
        flank.append((math.hypot(x, y), math.atan2(y, x)))
    pts = []
    for k in range(z):
        th = 2 * math.pi * k / z
        r0 = max(rf, 0.2)
        pts.append((r0 * math.cos(th - half), r0 * math.sin(th - half)))
        for r, ph in flank:
            ang = th - half + ph
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        for r, ph in reversed(flank):
            ang = th + half - ph
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        pts.append((r0 * math.cos(th + half), r0 * math.sin(th + half)))
        th2 = 2 * math.pi * (k + 1) / z
        for j in range(1, 4):
            ang = th + half + (th2 - half - th - half) * j / 4
            pts.append((rf * math.cos(ang), rf * math.sin(ang)))
    return pts


def b_gear(v, col):
    m = float(v.split()[0].lstrip("m"))
    z = int(v.split()[1].lstrip("Z"))
    b = {1.0: 10, 1.5: 15, 2.0: 20}.get(m, 10 * m)
    gear = wp().polyline(_gear_outline(m, z)).close().extrude(b)
    pd = m * z
    bore = max(5.0, min(25.0, round(pd * 0.28)))
    hub_d = min(pd - 2.5 * m - 2, bore * 1.9)
    if pd > 26:
        gear = gear.union(cyl(hub_d, b * 0.7, b))
        gear = gear.cut(wp("YZ").center(0, b * 1.35).circle(1.6 if bore < 10 else 2.5).extrude(hub_d))
    gear = gear.cut(cyl(bore, 3 * b, -b))
    if bore >= 10:
        kw = 3 if bore < 12 else 4
        gear = gear.cut(box(kw, kw, 3 * b, 0, bore / 2, -b))
    return [("gear", gear, col)]


JAW = {"D20×L25": (20, 25, 5, 8), "D25×L30": (25, 30, 6.35, 8), "D30×L40": (30, 40, 8, 12)}


def b_jaw(v, col):
    D, L, b1, b2 = JAW[v]
    ts = 0.22 * L
    hl = (L - ts) / 2
    r_in = 0.3 * D
    hub1 = cyl(D, hl, 0)
    hub2 = cyl(D, hl, L - hl)
    for a0 in (0, 120, 240):
        hub1 = hub1.union(sector(r_in, D / 2, a0 - 20, a0 + 20, ts, hl - 0.01))
        hub2 = hub2.union(sector(r_in, D / 2, a0 + 40, a0 + 80, ts, hl + 0.01))
    hub1 = hub1.cut(cyl(b1, L, -1)).cut(wp("YZ").center(0, hl / 2).circle(1.5).extrude(D))
    hub2 = hub2.cut(cyl(b2, L, 1)).cut(wp("YZ").center(0, L - hl / 2).circle(1.5).extrude(D))
    spider = ring(2 * r_in + 0.01, max(b1, b2) + 1.5, ts, hl)
    for a in range(30, 360, 60):
        spider = spider.union(sector(r_in - 0.01, D / 2 - 0.6, a - 9.5, a + 9.5, ts, hl))
    return [("hub A", hub1, col), ("hub B", hub2, col), ("spider", spider, "#e0a321")]


SPRING = {"OD10×L30": (10, 5.2, 30, 1.9, 1.3, 4.0), "OD16×L50": (16, 8.3, 50, 3.6, 2.0, 5.6), "OD20×L60": (20, 10.4, 60, 4.5, 2.6, 6.6)}   # OD, ID, L, radial, axial, pitch


def b_spring(v, col):
    od, idv, L, wr, wa, p = SPRING[v]
    rm = (od + idv) / 4
    coil = helix_sweep(lambda q: q.rect(wr, wa), rm, p, L + 2 * p, z0=-p)
    coil = coil.intersect(cyl(od + 2, L, 0))
    return [("die spring", coil, col)]


# ------------------------------------------------------------------ structural sections (short cut length shown)

def _hollow(b, h, t, L):
    ro, ri = 1.5 * t, 0.5 * t                             # radii used for the tabulated section properties (250x250x8 -> A = 7634.2 mm2, as the catalog)
    outer = wp().sketch().rect(b, h).vertices().fillet(ro).finalize().extrude(L)
    inner = wp().workplane(offset=-1).sketch().rect(b - 2 * t, h - 2 * t).vertices().fillet(ri).finalize().extrude(L + 2)
    return outer.cut(inner)


def b_shs(v, col):
    b, _, t = (float(x) for x in v.split("×"))
    return [("SHS", _hollow(b, b, t, max(300.0, 2 * b)), col)]


def b_rhs(v, col):
    h, b, t = (float(x) for x in v.split("×"))
    return [("RHS", _hollow(h, b, t, max(300.0, 2 * h)), col)]


IBEAM = {"IPE 160": (160, 82, 5.0, 7.4, 9), "IPE 200": (200, 100, 5.6, 8.5, 12), "HEA 200": (190, 200, 6.5, 10, 18), "HEB 200": (200, 200, 9, 15, 18)}


def b_ibeam(v, col):
    h, b, tw, tf, r = IBEAM[v]
    pts = [(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, -h / 2 + tf), (tw / 2, -h / 2 + tf), (tw / 2, h / 2 - tf), (b / 2, h / 2 - tf),
           (b / 2, h / 2), (-b / 2, h / 2), (-b / 2, h / 2 - tf), (-tw / 2, h / 2 - tf), (-tw / 2, -h / 2 + tf), (-b / 2, -h / 2 + tf)]
    L = max(300.0, 2 * h)
    beam = wp().polyline(pts).close().extrude(L)
    beam = fillet_where(beam, r, lambda e: e.geomType() == "LINE" and abs(abs(e.Center().x) - tw / 2) < 1e-3 and abs(abs(e.Center().y) - (h / 2 - tf)) < 1e-3)
    return [(v, beam, col)]


ANGLE = {"L40×40×4": (40, 4, 6, 3), "L50×50×5": (50, 5, 7, 3.5), "L65×65×6": (65, 6, 8.5, 4)}


def b_angle(v, col):
    a, t, r1, r2 = ANGLE[v]
    L = 300.0
    pts = [(0, 0), (a, 0), (a, t), (t, t), (t, a), (0, a)]
    sec = wp().polyline(pts).close().extrude(L)
    sec = fillet_where(sec, r1, lambda e: e.geomType() == "LINE" and abs(e.Center().x - t) < 1e-3 and abs(e.Center().y - t) < 1e-3)
    sec = fillet_where(sec, r2, lambda e: e.geomType() == "LINE" and ((abs(e.Center().x - a) < 1e-3 and abs(e.Center().y - t) < 1e-3) or (abs(e.Center().x - t) < 1e-3 and abs(e.Center().y - a) < 1e-3)))
    return [(v, sec, col)]


TSLOT = {"2020": (20, 6.2, 1.8, 11.0, 6.1, 4.2, 1.0), "3030": (30, 8.2, 2.2, 16.5, 9.0, 6.8, 1.5), "4040": (40, 8.2, 4.3, 20.0, 12.2, 8.5, 2.0)}   # s, slot, lip, cavity w, depth, bore, r


def b_tslot(v, col):
    s, wo, tl, wc, dc, bore, r = TSLOT[v.split()[0]]
    L = 200.0
    prof = wp().sketch().rect(s, s).vertices().fillet(r).finalize().extrude(L)
    cuts = []
    k = max(0.0, (wc - wo) / 2)
    y0 = s / 2
    side = [(-wo / 2, y0 + 1), (-wo / 2, y0 - tl), (-wc / 2, y0 - tl), (-wc / 2, y0 - dc + k * 0.9), (-wo / 2 - 0.3, y0 - dc), (wo / 2 + 0.3, y0 - dc),
            (wc / 2, y0 - dc + k * 0.9), (wc / 2, y0 - tl), (wo / 2, y0 - tl), (wo / 2, y0 + 1)]
    for a in (0, 90, 180, 270):
        cuts.append(wp().workplane(offset=-1).polyline(side).close().extrude(L + 2).rotate((0, 0, 0), (0, 0, 1), a).val())
    cuts.append(cyl(bore, L + 2, -1).val())
    if s >= 30:
        for sx in (-1, 1):
            for sy in (-1, 1):
                cuts.append(cyl((0.18 if s >= 40 else 0.16) * s, L + 2, -1, sx * 0.36 * s, sy * 0.36 * s).val())
    return [("profile " + v, prof.cut(solid(_cq().Compound.makeCompound(cuts))), col)]


BRACKET = {"2020": (20, 17, 3.0, 5.5, 6.0), "3030": (30, 26, 4.0, 6.6, 8.0), "4040": (40, 35, 4.5, 8.5, 8.0)}   # leg, width, t, hole, key


def b_bracket(v, col):
    a, w, t, hd, key = BRACKET[v]
    br = box(a, w, t, a / 2, 0, 0).union(box(t, w, a, t / 2, 0, 0))
    tri = wp("XZ").polyline([(t, t), (a - 1, t), (t, a - 1)]).close().extrude(t)
    for sy in (-1, 1):
        br = br.union(tri.translate((0, sy * (w / 2 - t / 2) + t / 2, 0)))
    br = br.cut(wp().center(a * 0.6, 0).slot2D(hd * 1.5, hd, 0).extrude(t + 2).translate((0, 0, -1)))
    br = br.cut(wp("YZ").center(0, a * 0.6).slot2D(hd * 1.5, hd, 90).extrude(t + 2).translate((-1, 0, 0)))
    br = br.union(box(a * 0.55, key, 1.5, a * 0.6, 0, -1.5)).union(box(1.5, key, a * 0.55, -0.75, 0, a * 0.6 - a * 0.275 + 0.0))
    return [("bracket", br, col)]


ISO15552 = {"Ø32×50": (32, 45, 32.5, 12, 10, 94, 26, 6), "Ø40×50": (40, 54, 38.0, 16, 12, 105, 30, 6), "Ø50×50": (50, 64, 46.5, 20, 16, 106, 37, 8)}  # bore, E, TG, rod, thread, base length, WH, M


def b_iso15552(v, col):
    bore, E, TG, rd, th, L0, WH, M = ISO15552[v]
    stroke = 50.0
    Lb = L0 + stroke
    cap_r, cap_f = 22.0, 26.0
    tube = wp().sketch().rect(E - 1.5, E - 1.5).vertices().fillet(E * 0.12).finalize().extrude(Lb - cap_r - cap_f).translate((0, 0, cap_r))
    for a in (0, 90, 180, 270):
        tube = tube.cut(box(5.5, 4, Lb, 0, 0, -1).translate((0, (E - 1.5) / 2 - 1.5, 0)).rotate((0, 0, 0), (0, 0, 1), a))
    caps = None
    for z0, hc in ((0, cap_r), (Lb - cap_f, cap_f)):
        c = box(E, E, hc, 0, 0, z0).edges("|Z").chamfer(E * 0.12)
        for sx in (-1, 1):
            for sy in (-1, 1):
                c = c.cut(cyl(M * 0.84, 14, z0 - 0.01 if z0 == 0 else z0 + hc - 13.99, sx * TG / 2, sy * TG / 2))
        c = c.cut(wp("XZ").workplane(offset=-E / 2 - 1).center(0, z0 + hc / 2).circle(4.5 if bore < 50 else 6).extrude(8))
        caps = c if caps is None else caps.union(c)
    boss = cyl(rd + 14, 4, Lb)
    rod = cyl(rd, WH + 2, Lb).faces(">Z").edges().chamfer(0.6).union(cyl(th, 20, Lb + WH + 2).faces(">Z").edges().chamfer(0.8))
    nut = hexprism({10: 17, 12: 19, 16: 24}[th], {10: 6, 12: 7, 16: 8}[th], Lb + WH + 2, hole=th * 0.85)
    return [("barrel", tube, col), ("end caps", caps.union(boss), ALU), ("piston rod", rod, STAINLESS), ("rod nut", nut, ZINC)]


SDA = {"SDA20×20": (38, 20, 10, 5, 45), "SDA25×25": (40, 25, 12, 5, 52), "SDA32×30": (45, 30, 16, 8, 55)}  # sq, stroke, rod, thread, body L


def b_sda(v, col):
    sq, stroke, rd, th, L = SDA[v]
    body = wp().sketch().rect(sq, sq).vertices().fillet(sq * 0.1).finalize().extrude(L)
    p = sq * 0.74
    for sx in (-1, 1):
        for sy in (-1, 1):
            body = body.cut(cyl(5.5, L + 2, -1, sx * p / 2, sy * p / 2)).cut(cyl(9.5, 5.5, L - 5.5 + 0.01, sx * p / 2, sy * p / 2))
    body = body.union(cyl(rd + 10, 1.5, L)).cut(cyl(rd + 0.4, 3, L - 1))
    for z in (8, L - 8):
        body = body.cut(wp("XZ").workplane(offset=-sq / 2 - 1).center(0, z).circle(2.6).extrude(9))
    rod = cyl(rd, 6, L).cut(cyl(th * 0.84, 15, L - 8))
    return [("body", body, col), ("rod", rod, STAINLESS)]


PC = {"Ø6-1/8\"": (6, 9.7, 7.0, 12, 11.5, 22), "Ø8-1/4\"": (8, 13.2, 9.0, 14, 13.5, 26), "Ø10-3/8\"": (10, 16.7, 10.0, 17, 16.5, 30)}  # tube, R thread d, thread L, hex, body d, total


def b_pcfit(v, col):
    tube, rd, tlen, hx, bd, L = PC[v]
    thread = cyl(rd, tlen, 0).faces("<Z").edges().chamfer(0.8)
    hexp = hexprism(hx, 5, tlen)
    body = cyl(bd, L - tlen - 5 - 2.5, tlen + 5)
    body = body.cut(cyl(tube + 0.1, 40, -5))
    collar = ring(tube + 4.5, tube + 0.1, 3.5, L - 3.5).union(ring(tube + 2.2, tube + 0.1, 2, L - 5))
    tube_stub = ring(tube, tube - 2, 12, L - 4)
    return [("fitting", thread.union(hexp).union(body).cut(cyl(tube * 0.6, 60, -10)), ZINC), ("release collar", collar, col),
            ("tube (PU, shown for scale)", tube_stub, "#4b9fe1")]


def b_safety_coupling(v, col):
    d = {"Ø8 mm": 8, "Ø10 mm": 10, "Ø12 mm": 12}[v]
    sleeve = cyl(26, 30, 0)
    knurl = [box(1.2, 2, 22, 13, 0, 4).rotate((0, 0, 0), (0, 0, 1), 360 * i / 24).val() for i in range(24)]
    sleeve = sleeve.cut(solid(_cq().Compound.makeCompound(knurl))).cut(cyl(16, 40, -5))
    body = cyl(18, 34, -4).union(hexprism(22, 8, -12)).cut(cyl(9, 60, -20))
    tail = cyl(d, 18, 30).union(cyl(d + 1.6, 3, 34)).union(cyl(d + 1.6, 3, 40)).cut(cyl(d - 3, 40, 20))
    return [("sleeve", sleeve, col), ("body", body, BRASS), ("hose tail", tail, BRASS)]


def b_dry_break(v, col):
    dn = {"DN6": 6, "DN9": 9, "DN12": 12}[v]
    D = 20 + dn
    male = cyl(D * 0.62, 30, 0).union(hexprism(D * 0.75, 8, 30)).union(cyl(D * 0.6, 12, 38)).cut(cyl(dn, 80, -5))
    female = cyl(D, 32, 38).cut(cyl(D * 0.65, 34, 37)).union(ring(D + 2, D * 0.65, 8, 52)).union(cyl(D * 0.62, 6, 70)).cut(cyl(dn, 80, 30))
    return [("plug", male, STAINLESS), ("socket", female, col)]


def b_oring(v, col):
    idv, cs = {"ID 20 × CS 1.8": (20, 1.8), "ID 24.7 × CS 2.65": (24.7, 2.65), "ID 30 × CS 3.55": (30, 3.55)}[v]
    tor = _cq().Solid.makeTorus((idv + cs) / 2, cs / 2)
    return [("o-ring", solid(tor), col)]


def b_oilseal(v, col):
    d, D, b = (float(x) for x in v.split("×"))
    r, R, w = d / 2, D / 2, (D - d) / 2
    pts = [(R, 0), (R, b), (r + 0.30 * w, b), (r, 0.86 * b), (r + 0.22 * w, 0.74 * b), (r + 0.30 * w, 0.52 * b), (r, 0.30 * b),
           (r + 0.14 * w, 0.06 * b), (r + 0.40 * w, 0.20 * b), (R - 0.22 * w, 0.62 * b), (R - 0.22 * w, 0)]
    seal = rev(pts)
    p1, p2 = (r + 0.40 * w, 0.20 * b), (R - 0.22 * w, 0.62 * b)
    dr, dz = p2[0] - p1[0], p2[1] - p1[1]
    n = math.hypot(dr, dz)
    rs = 0.085 * w
    mx, mz = p1[0] + 0.35 * dr, p1[1] + 0.35 * dz
    cr, cz = mx + dz / n * rs * 1.05, mz - dr / n * rs * 1.05
    spring = solid(_cq().Solid.makeTorus(cr, rs)).translate((0, 0, cz))
    case = ring(2 * (R - 0.06 * w), 2 * (R - 0.16 * w), b * 0.85, b * 0.1).union(ring(2 * (R - 0.06 * w), 2 * (r + 0.36 * w), 0.6, b - 0.8))
    return [("seal (NBR)", seal, col), ("garter spring", spring, STEEL), ("metal case (inside)", case, "#7c848d")]


def b_rope(v, col):
    d = float(v.replace("Ø", "").replace("mm", "").strip())
    L, lay = 60.0, 6.5 * d
    ds = d / 3.0
    rc = (d - ds) / 2
    strands = [helix_sweep(lambda q: q.circle(ds / 2 * 0.98), rc, lay, L + lay * 0.2, z0=-lay * 0.1, angle=60 * k).val() for k in range(6)]
    rope = solid(_cq().Compound.makeCompound(strands)).intersect(cyl(d + 2, L, 0))
    core = cyl(ds * 1.02, L, 0)
    return [("6 outer strands", rope, col), ("IWRC core", core, "#6c757e")]


# ------------------------------------------------------------------ electrical and enclosure hardware

def b_dinrail(v, col):
    h, t = {"35×7.5×1.0 mm": (7.5, 1.0), "35×15×1.5 mm": (15.0, 1.5)}[v]
    L = 200.0
    wb = 27.0
    pts = [(-17.5, h), (-wb / 2 + t, h), (-wb / 2 + t, t), (wb / 2 - t, t), (wb / 2 - t, h), (17.5, h), (17.5, h - t), (wb / 2, h - t),
           (wb / 2, 0), (-wb / 2, 0), (-wb / 2, h - t), (-17.5, h - t)]
    rail = wp("XZ").polyline(pts).close().extrude(-L)
    slots = [wp().center(0, 12.5 + i * 25).slot2D(15, 6.2, 90).extrude(t + 2).translate((0, 0, -1)).val() for i in range(int((L - 12.5) // 25))]
    return [("DIN rail", rail.cut(solid(_cq().Compound.makeCompound(slots))), col)]


SENSOR = {"M8": (8, 45, 13, 3.0), "M12": (12, 52, 17, 4.0), "M18": (18, 62, 24, 4.0)}   # thread, L, nut s, nut m


def b_sensor(v, col):
    d, L, s, m = SENSOR[v.split()[0]]
    face = 4.0
    conn_l = 12.0 if d > 8 else 9.0
    barrel = cyl(d, L - face - conn_l, face)
    pitch = 1.0
    grooves = [ring(d + 1, d - 0.6 * pitch, 0.35, z).val() for z in [face + 1 + i * pitch for i in range(int((L - face - conn_l - 2) / pitch))]]
    barrel = barrel.cut(solid(_cq().Compound.makeCompound(grooves)))
    cap = cyl(d - 0.8, face, 0).faces("<Z").edges().chamfer(0.4)
    conn = cyl(8 if d > 8 else 6, conn_l, L - conn_l).union(ring(d * 0.95, d * 0.8, 2.5, L - conn_l))
    led = ring(d * 0.8, d * 0.7, 1.2, L - conn_l + 2.5)
    nuts = hexprism(s, m, L * 0.35, hole=d).union(hexprism(s, m, L * 0.35 + 6, hole=d))
    return [("barrel", barrel, STAINLESS), ("sensing face", cap, col), ("connector", conn.union(led), PLASTIC), ("lock nuts", nuts, STAINLESS)]


def b_limit(v, col):
    if v.startswith("Microswitch"):
        L, H, T, pitch, hole = 27.8, 15.9, 10.3, 22.2, 3.1
        body = box(L, T, H, 0, 0, 0)
        for sx in (-1, 1):
            body = body.cut(wp("XZ").workplane(offset=-T / 2 - 1).center(sx * pitch / 2, 5.1).circle(hole / 2).extrude(T + 2))
        plunger = box(2.6, 3.6, 1.2, 4.8, 0, H)
        lever = box(26, 4.0, 0.5, -1.5, 0, H + 1.3).rotate((-12.5, 0, H + 1.3), (-12.5, 1, H + 1.3), -6)
        roller = wp("XZ").workplane(offset=-2.4).center(11.5, H + 5.6).circle(2.4).extrude(4.8)
        terms = None
        for x in (-10.3, 0.0, 10.3):
            t = box(3.2, 0.5, 9, x, 0, -9).union(box(1.0, 0.6, 2.5, x, 0, -9))
            terms = t if terms is None else terms.union(t)
        return [("switch body", body, col), ("plunger", plunger, "#c94b3b"), ("roller lever", lever, STAINLESS), ("roller", roller, PLASTIC), ("terminals", terms, BRASS)]
    L, H, T = 64.0, 28.0, 25.0
    body = box(L - 18, T, H, -9, 0, 0).union(box(18, 20, H * 0.75, L / 2 - 9, 0, 0))
    arm = box(4, 4, 26, L / 2 - 9, 0, H * 0.75)
    roller = wp("XZ").workplane(offset=-4).center(L / 2 - 9, H * 0.75 + 30).circle(9).extrude(8)
    return [("switch body", body, col), ("lever", arm, STAINLESS), ("roller", roller, PLASTIC)]


FAN = {"40×40×10": (40, 10, 32, 3.4), "60×60×25": (60, 25, 50, 4.3), "80×80×25": (80, 25, 71.5, 4.3), "120×120×25": (120, 25, 105, 4.3)}


def b_fan(v, col):
    S, T, P, hd = FAN[v]
    bore = S * 0.94
    frame = box(S, S, T, 0, 0, 0).edges("|Z").fillet(S * 0.06).cut(cyl(bore, T + 2, -1))
    for sx in (-1, 1):
        for sy in (-1, 1):
            frame = frame.cut(cyl(hd, T + 2, -1, sx * P / 2, sy * P / 2))
    hub_d = S * 0.42
    struts = None
    for a in (45, 135, 225, 315):
        s = box(S * 0.48, 1.6, 2.5, S * 0.24, 0, 0).rotate((0, 0, 0), (0, 0, 1), a)
        struts = s if struts is None else struts.union(s)
    hub = cyl(hub_d, T - 1.5, 0.5).edges(">Z").fillet(1.0)
    blades = []
    nb = 7
    span = (bore - hub_d) / 2 - 0.8
    chord = (math.pi * hub_d / nb) * 1.25
    for i in range(nb):
        bl = box(span + 2, chord, 0.9, hub_d / 2 + span / 2 - 1, 0, -0.45).rotate((0, 0, 0), (1, 0, 0), 38).translate((0, 0, T / 2))
        blades.append(bl.rotate((0, 0, 0), (0, 0, 1), 360.0 * i / nb).val())
    rotor = hub.union(solid(_cq().Compound.makeCompound(blades)).intersect(cyl(bore - 1.2, T - 1, 0.5)))
    label = cyl(hub_d * 0.8, 0.2, T - 1.0 + 0.01)
    return [("frame", frame.union(struts), col), ("rotor", rotor, "#454b55"), ("label", label, "#d9d9d9")]


def b_gst18(v, col):
    n = 3 if v.startswith("3") else 5
    plug = box(46, 28, 15, 0, 0, 0).edges("|Z").fillet(6).edges(">Z").fillet(1.5)
    plug = plug.cut(box(30, 18, 3, -4, 0, 13))
    latch = box(10, 14, 4, 19, 0, 11).edges("|Z").fillet(2)
    grip = None
    for i in range(6):
        g = box(1.2, 26, 0.8, -18 + i * 3, 0, 15)
        grip = g if grip is None else grip.union(g)
    pins = None
    for i in range(n):
        p = wp("YZ").workplane(offset=-23 - 6).center(-9 + 18.0 * i / max(1, n - 1), 7.5).circle(1.0 if n == 5 else 1.25).extrude(6.5)
        pins = p if pins is None else pins.union(p)
    return [("connector body", plug.union(grip), col), ("latch", latch, "#f4f4f4"), ("contacts", pins, BRASS)]


GX = {"GX12": (12, 15, 36), "GX16": (16, 19, 45), "GX20": (20, 24, 52)}   # thread, coupling ring d, length


def b_gx(v, col):
    d, rd, L = GX[v.split()[0]]
    socket_rear = cyl(d * 0.8, L * 0.35, 0)
    panel_nut = hexprism(d + 6, 3, L * 0.35 + 1, hole=d)
    flange = cyl(d + 5, 2.5, L * 0.35 + 4.2)
    thread = cyl(d, L * 0.2, L * 0.35)
    ring_ = cyl(rd, L * 0.3, L * 0.55)
    knurl = [box(1.0, 1.6, L * 0.24, rd / 2, 0, L * 0.58).rotate((0, 0, 0), (0, 0, 1), 360 * i / 30).val() for i in range(30)]
    ring_ = ring_.cut(solid(_cq().Compound.makeCompound(knurl)))
    boot = cyl(rd * 0.85, L * 0.15, L * 0.85).faces(">Z").edges().chamfer(1.5)
    cups = None
    for i in range(4):
        a = 2 * math.pi * i / 4
        c = cyl(1.4, 4, -4, d * 0.22 * math.cos(a), d * 0.22 * math.sin(a))
        cups = c if cups is None else cups.union(c)
    return [("socket body", socket_rear.union(thread).union(flange), col), ("panel nut", panel_nut, col), ("plug coupling ring", ring_, col),
            ("cable boot", boot, PLASTIC), ("solder cups", cups, BRASS)]


LRS = {"LRS-100": (129, 97, 30), "LRS-150": (159, 97, 30), "LRS-350": (215, 115, 30)}


def b_lrs(v, col):
    L, W, H = LRS[v]
    term_l = 18.0
    case = box(L, W, H, 0, 0, 0)
    case = case.cut(box(term_l, W - 4, 12, -L / 2 + term_l / 2 - 0.01, 0, H - 12 + 0.01))
    holes = []
    pitch, dh = 4.6, 3.4
    x0, x1 = -L / 2 + term_l + 6, L / 2 - 6
    j = 0
    y = -W / 2 + 7
    while y < W / 2 - 7:
        x = x0 + (pitch / 2 if j % 2 else 0)
        while x < x1:
            holes.append(cyl(dh, 1.2, H - 1.0, x, y).val())
            x += pitch
        y += pitch * 0.866
        j += 1
    case = case.cut(solid(_cq().Compound.makeCompound(holes)))
    n_t = 9 if L > 200 else 7
    block = box(term_l - 4, W - 8, 9, -L / 2 + term_l / 2, 0, H - 21)
    screws = [cyl(4.2, 1.5, H - 12, -L / 2 + term_l / 2, -W / 2 + 8 + i * (W - 16) / (n_t - 1)).val() for i in range(n_t)]
    for i in range(n_t - 1):
        block = block.union(box(term_l - 4, 0.8, 5, -L / 2 + term_l / 2, -W / 2 + 8 + (i + 0.5) * (W - 16) / (n_t - 1), H - 12))
    led = cyl(3, 1, H - 12, -L / 2 + term_l / 2 + 2, W / 2 - 3.5)
    return [("case", case, col), ("terminal block", block, PLASTIC), ("terminal screws", solid(_cq().Compound.makeCompound(screws)), ZINC),
            ("LED", led, "#3ddc84")]


def b_board(v, col):
    if v.startswith("Raspberry"):
        L, W, t = 85.0, 56.0, 1.4
        pcb = box(L, W, t, L / 2, W / 2, 0).edges("|Z").fillet(3.0)
        for x, y in ((3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)):
            pcb = pcb.cut(cyl(2.75, t + 2, -1, x, y))
        parts = [("PCB", pcb, col)]
        hdr = box(50.8, 5.08, 2.5, 3.5 + 29, 52.5, t)
        pins = [box(0.64, 0.64, 8.5, 3.5 + 29 - 24.13 + 2.54 * i, 52.5 + 1.27 * s, t + 0.01).val() for i in range(20) for s in (-1, 1)]
        parts += [("GPIO header", hdr, PLASTIC), ("GPIO pins", solid(_cq().Compound.makeCompound(pins)), "#d6b65a")]
        parts += [("Ethernet RJ45", box(21.0, 16.0, 13.5, L - 10.5 + 2.8, 45.75, t), STAINLESS),
                  ("USB 3.0 / 2.0", box(17.5, 14.7, 16.0, L - 8.75 + 2.0, 27.0, t).union(box(17.5, 14.7, 16.0, L - 8.75 + 2.0, 9.0, t)), STAINLESS),
                  ("USB-C power", box(9.0, 7.5, 3.3, 3.5 + 7.7, 3.75 - 1.0, t), STAINLESS),
                  ("micro HDMI x2", box(7.5, 6.5, 3.0, 3.5 + 22.5, 3.25 - 1.0, t).union(box(7.5, 6.5, 3.0, 3.5 + 36.0, 3.25 - 1.0, t)), STAINLESS),
                  ("audio jack", box(7.0, 12.5, 6.0, 3.5 + 50.0, 6.25 - 2.5, t).union(wp("XZ").workplane(offset=2.5).center(3.5 + 50, t + 3).circle(3).extrude(2.5)), PLASTIC),
                  ("SoC", box(15, 15, 2.4, 29.0, 32.5, t), "#c0c4c8"), ("RAM", box(10, 14, 1.2, 44.5, 32.5, t), PLASTIC),
                  ("microSD", box(12, 11, 1.4, 6.0, 28.0, -1.4), STAINLESS)]
        return parts
    L, W, t = 68.6, 53.3, 1.6
    pcb = box(L, W, t, L / 2, W / 2, 0)
    for x, y in ((14.0, 2.5), (15.3, 50.7), (66.1, 7.6), (66.1, 35.5)):
        pcb = pcb.cut(cyl(3.2, t + 2, -1, x, y))
    return [("PCB", pcb, "#1a5fa8"), ("USB-B", box(16.0, 12.0, 11.0, 8.0 - 6.3, 38.1, t), STAINLESS), ("DC jack", box(13.5, 9.0, 11.0, 6.75 - 1.8, 7.6, t), PLASTIC),
            ("ATmega328P DIP-28", box(35.6, 7.6, 3.5, 47.0, 22.0, t + 3.0), PLASTIC), ("IC socket", box(37, 10, 3.0, 47.0, 22.0, t), "#8a8f96"),
            ("headers", box(2.54 * 10, 2.54, 8.5, 45.0, 50.8, t).union(box(2.54 * 8, 2.54, 8.5, 26.0, 50.8, t)).union(box(2.54 * 8, 2.54, 8.5, 30.0, 2.54, t)).union(box(2.54 * 6, 2.54, 8.5, 54.0, 2.54, t)), PLASTIC),
            ("crystal", box(11, 4.5, 3.5, 30.0, 30.0, t), STAINLESS)]


HINGE = {"30×30 (4×M5)": (30, 3.5, 5.5, 17, 7), "40×40 (4×M6)": (40, 4.0, 6.6, 23, 8), "60×60 nặng (4×M8)": (60, 5.0, 9.0, 36, 11)}   # size, t, hole, pitch, knuckle d


def b_hinge(v, col):
    S, t, hd, p, kd = HINGE[v]
    leaf_w = S / 2 - kd * 0.2
    leaves, knuckles = None, None
    for sx in (-1, 1):
        leaf = box(leaf_w, S, t, sx * (leaf_w / 2 + kd * 0.2), 0, 0)
        for sy in (-1, 1):
            hx = sx * (kd * 0.2 + leaf_w * 0.55)
            leaf = leaf.cut(cyl(hd, t + 2, -1, hx, sy * p / 2)).cut(cyl(hd * 1.8, hd * 0.45, t - hd * 0.45 + 0.01, hx, sy * p / 2))
        leaves = leaf if leaves is None else leaves.union(leaf)
    for i, sx in enumerate((-1, 1, -1)):
        k = wp("XZ").workplane(offset=-S / 2 + i * S / 3 + 0.15).center(0, kd / 2).circle(kd / 2).extrude(S / 3 - 0.3)
        knuckles = k if knuckles is None else knuckles.union(k)
    pin = wp("XZ").workplane(offset=S / 2 + 0.5).center(0, kd / 2).circle(kd * 0.18).extrude(-(S + 1))
    return [("leaves", leaves, col), ("knuckles", knuckles, col), ("pin", pin, STAINLESS)]


FOOT = {"D50-M10×80": (50, 20, 10, 80, 17), "D60-M12×100": (60, 24, 12, 100, 19), "D80-M16×120": (80, 30, 16, 120, 24)}   # pad d, base h, M, stud L, nut s


def b_foot(v, col):
    D, Hb, M, Ls, s = FOOT[v]
    pad = cyl(D, Hb * 0.25, 0).edges(">Z").fillet(1.0)
    base = rev([(0, Hb * 0.25), (D / 2 - 1, Hb * 0.25), (D / 2 - 1, Hb * 0.4), (D * 0.22, Hb * 0.85), (D * 0.22, Hb), (0, Hb)])
    ball = wp().workplane(offset=Hb).sphere(M * 0.75)
    stud = cyl(M, Ls, Hb).faces(">Z").edges().chamfer(1.0)
    nut_s, nut_m = ISO4032.get(M, (s, 0.8 * M))
    nuts = hexprism(nut_s, nut_m, Hb + 4, hole=M).union(hexprism(nut_s, nut_m, Hb + Ls * 0.7, hole=M))
    return [("rubber pad", pad, col), ("base", base, ZINC), ("ball joint", ball, ZINC), ("stud", stud, ZINC), ("nuts", nuts, ZINC)]


CASTER = {"Ø75": (75, 105, 95, 67, 75, 45, 25), "Ø100": (100, 130, 105, 80, 80, 60, 32), "Ø125": (125, 155, 105, 80, 80, 60, 36)}   # wheel, H, plate, holes, width


def b_caster(v, col):
    Dw, H, px, py, hx, hy, ww = CASTER[v.split()[0]]
    pt = 3.5
    plate = box(px, py, pt, 0, 0, H - pt).edges("|Z").fillet(6)
    for sx in (-1, 1):
        for sy in (-1, 1):
            plate = plate.cut(cyl(9, pt + 2, H - pt - 1, sx * hx / 2, sy * hy / 2))
    race = cyl(px * 0.62, 7, H - pt - 7).union(cyl(px * 0.55, 3, H - pt - 10))
    offs = Dw * 0.3
    zc = Dw / 2
    fork_top = H - pt - 10
    legs = None
    for sy in (-1, 1):
        leg = wp("YZ").polyline([(-12, fork_top), (12, fork_top), (offs + 9, zc + 4), (offs + 9, zc - 9), (offs - 9, zc - 9), (-12, fork_top - 12)]).close().extrude(3)
        leg = leg.rotate((0, 0, 0), (0, 0, 1), 90).translate((0, sy * (ww / 2 + 4) + (1.5 if sy < 0 else -1.5) - 0.0, 0))
        legs = leg if legs is None else legs.union(leg)
    bridge = box(px * 0.5, ww + 14, 4, 0, 0, fork_top - 4)
    wheel_c = (offs, 0, zc)
    tread = wp("XZ").workplane(offset=-ww / 2).center(offs, zc).circle(Dw / 2).circle(Dw * 0.36).extrude(ww).edges().fillet(ww * 0.18)
    core = wp("XZ").workplane(offset=-ww / 2 + 1).center(offs, zc).circle(Dw * 0.36 + 0.01).circle(6).extrude(ww - 2)
    hub = wp("XZ").workplane(offset=-ww / 2 - 1).center(offs, zc).circle(14).circle(5).extrude(ww + 2)
    axle = wp("XZ").workplane(offset=-(ww / 2 + 9)).center(offs, zc).circle(5).extrude(ww + 18)
    nut = wp("XZ").workplane(offset=-(ww / 2 + 9)).center(offs, zc).polygon(6, 17 / math.cos(math.radians(30))).extrude(-7)
    zt = zc + Dw / 2 + 2.5                                   # total-lock brake: pad over the tread, strap up to the fork bridge, pedal forward
    brake = box(Dw * 0.28, ww * 0.7, 3, offs + Dw * 0.08, 0, zt).union(box(3, ww * 0.7, fork_top - 4 - zt + 0.01, offs - Dw * 0.06, 0, zt))
    brake = brake.union(box(Dw * 0.22, ww * 0.9, 3, offs + Dw * 0.08 + Dw * 0.25, 0, zt + 4).edges("|Y").fillet(1.2))
    return [("tread", tread, col), ("wheel core", core, "#d9dde2"), ("hub", hub, STEEL), ("top plate", plate.union(race), ZINC),
            ("fork", legs.union(bridge), ZINC), ("axle bolt", axle.union(nut), ZINC), ("brake pedal", brake, "#c0392b")]


HANDLE = {"CC=96mm (M5)": (96, 32, 8, 5), "CC=128mm (M6, H=40)": (128, 40, 10, 6), "CC=160mm (M8, H=48)": (160, 48, 12, 8)}


def b_handle(v, col):
    cc, H, d, M = HANDLE[v]
    R = 1.5 * d
    top = H - d / 2
    cq = _cq()
    path = (cq.Workplane("XZ").moveTo(-cc / 2, 0).lineTo(-cc / 2, top - R).radiusArc((-cc / 2 + R, top), R)
            .lineTo(cc / 2 - R, top).radiusArc((cc / 2, top - R), R).lineTo(cc / 2, 0))
    prof = cq.Workplane(cq.Plane(origin=(-cc / 2, 0, 0), xDir=(1, 0, 0), normal=(0, 0, 1))).circle(d / 2)
    bar = prof.sweep(path, transition="round")
    for sx in (-1, 1):
        bar = bar.union(cyl(d * 1.35, 3, 0, sx * cc / 2)).cut(cyl(M * 0.84, M * 1.6, -0.01, sx * cc / 2))
    return [("handle", bar, col)]


# ------------------------------------------------------------------ registry: item id -> (builder, variants, default, note)

_STD = "kích thước theo bảng tiêu chuẩn"
_TYP = "hình dạng điển hình theo catalog, chi tiết nhỏ khác nhau giữa các hãng"
_THREAD = "ren vẽ trụ trơn ở đường kính danh nghĩa"

PARTS = {
    "iso-4762-shcs": (b_iso4762, ["M3×10", "M4×12", "M5×16", "M6×20", "M8×25", "M10×30", "M12×40", "M16×50"], "M6×20", _STD + " ISO 4762; " + _THREAD),
    "iso-4017-hex-bolt": (b_iso4017, ["M6×20", "M8×30", "M10×40", "M12×50", "M16×45", "M20×60", "M24×80"], "M16×45", _STD + " ISO 4017; " + _THREAD),
    "iso-10642-csunk": (b_din7991, ["M3×10", "M4×12", "M5×16", "M6×20", "M8×25", "M10×30", "M12×40"], "M6×20", _STD + " DIN 7991 (như key_dims); " + _THREAD),
    "iso-4032-hex-nut": (b_iso4032, ["M3", "M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20"], "M8", _STD + " ISO 4032; lỗ ở đường kính chân ren"),
    "din-985-nyloc-nut": (b_din985, ["M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20"], "M8", _STD + " DIN 985 (s, h); chiều cao phần lục giác ước theo catalog"),
    "iso-7089-washer": (b_iso7089, ["M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20"], "M8", _STD + " ISO 7089"),
    "din-127-spring-washer": (b_din127, ["M4", "M5", "M6", "M8", "M10", "M12", "M16"], "M8", _STD + " DIN 127 B (d1, d2, s); độ vênh minh hoạ"),
    "iso-2338-dowel-pin": (b_iso2338, ["Ø4×16", "Ø5×20", "Ø6×24", "Ø8×32", "Ø10×40"], "Ø6×24", _STD + " ISO 2338 (đầu vát 15°)"),
    "din-471-circlip": (b_din471, ["d8", "d10", "d12", "d15", "d20", "d25", "d30"], "d20", "s, d3, lỗ kìm theo DIN 471; độ côn bản rộng ước lượng"),
    "brass-heat-set-insert": (b_insert, list(INSERT), "M3×5.7", "OD/L theo key_dims (kiểu CNC Kitchen); vân nhám minh hoạ"),
    "t-nut-m5-m8": (b_tnut, list(TNUT), "2020-M5", "W/H theo key_dims; " + _TYP),
    "hilti-has-u-m16": (b_hasu, list(HASU), "M16", "chiều dài thanh theo HAS-U tiêu chuẩn; đai ốc ISO 4032 + long đen ISO 7089"),
    "iso-15-bearing-608": (b_bearing, list(BRG), "6204", _STD + " ISO 15 (d×D×B, vát r); nắp chắn 2Z"),
    "ucp-pillow-block": (b_ucp, list(UCP), "UCP204", "H, L, J, A, N, H1, H2, B, S theo catalog UCP (NTN/SKF); gờ đúc đơn giản hoá"),
    "din-1494-bushing-cusn8": (b_bushing, ["Ø20×20", "Ø40×40", "Ø60×40", "Ø70×20"], "Ø40×40", "d×D×L theo DIN ISO 3547 / DIN 1494; túi mỡ hình kim cương minh hoạ"),
    "hiwin-mgn12-rail": (b_rail, ["MGN12C", "MGN12H"], "MGN12H", "kích thước theo catalog HIWIN MGN (W, H, H1, L, L1, B, C, lỗ ray d/D/h, P=25, E=10); đoạn ray 200 mm"),
    "hiwin-hgr20-rail": (b_rail, ["HGH20CA"], "HGH20CA", "kích thước theo catalog HIWIN HG (W, H, H1, L, L1, B, C, lỗ ray, P=60, E=20); đoạn ray 300 mm"),
    "lm8uu-linear-bearing": (b_lmuu, list(LMUU), "LM8UU", "d, D, L, rãnh phanh B/W/D1 theo catalog LM..UU"),
    "sfu1605-ballscrew": (b_sfu, list(SFU), "SFU1605", "đai ốc theo DIN 69051 / catalog TBI (D, A, B, L, W, X, H); trục 300 mm, đầu gia công BK/BF ước lượng; ren chỉ minh hoạ bằng rãnh vòng"),
    "tr8-leadscrew": (b_tr8, ["Tr8×2", "Tr8×4", "Tr8×8"], "Tr8×8", "đai ốc đồng theo key_dims (Ø22, PCD16, 4×M3); ren minh hoạ bằng rãnh vòng"),
    "nema17-stepper": (b_nema17, ["L=34mm", "L=40mm", "L=48mm", "L=60mm"], "L=40mm", "NEMA 17: 42.3 vuông, lỗ M3 31×31, gờ Ø22×2, trục Ø5×24 vát D"),
    "nema23-stepper": (b_nema23, ["L=56mm", "L=76mm", "L=100mm"], "L=76mm", "NEMA 23: 57.2 vuông, lỗ Ø5.2 trên 47.14, gờ Ø38.1×1.6, trục Ø8×21"),
    "ac-servo-400w": (b_servo, list(SERVO), "400W", "mặt bích, PCD, gờ, trục + then theo key_dims; thân/encoder " + _TYP),
    "gt2-pulley-20t": (b_gt2, list(GT2), "20T", "OD theo bảng GT2, răng bán kính 0.555 sâu 0.75; bản đai 6 mm"),
    "iso-spur-gear-m1-m2": (b_gear, ["m1 Z20", "m1 Z40", "m1.5 Z26", "m2 Z20"], "m1.5 Z26", "biên dạng thân khai thật α=20°, da=m(Z+2), df=m(Z−2.5); lỗ/moay-ơ ước lượng"),
    "jaw-coupling-plum": (b_jaw, list(JAW), "D25×L30", "D×L và lỗ trục theo sizes; " + _TYP),
    "compression-spring-iso": (b_spring, list(SPRING), "OD16×L50", "lò xo khuôn ISO 10243 tải nhẹ (xanh); tiết diện dây và số vòng ước lượng"),
    "en-10219-shs": (b_shs, ["100×100×5", "150×150×6", "200×200×8", "250×250×8"], "200×200×8", "EN 10219, bán kính góc ro=1.5t / ri=0.5t như cách tính diện tích của bảng; đoạn cắt ngắn"),
    "en-10219-rhs": (b_rhs, ["100×50×4", "120×60×5", "160×80×6"], "160×80×6", "EN 10219, bán kính góc ro=1.5t / ri=0.5t; đoạn cắt ngắn"),
    "en-10034-h-beam": (b_ibeam, list(IBEAM), "HEA 200", "h, b, tw, tf, r theo bảng EN 10365; đoạn cắt ngắn"),
    "en-10056-angle-l": (b_angle, list(ANGLE), "L50×50×5", "a, t, r1, r2 theo EN 10056-1; đoạn 300 mm"),
    "t-slot-alu-2020-4040": (b_tslot, ["2020", "3030", "4040"], "4040", "rãnh kiểu B; lỗ tâm theo key_dims; biên dạng trong " + _TYP + "; đoạn 200 mm"),
    "corner-bracket-tslot": (b_bracket, list(BRACKET), "4040", "kích thước theo sizes; " + _TYP),
    "iso-15552-pneumatic-cyl": (b_iso15552, list(ISO15552), "Ø32×50", "E, TG, cần, ren cần, WH theo ISO 15552; hành trình 50"),
    "sda-compact-cyl": (b_sda, list(SDA), "SDA32×30", "mặt vuông theo key_dims; " + _TYP),
    "pc-pneumatic-fitting": (b_pcfit, list(PC), "Ø8-1/4\"", "ren R côn, lục giác, vòng nhả " + _TYP),
    "iso-4414-esafe-air": (b_safety_coupling, ["Ø8 mm", "Ø10 mm", "Ø12 mm"], "Ø10 mm", _TYP),
    "dry-break-water-dn12": (b_dry_break, ["DN6", "DN9", "DN12"], "DN12", _TYP),
    "iso-3601-oring": (b_oring, ["ID 20 × CS 1.8", "ID 24.7 × CS 2.65", "ID 30 × CS 3.55"], "ID 24.7 × CS 2.65", "hình xuyến chính xác theo ID × CS"),
    "tc-oil-seal": (b_oilseal, ["20×35×7", "25×42×7", "30×47×7"], "25×42×7", "d×D×b theo DIN 3760; biên dạng môi kép + lò xo " + _TYP),
    "en-12385-wire-rope": (b_rope, ["Ø10 mm", "Ø12 mm", "Ø14 mm"], "Ø12 mm", "6 tao xoắn bước 6.5d quanh lõi IWRC; không vẽ từng sợi; đoạn 60 mm"),
    "din-rail-35mm": (b_dinrail, ["35×7.5×1.0 mm", "35×15×1.5 mm"], "35×7.5×1.0 mm", "EN 60715 TS35; lỗ 6.2×15 bước 25; đoạn 200 mm"),
    "inductive-sensor-m12": (b_sensor, ["M8 (Sn=2mm, L=45)", "M12 (Sn=4mm, L=52)", "M18 (Sn=8mm, L=62)"], "M12 (Sn=4mm, L=52)", "ren, chiều dài, 2 đai ốc khoá theo catalog; ren minh hoạ bằng rãnh vòng"),
    "limit-switch-v15": (b_limit, ["Microswitch V15", "Heavy ME-8108"], "Microswitch V15", "thân 27.8×15.9×10.3, lỗ Ø3.1 cách 22.2 (Omron V); cần con lăn " + _TYP),
    "cooling-fan-dc": (b_fan, list(FAN), "80×80×25", "khung, bước lỗ theo key_dims; cánh " + _TYP),
    "iec-61535-gst18": (b_gst18, ["3-pin 250V 20A", "5-pin 400V 25A"], "3-pin 250V 20A", _TYP + " (Wieland gesis GST18)"),
    "gx16-aviation-conn": (b_gx, ["GX12 (panel Ø12)", "GX16 (panel Ø16)", "GX20 (panel Ø20)"], "GX16 (panel Ø16)", "lỗ panel, chiều dài theo key_dims; " + _TYP),
    "psu-meanwell-lrs": (b_lrs, list(LRS), "LRS-350", "L×W×H theo datasheet MeanWell; lưới lỗ và cầu đấu minh hoạ"),
    "rpi-esp32-mount": (b_board, ["Raspberry Pi 4/5", "Arduino Uno"], "Raspberry Pi 4/5", "kích thước bo và lỗ bắt theo bản vẽ cơ khí RPi / Arduino; vị trí cổng gần đúng"),
    "industrial-hinge-40": (b_hinge, list(HINGE), "40×40 (4×M6)", "kích thước và bước lỗ theo sizes / key_dims; " + _TYP),
    "leveling-foot-m12": (b_foot, list(FOOT), "D60-M12×100", "đế, ren, chiều dài thanh theo sizes; " + _TYP),
    "industrial-caster": (b_caster, ["Ø75", "Ø100", "Ø125"], "Ø100", "Ø bánh, chiều cao, tấm đế, lỗ theo sizes / key_dims; càng " + _TYP),
    "u-pull-handle": (b_handle, list(HANDLE), "CC=160mm (M8, H=48)", "CC, H, Ø thanh theo sizes; bán kính uốn 1.5d"),
}


def variants(item_id):
    e = PARTS.get(item_id)
    return (list(e[1]), e[2], e[3]) if e else None


def build(item_id, variant, col):
    fn, vs, default, _note = PARTS[item_id]
    if variant not in vs:
        raise ValueError("unknown variant")
    return fn(variant, col)
