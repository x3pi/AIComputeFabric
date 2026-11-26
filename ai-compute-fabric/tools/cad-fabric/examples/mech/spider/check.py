"""Grader for the spider robot. Reads BREPs + meta.json, measures on the OpenCascade kernel. -> "GRADE {json}"."""
import glob, itertools, json, math, multiprocessing, os, sys
import build123d as bd
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

HERE = os.path.dirname(os.path.abspath(__file__))
exec(open(os.path.join(HERE, "hw.py"), encoding="utf-8").read())
LEGS = ["L1", "L2", "L3", "L4", "R1", "R2", "R3", "R4"]
JN = ["coxa", "femur", "tibia"]
JOINT_NAMES = ["%s.%s" % (x, j) for x in LEGS for j in JN]
BODY = ["body_bottom", "body_top", "shell_head", "shell_abdomen"]
ELEC = ["battery", "sensor_ultrasonic"] + list(BOARDS)
REQUIRED = BODY + ELEC + [t % x for x in LEGS for t in ("coxa_%s", "femur_%s", "tibia_%s", "foot_%s")] + ["%s_%s_%s" % (k, x, j) for x in LEGS for j in JN for k in ("servo", "horn", "bearing")]
d = sys.argv[1]
parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(d, "*.brep"))}
try:
    M = json.load(open(os.path.join(d, "meta.json"))) or {}
except Exception:                                                              # noqa: BLE001
    M = {}
LINKS, JOINTS, SERVOS, AT, SCREWS = (M.get(k) or {} for k in ("LINKS", "JOINTS", "SERVOS", "BOARDS_AT", "SCREWS"))
results = []


def check(name, fn):
    try:
        ok, detail = fn()
    except Exception as e:                                                    # noqa: BLE001
        ok, detail = False, "cannot judge: %s: %s" % (type(e).__name__, str(e)[:150])
    results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300]})


def vol(a, b):
    p = GProp_GProps(); BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(a.wrapped, b.wrapped).Shape(), p); return abs(p.Mass())


_bb = {}


def bb(n):
    if n not in _bb:
        b = parts[n].bounding_box(); _bb[n] = (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)
    return _bb[n]


def box_of(shape):
    b = shape.bounding_box(); return (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)


def apart(p, q, gap=0.0):
    return any(p[i] > q[i + 3] + gap or q[i] > p[i + 3] + gap for i in range(3))


def V(v):
    return bd.Vector(*[float(c) for c in v])


def purchased(n):
    return n in ELEC or n.startswith(("servo_", "horn_", "bearing_", "screw_"))


def printed():
    return [n for n in parts if not purchased(n)]


def same(part, canon):
    c = vol(part, canon); return abs(part.volume - c) + abs(canon.volume - c)


def frame(m):
    return {"origin": m["origin"], "z": m["z"], "x": m["x"]}


# ---------------- presence and metadata
def c_meta():
    miss = [n for n in parts if n not in LINKS]
    valid = {"body"} | set(JOINT_NAMES)
    bad = [n for n, l in LINKS.items() if l not in valid]
    return not miss and not bad and set(JOINTS) >= set(JOINT_NAMES) and set(SERVOS) >= set(JOINT_NAMES) and set(AT) >= set(ELEC), \
        "parts without link %s, bad links %s, joints %d, servos %d, boards_at %d" % (miss[:5], bad[:5], len(JOINTS), len(SERVOS), len(AT))


check("metadata_complete", c_meta)


def c_present(group):
    miss = [n for n in group if n not in parts]
    bad = [n for n in group if n in parts and (len(parts[n].solids()) != 1 or not parts[n].is_valid)]
    return not miss and not bad, "missing %s, not one valid solid %s" % (miss[:6], bad[:6])


check("body_and_electronics_present", lambda: c_present(BODY + ELEC))
for x in LEGS:
    check("leg_%s_parts_present" % x, lambda x=x: c_present([n for n in REQUIRED if n.endswith("_" + x) or ("_" + x + "_") in n]))
check("all_other_parts_valid", lambda: c_present([n for n in parts if n not in REQUIRED]))


def c_joint_decl():
    bad = []
    for x in LEGS:
        chain = ["body", x + ".coxa", x + ".femur", x + ".tibia"]
        for i, j in enumerate(JN):
            q = JOINTS[x + "." + j]; lo, hi = q["range"]; need = {"coxa": (-25, 25), "femur": (-30, 40), "tibia": (-35, 35)}[j]
            if q["parent"] != chain[i] or q["child"] != chain[i + 1] or lo > need[0] or hi < need[1] or V(q["axis"]).length < 1e-6:
                bad.append("%s.%s" % (x, j))
            if j == "coxa" and abs(abs(V(q["axis"]).normalized().Z) - 1) > 1e-3:
                bad.append("%s.coxa axis not vertical" % x)
    return not bad, "wrong chain/range/axis: %s" % bad[:6]


check("joints_declared", c_joint_decl)


# ---------------- purchased shapes
def c_bought(x, kind):
    bad = []
    for j in JN:
        name = "%s_%s_%s" % (kind, x, j); q = JOINTS[x + "." + j]; s = SERVOS[x + "." + j]
        if kind in ("servo", "horn"):
            err = same(parts[name], place(servo() if kind == "servo" else horn(), s["origin"], s["z"], s["x"]))
        else:
            ax = V(q["axis"]).normalized(); c = parts[name].center(); o = V(q["origin"]); on = o + ax * (c - o).dot(ax)
            perp = (c - on).length; zl = (c - V(s["origin"])).dot(V(s["z"]).normalized())
            err = same(parts[name], place(bearing(), (c.X, c.Y, c.Z), tuple(ax), tuple(V(s["x"]).normalized())))
            if perp > 0.05 or zl > -43.99:
                bad.append("%s off axis %.2f or local z %.1f (need <= -44)" % (name, perp, zl))
        if err > (2.0 if kind == "servo" else 0.8):
            bad.append("%s differs from the hw shape by %.1f mm3" % (name, err))
    return not bad, "; ".join(bad) or "ok"


for x in LEGS:
    for kind in ("servo", "horn", "bearing"):
        check("leg_%s_%ss_match_hardware" % (x, kind), lambda x=x, kind=kind: c_bought(x, kind))


def c_boards():
    bad = []
    for n in ELEC:
        m = AT[n]; canon = battery() if n == "battery" else ultrasonic() if n == "sensor_ultrasonic" else board(n)
        err = same(parts[n], place(canon, m["origin"], m["z"], m["x"]))
        if err > 2.0:
            bad.append("%s differs by %.1f" % (n, err))
    return not bad, "; ".join(bad) or "ok"


check("electronics_match_hardware", c_boards)


def c_screw_shapes():
    bad = []
    for n in parts:
        if n.startswith("screw_"):
            s = SCREWS.get(n)
            if not s or same(parts[n], place(screw(int(s["d"]), float(s["L"])), s["origin"], s["dir"], tuple(bd.Plane(origin=(0, 0, 0), z_dir=tuple(s["dir"])).x_dir))) > 0.5:
                bad.append(n)
    return bool(SCREWS) and not bad, "%d screws; not matching metadata: %s" % (len(SCREWS), bad[:8])


check("screws_match_metadata", c_screw_shapes)


# ---------------- screws
def ring(origin, direction, r0, r1, a, b):
    s = bd.Pos(0, 0, (a + b) / 2) * (bd.Cylinder(r1, b - a) - bd.Cylinder(r0, b - a))
    return place(s, origin, direction, tuple(bd.Plane(origin=(0, 0, 0), z_dir=tuple(direction)).x_dir))


def engaged_in(n):
    """printed part that holds the shank tip of screw n (or None)"""
    s = SCREWS[n]; dd, L = float(s["d"]), float(s["L"]); r = ring(s["origin"], s["dir"], dd / 2 + 0.05, dd / 2 + 0.8, max(L - 3.5, 0), L - 0.5); rb = box_of(r)
    best = (0.0, None)
    for p in printed():
        if not apart(rb, bb(p)):
            f = vol(parts[p], r) / r.volume
            best = max(best, (f, p), key=lambda t: t[0])
    return best[1] if best[0] >= 0.7 else None


ENG = {}
for n in SCREWS:
    if n in parts:
        try:
            ENG[n] = engaged_in(n)
        except Exception:                                                      # noqa: BLE001
            ENG[n] = None


def screws_through(point, axis, d=None, link=None):
    ax = V(axis).normalized(); found = []
    for n, s in SCREWS.items():
        if n not in parts or (d and int(s["d"]) != d):
            continue
        o, u = V(s["origin"]), V(s["dir"]).normalized()
        if abs(abs(u.dot(ax)) - 1) > 1e-3:
            continue
        rel = V(point) - o; along = rel.dot(u)
        if (rel - u * along).length <= 0.2 and -0.5 <= along <= float(s["L"]) and (link is None or (ENG.get(n) and LINKS.get(ENG[n]) == link)):
            found.append(n)
    return found


def to_world(s, p):
    pl = bd.Plane(origin=tuple(s["origin"]), x_dir=tuple(s["x"]), z_dir=tuple(s["z"])); w = pl.from_local_coords(V(p)); return (w.X, w.Y, w.Z)


for x in LEGS:
    for j in JN:
        J = x + "." + j

        def c_servo_screws(J=J):
            s = SERVOS[J]; link = LINKS["servo_%s_%s" % tuple(J.split("."))]
            miss = [(hx, hy) for hx, hy in SERVO_HOLES if not screws_through(to_world(s, (hx, hy, -13.75)), s["z"], link=link)]
            return not miss, "ear holes (servo frame) without a screw engaged in link %s: %s" % (link, miss)

        def c_horn_screws(J=J):
            s = SERVOS[J]; link = LINKS["horn_%s_%s" % tuple(J.split("."))]
            got = sum(bool(screws_through(to_world(s, (hx, hy, 1.0)), s["z"], d=2, link=link)) for hx, hy in HORN_HOLES)
            return got >= 2, "%d horn holes with an M2 screw engaged in link %s (need 2)" % (got, link)

        def c_joint(J=J):
            x_, j_ = J.split("."); q, s = JOINTS[J], SERVOS[J]; ax = V(q["axis"]).normalized(); o = V(q["origin"]); so = V(s["origin"])
            if abs(abs(V(s["z"]).normalized().dot(ax)) - 1) > 1e-4 or ((so - o) - ax * (so - o).dot(ax)).length > 0.05:
                return False, "servo frame not on the joint axis"
            two = {q["parent"], q["child"]}; sl, hl, bl = (LINKS["%s_%s_%s" % (k, x_, j_)] for k in ("servo", "horn", "bearing"))
            if {sl, hl} != two or bl not in two:
                return False, "links: servo %s horn %s bearing %s, joint connects %s" % (sl, hl, bl, sorted(two))
            c = parts["bearing_%s_%s" % (x_, j_)].center(); other = (two - {bl}).pop()
            pins = screws_through((c.X, c.Y, c.Z), tuple(ax), d=3, link=other)
            r = ring((c.X, c.Y, c.Z), tuple(ax), 4.02, 4.8, -1.95, 1.95); fill = sum(vol(parts[p], r) for p in printed() if LINKS.get(p) == bl and not apart(box_of(r), bb(p))) / r.volume
            return bool(pins) and fill >= 0.5, "pivot screw engaged in %s: %s; bearing seat filled %.2f by link %s (need 0.5)" % (other, pins[:2] or "none", fill, bl)

        check("joint_%s_%s_geometry_and_pivot" % (x, j), c_joint)
        check("joint_%s_%s_servo_screwed" % (x, j), c_servo_screws)
        check("joint_%s_%s_horn_screwed" % (x, j), c_horn_screws)


def c_board_screws():
    bad = []
    for n, (L, W, inset) in BOARDS.items():
        m = AT[n]
        for sx in (-1, 1):
            for sy in (-1, 1):
                if not screws_through(to_world(m, (sx * (L / 2 - inset), sy * (W / 2 - inset), 0.8)), m["z"], d=2, link="body"):
                    bad.append("%s(%d,%d)" % (n, sx, sy))
    return not bad, "board holes without an engaged M2 screw: %s" % bad[:10]


check("boards_screwed", c_board_screws)


def c_screw_seat():
    loose, heads = [], []
    for n in SCREWS:
        if n not in parts:
            continue
        if not ENG.get(n):
            loose.append(n)
        s = SCREWS[n]; dd = int(s["d"]); head = {2: 1.9, 3: 2.75}[dd]; ok = False
        for inner in (dd / 2 + 0.1, 1.3 if dd == 2 else 1.75, 2.3 if dd == 3 else 1.3):
            if inner >= head - 0.1:
                continue
            r = ring(s["origin"], s["dir"], inner, head - 0.05, 0.02, 0.3); rb = box_of(r)
            f = sum(vol(parts[p], r) for p in parts if not p.startswith("screw_") and not apart(rb, bb(p))) / r.volume
            ok = ok or f >= 0.4
        if not ok:
            heads.append(n)
    return not loose and not heads, "not engaged: %s; head unsupported: %s" % (loose[:8], heads[:8])


check("all_screws_engaged_and_seated", c_screw_seat)

# ---------------- poses
NAMES = sorted(parts)


def rot(shape, q, deg):
    return shape.rotate(bd.Axis(tuple(q["origin"]), tuple(q["axis"])), deg)


def posed(name, pose):
    """neutral geometry -> pose {joint: deg}; applies tibia first, then femur, then coxa (all about neutral axes)."""
    link = LINKS.get(name, "body"); s = parts[name]
    if link == "body":
        return s, ()
    x, j = link.split("."); key = []
    for jj in reversed(JN[: JN.index(j) + 1]):
        deg = pose.get(x + "." + jj, 0.0)
        if deg:
            s = rot(s, JOINTS[x + "." + jj], deg); key.append((x + "." + jj, deg))
    return s, tuple(key)


def interferences(pose, limit=1.0, only_moved=True):
    got = {n: posed(n, pose) for n in NAMES}; boxes = {n: (box_of(got[n][0]) if got[n][1] else bb(n)) for n in NAMES}
    moved = [n for n in NAMES if got[n][1]] if only_moved else NAMES
    bad, done = [], set()
    for a in moved:
        for b in NAMES:
            if a == b or (b, a) in done or (only_moved and got[a][1] == got[b][1]) or apart(boxes[a], boxes[b]):
                continue
            done.add((a, b))
            v = vol(got[a][0], got[b][0])
            if v > limit:
                bad.append("%s/%s %.1f" % (a, b, v))
                if len(bad) >= 6:
                    return bad
    return bad


A = ["L1", "R2", "L3", "R4"]


def walk(group):
    other = [x for x in LEGS if x not in group]; p = {}
    for x in group:
        p[x + ".coxa"] = 20.0; p[x + ".femur"] = 25.0
    for x in other:
        p[x + ".coxa"] = -20.0
    return p


def job(item):
    name, poses, limit, only = item
    try:
        bad = []
        for label, pose in poses:
            got = interferences(pose, limit, only)
            if got:
                bad.append("%s: %s" % (label, ", ".join(got[:3])))
        return name, not bad, "; ".join(bad) or "ok"
    except Exception as e:                                                     # noqa: BLE001
        return name, False, "cannot judge: %s: %s" % (type(e).__name__, str(e)[:150])


jobs = [("neutral_pose_no_shared_volume", [("neutral", {})], 0.5, False)]
for J in JOINT_NAMES:
    if J in JOINTS:
        lo, hi = JOINTS[J]["range"]
        jobs.append(("motion_%s" % J.replace(".", "_"), [("%g deg" % a, {J: a}) for a in (lo, lo / 2, hi / 2, hi)], 1.0, True))
    else:
        results.append({"check": "motion_%s" % J.replace(".", "_"), "ok": False, "detail": "joint not declared"})
jobs += [("walking_pose_A", [("A up", walk(A))], 1.0, True), ("walking_pose_B", [("B up", walk([x for x in LEGS if x not in A]))], 1.0, True)]
with multiprocessing.get_context("fork").Pool(min(4, os.cpu_count() or 4)) as pool:
    for name, ok, detail in pool.map(job, jobs, chunksize=1):
        results.append({"check": name, "ok": ok, "detail": detail[:300]})


# ---------------- connectivity
def c_connected(link):
    ns = [n for n in NAMES if LINKS.get(n) == link]
    if not ns:
        return False, "no parts on this link"
    parent = {n: n for n in ns}

    def find(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]; n = parent[n]
        return n

    for a, b in itertools.combinations(ns, 2):
        if find(a) != find(b) and not apart(bb(a), bb(b), 0.3) and parts[a].distance_to(parts[b]) <= 0.3:
            parent[find(a)] = find(b)
    groups = {}
    for n in ns:
        groups.setdefault(find(n), []).append(n)
    g = sorted(groups.values(), key=len, reverse=True)
    return len(g) == 1, "%d separate groups; loose: %s" % (len(g), [x[:3] for x in g[1:4]])


for link in ["body"] + JOINT_NAMES:
    check("connected_%s" % link.replace(".", "_"), lambda link=link: c_connected(link))


# ---------------- standing, motion direction, statics
def foot_contact(x, pose=None):
    s = posed("foot_" + x, pose or {})[0]; b = box_of(s); low = s & bd.Pos((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, b[2] + 0.25) * bd.Box(b[3] - b[0] + 1, b[4] - b[1] + 1, 0.5)
    c = bd.Compound([q for y in (low if isinstance(low, (list, tuple)) else [low]) for q in y.solids()]).bounding_box()
    return ((c.min.X + c.max.X) / 2, (c.min.Y + c.max.Y) / 2, b[2])


for x in LEGS:
    check("foot_%s_on_ground" % x, lambda x=x: (abs(bb("foot_" + x)[2]) <= 0.5, "lowest z %.2f" % bb("foot_" + x)[2]))
    check("femur_%s_positive_lifts" % x, lambda x=x: (foot_contact(x, {x + ".femur": 25.0})[2] - bb("foot_" + x)[2] >= 15, "foot rises %.1f" % (foot_contact(x, {x + ".femur": 25.0})[2] - bb("foot_" + x)[2])))


def c_clear():
    low = [(n, round(bb(n)[2], 1)) for n in NAMES if not n.startswith("foot_") and bb(n)[2] < 9.99]
    body = [(n, round(bb(n)[2], 1)) for n in NAMES if LINKS.get(n) == "body" and bb(n)[2] < 39.99]
    return not low and not body, "non-foot parts below z=10: %s; body parts below z=40: %s" % (low[:6], body[:6])


check("ground_clearance", c_clear)


def c_mirror():
    bad = []
    for k in "1234":
        a, b = foot_contact("L" + k), foot_contact("R" + k)
        if abs(a[0] - b[0]) > 1 or abs(a[1] + b[1]) > 1:
            bad.append("L%s %s vs R%s %s" % (k, [round(v, 1) for v in a[:2]], k, [round(v, 1) for v in b[:2]]))
    return not bad, "; ".join(bad) or "ok"


check("feet_mirrored", c_mirror)


def mass_of(n):
    if n.startswith("servo_"):
        return 55.0
    if n == "battery":
        return 180.0
    if n in BOARDS:
        return 20.0
    if n == "sensor_ultrasonic":
        return 10.0
    if n.startswith("bearing_"):
        return 1.0
    v = parts[n].volume / 1000.0
    if n.startswith("screw_"):
        return v * 7.8
    return v * 1.24 * (1.0 if n.startswith("horn_") else 0.6)


TOTAL = sum(mass_of(n) for n in NAMES)
for group, label in ((A, "A"), ([x for x in LEGS if x not in A], "B")):
    def c_stable(group=group):
        pose = {x + ".femur": 25.0 for x in group}; cx = cy = 0.0
        for n in NAMES:
            c = posed(n, pose)[0].center(); cx += mass_of(n) * c.X; cy += mass_of(n) * c.Y
        cx, cy = cx / TOTAL, cy / TOTAL
        pts = [foot_contact(x)[:2] for x in LEGS if x not in group]
        mx, my = sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4
        pts.sort(key=lambda p: math.atan2(p[1] - my, p[0] - mx)); margin = 1e9
        for i in range(len(pts)):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % len(pts)]; L = math.hypot(x1 - x0, y1 - y0)
            margin = min(margin, ((x1 - x0) * (cy - y0) - (y1 - y0) * (cx - x0)) / L)
        return margin >= 15, "centre of mass (%.1f, %.1f), margin %.1f (need 15)" % (cx, cy, margin)

    check("stable_with_group_%s_lifted" % label, c_stable)
for x in LEGS:
    def c_torque(x=x):
        foot = foot_contact(x); out = {}
        for j in ("femur", "tibia"):
            q = JOINTS[x + "." + j]; a = V(q["axis"]); n = math.hypot(a.X, a.Y); assert n > 0.5, "pitch axis must be roughly horizontal"
            ux, uy = a.X / n, a.Y / n; dx, dy = foot[0] - q["origin"][0], foot[1] - q["origin"][1]
            arm = abs(dx * uy - dy * ux); out[j] = TOTAL / 4 / 1000 * arm / 10
        return max(out.values()) <= 4.7, "robot %.0f g; torque kgf*cm %s (limit 4.7)" % (TOTAL, {k: round(v, 2) for k, v in out.items()})

    check("leg_%s_static_torque" % x, c_torque)


def c_print():
    big = [n for n in printed() if max(bb(n)[i + 3] - bb(n)[i] for i in range(3)) > 250 or min(bb(n)[i + 3] - bb(n)[i] for i in range(3)) < 1.2]
    xs = [bb(n) for n in NAMES]; fx = max(b[3] for b in xs) - min(b[0] for b in xs); fy = max(b[4] for b in xs) - min(b[1] for b in xs)
    return not big and fx <= 600 and fy <= 600, "unprintable %s; footprint %.0f x %.0f" % (big[:6], fx, fy)


check("printable_and_footprint", c_print)


def c_inside():
    bs = [bb(n) for n in BODY]; ext = [min(b[i] for b in bs) for i in range(3)] + [max(b[i + 3] for b in bs) for i in range(3)]
    out = [n for n in ELEC if any(bb(n)[i] < ext[i] - 0.5 or bb(n)[i + 3] > ext[i + 3] + 0.5 for i in range(3))]
    touch = min(parts["battery"].distance_to(parts[p]) for p in printed() if LINKS.get(p) == "body")
    return not out and touch <= 0.5, "outside the body extent %s; battery gap to a body part %.2f" % (out, touch)


check("electronics_inside_body", c_inside)
print("GRADE " + json.dumps({"passed": sum(r["ok"] for r in results), "total": len(results), "mass_g": round(TOTAL), "parts": len(parts), "results": results}))
