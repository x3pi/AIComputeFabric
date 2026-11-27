import math
import build123d as bd

# =============================================================================
# GLOBAL KINEMATICS, FRAMES & METADATA TABLES (units: mm, degrees)
# =============================================================================

BODY_Z0 = 55.0          # World Z of body_bottom underside (>= 40 rule)
Z_COXA_TOP = 104.0      # World Z of coxa servo output face (z_b = 49.0)
H_FEMUR = 88.0          # World Z of femur pitch axis
L_COXA = 35.0           # Radial coxa yaw-to-femur pitch distance
DX_FEMUR = 55.0         # Femur axis to knee horizontal distance
DZ_FEMUR = 6.0          # Femur axis to knee vertical rise (z_knee = 94.0)
DX_TIBIA = 8.0          # Knee to foot contact horizontal distance (r_foot = 98.0)
DZ_TIBIA = -94.0        # Knee to ground z = 0
FOOT_SPLIT_Z = 20.0     # World Z of tibia/foot shoulder (>= 10 rule)
FOOT_TIP_R = 6.0        # Rounded foot contact hemisphere radius

CLEVIS_MID_ZS = -23.5   # Midpoint of clevis [-53.5, +6.5] & case [-42, -5]
BEARING_ZS = -51.5      # Passive 693ZZ center in servo frame (<= -44 rule)
PIVOT_SCREW_ZS = -53.5  # Passive M3x10 head underside in servo frame
HORN_BOLT_XY = [(7.0, 0.0), (-7.0, 0.0)]

# Left legs (name, x_coxa, y_coxa, azimuth_deg_from_+X); Right legs mirror Y
_LEFT_LEGS = [
    ("L1",  100.0,  42.0,  28.0),
    ("L2",   37.0,  76.0,  70.0),
    ("L3",  -37.0,  76.0, 110.0),
    ("L4", -100.0,  42.0, 152.0),
]
LEG_DEFS = _LEFT_LEGS + [(f"R{n[1]}", x, -y, -a) for n, x, y, a in _LEFT_LEGS]
LEG_NAMES = [d[0] for d in LEG_DEFS]
LEG_MAP = {n: (x, y, a) for n, x, y, a in LEG_DEFS}

CHASSIS_COLS = [
    (0.0, 33.5), (0.0, -33.5),
    (78.0, 0.0), (-78.0, 0.0),
    (102.0, 0.0), (-102.0, 0.0),
]
HEAD_BOLT_XY = [(67.5, 0.0), (87.5, 0.0)]
ABD_BOLT_XY = [(-67.5, 0.0), (-87.5, 0.0)]

BODY_CORE_PTS = [
    (110.0, 12.0), (105.0, 18.0), (66.0, 48.0), (20.0, 56.0),
    (-20.0, 56.0), (-66.0, 48.0), (-105.0, 18.0), (-110.0, 12.0),
    (-110.0, -12.0), (-105.0, -18.0), (-66.0, -48.0), (-20.0, -56.0),
    (20.0, -56.0), (66.0, -48.0), (105.0, -18.0), (110.0, -12.0),
]

BODY_FRAME = {"origin": [0.0, 0.0, BODY_Z0], "x": [1.0, 0.0, 0.0], "z": [0.0, 0.0, 1.0]}

# Local joint frames inside printed part local coordinates
COXA_JOINT_LOCAL = {"origin": [0.0, 0.0, Z_COXA_TOP - H_FEMUR], "x": [-1.0, 0.0, 0.0], "z": [0.0, 0.0, 1.0]}
FEMUR_IN_COXA = {"origin": [L_COXA, CLEVIS_MID_ZS, 0.0], "x": [0.0, 0.0, -1.0], "z": [0.0, -1.0, 0.0]}
FEMUR_PROX_LOCAL = {"origin": [0.0, CLEVIS_MID_ZS, 0.0], "x": [0.0, 0.0, -1.0], "z": [0.0, -1.0, 0.0]}
FEMUR_DIST_LOCAL = {"origin": [DX_FEMUR, CLEVIS_MID_ZS, DZ_FEMUR], "x": [0.0, 0.0, -1.0], "z": [0.0, -1.0, 0.0]}
TIBIA_PROX_LOCAL = {"origin": [0.0, CLEVIS_MID_ZS, 0.0], "x": [0.0, 0.0, -1.0], "z": [0.0, -1.0, 0.0]}
TIBIA_FOOT_Z = FOOT_SPLIT_Z - (H_FEMUR + DZ_FEMUR)  # -74.0 in tibia local Z


# =============================================================================
# VECTOR & FRAME HELPERS
# =============================================================================

def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(v):
    m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / m, v[1] / m, v[2] / m)


def ortho_x_for_z(z_dir):
    z = _norm(z_dir)
    ref = (1.0, 0.0, 0.0) if abs(z[0]) < 0.8 else (0.0, 1.0, 0.0)
    y = _norm(_cross(z, ref))
    return list(_norm(_cross(y, z)))


def frame_vec(fr, vx, vy, vz):
    x = _norm(fr["x"])
    z = _norm(fr["z"])
    y = _cross(z, x)
    return [vx * x[i] + vy * y[i] + vz * z[i] for i in range(3)]


def frame_pt(fr, lx, ly, lz):
    o = fr["origin"]
    d = frame_vec(fr, lx, ly, lz)
    return [o[0] + d[0], o[1] + d[1], o[2] + d[2]]


def place_fr(shape, fr):
    return place(shape, fr["origin"], fr["z"], fr["x"])


def leg_vectors(leg):
    x0, y0, deg = LEG_MAP[leg]
    rad = math.radians(deg)
    ux, uy = math.cos(rad), math.sin(rad)
    u_out = [ux, uy, 0.0]
    p_lift = [uy, -ux, 0.0]  # Positive RH rotation lifts +u_out towards +Z
    return [x0, y0], u_out, p_lift


def coxa_part_frame(leg):
    (x0, y0), u_out, _ = leg_vectors(leg)
    return {"origin": [x0, y0, H_FEMUR], "x": u_out, "z": [0.0, 0.0, 1.0]}


def femur_part_frame(leg):
    (x0, y0), u_out, _ = leg_vectors(leg)
    return {"origin": [x0 + L_COXA * u_out[0], y0 + L_COXA * u_out[1], H_FEMUR], "x": u_out, "z": [0.0, 0.0, 1.0]}


def tibia_part_frame(leg):
    (x0, y0), u_out, _ = leg_vectors(leg)
    r = L_COXA + DX_FEMUR
    return {"origin": [x0 + r * u_out[0], y0 + r * u_out[1], H_FEMUR + DZ_FEMUR], "x": u_out, "z": [0.0, 0.0, 1.0]}


def foot_part_frame(leg):
    (x0, y0), u_out, _ = leg_vectors(leg)
    r = L_COXA + DX_FEMUR + DX_TIBIA
    return {"origin": [x0 + r * u_out[0], y0 + r * u_out[1], 0.0], "x": u_out, "z": [0.0, 0.0, 1.0]}


def coxa_servo_body_frame(leg):
    (x0, y0), u_out, _ = leg_vectors(leg)
    return {"origin": [x0, y0, Z_COXA_TOP - BODY_Z0], "x": [-u_out[0], -u_out[1], 0.0], "z": [0.0, 0.0, 1.0]}


def bearing_world_frame(joint_name):
    sf = SERVOS[joint_name]
    return {"origin": frame_pt(sf, 0.0, 0.0, BEARING_ZS), "x": sf["x"], "z": sf["z"]}


# =============================================================================
# PRECOMPUTED WORLD METADATA FOR STEP 2 ASSEMBLY
# =============================================================================

def _build_metadata():
    joints, servos, screws, links = {}, {}, {}, {}
    for bpart in ("body_bottom", "body_top", "shell_head", "shell_abdomen",
                  "battery", "sensor_ultrasonic", "pcb_ctrl", "pcb_servo_1", "pcb_servo_2", "regulator"):
        links[bpart] = "body"

    boards_at = {
        "battery":           {"origin": [0.0, 0.0, BODY_Z0 + 4.0],    "x": [1.0, 0.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "pcb_servo_1":       {"origin": [-29.0, 16.0, BODY_Z0 + 40.0], "x": [1.0, 0.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "pcb_servo_2":       {"origin": [-29.0, -16.0, BODY_Z0 + 40.0], "x": [1.0, 0.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "pcb_ctrl":          {"origin": [23.0, 0.0, BODY_Z0 + 40.0],  "x": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "regulator":         {"origin": [51.5, 0.0, BODY_Z0 + 40.0],  "x": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "sensor_ultrasonic": {"origin": [92.0, 0.0, BODY_Z0 + 48.0],  "x": [0.0, 1.0, 0.0], "z": [1.0, 0.0, 0.0]},
    }

    for bname, (bl, bw, ins) in BOARDS.items():
        bf = boards_at[bname]
        idx = 0
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                sname = f"screw_{bname}_{idx}"
                screws[sname] = {
                    "d": 2, "L": 6,
                    "origin": frame_pt(bf, sx * (bl / 2.0 - ins), sy * (bw / 2.0 - ins), 1.6),
                    "dir": [0.0, 0.0, -1.0],
                }
                links[sname] = "body"
                idx += 1

    for idx, (cx, cy) in enumerate(CHASSIS_COLS):
        sname = f"screw_body_col_{idx}"
        screws[sname] = {"d": 3, "L": 12, "origin": [cx, cy, BODY_Z0 + 34.0], "dir": [0.0, 0.0, -1.0]}
        links[sname] = "body"

    for tag, pts in (("head", HEAD_BOLT_XY), ("abd", ABD_BOLT_XY)):
        for idx, (bx, by) in enumerate(pts):
            sname = f"screw_shell_{tag}_{idx}"
            screws[sname] = {"d": 3, "L": 10, "origin": [bx, by, BODY_Z0 + 30.0], "dir": [0.0, 0.0, 1.0]}
            links[sname] = "body"

    for leg in LEG_NAMES:
        (x0, y0), u_out, p_lift = leg_vectors(leg)
        ux, uy = u_out[0], u_out[1]
        px, py = p_lift[0], p_lift[1]

        links[f"coxa_{leg}"] = f"{leg}.coxa"
        links[f"femur_{leg}"] = f"{leg}.femur"
        links[f"tibia_{leg}"] = f"{leg}.tibia"
        links[f"foot_{leg}"] = f"{leg}.tibia"

        oc = [x0, y0, Z_COXA_TOP]
        of = [x0 + L_COXA * ux - CLEVIS_MID_ZS * px, y0 + L_COXA * uy - CLEVIS_MID_ZS * py, H_FEMUR]
        rk = L_COXA + DX_FEMUR
        ot = [x0 + rk * ux - CLEVIS_MID_ZS * px, y0 + rk * uy - CLEVIS_MID_ZS * py, H_FEMUR + DZ_FEMUR]

        j_specs = [
            ("coxa",  oc, [0.0, 0.0, 1.0], [-ux, -uy, 0.0], [-25.0, 25.0], "body",        f"{leg}.coxa",  "body",        f"{leg}.coxa"),
            ("femur", of, [px, py, 0.0],   [0.0, 0.0, -1.0], [-30.0, 40.0], f"{leg}.coxa",  f"{leg}.femur", f"{leg}.coxa",  f"{leg}.femur"),
            ("tibia", ot, [px, py, 0.0],   [0.0, 0.0, -1.0], [-35.0, 35.0], f"{leg}.femur", f"{leg}.tibia", f"{leg}.tibia", f"{leg}.femur"),
        ]
        for jtype, orig, jaxis, sx_dir, jrng, parent, child, s_link, h_link in j_specs:
            jkey = f"{leg}.{jtype}"
            joints[jkey] = {"origin": orig, "axis": jaxis, "range": jrng, "parent": parent, "child": child}
            sf = {"origin": orig, "x": sx_dir, "z": jaxis}
            servos[jkey] = sf
            links[f"servo_{leg}_{jtype}"] = s_link
            links[f"horn_{leg}_{jtype}"] = h_link
            links[f"bearing_{leg}_{jtype}"] = h_link

            for k, (hx, hy) in enumerate(SERVO_HOLES):
                sn = f"screw_{leg}_{jtype}_ear_{k}"
                screws[sn] = {"d": 3, "L": 8, "origin": frame_pt(sf, hx, hy, -12.5), "dir": frame_vec(sf, 0.0, 0.0, -1.0)}
                links[sn] = s_link
            for k, (hx, hy) in enumerate(HORN_BOLT_XY):
                sn = f"screw_{leg}_{jtype}_horn_{k}"
                screws[sn] = {"d": 2, "L": 8, "origin": frame_pt(sf, hx, hy, -2.0), "dir": frame_vec(sf, 0.0, 0.0, 1.0)}
                links[sn] = h_link
            spiv = f"screw_{leg}_{jtype}_piv"
            screws[spiv] = {"d": 3, "L": 10, "origin": frame_pt(sf, 0.0, 0.0, PIVOT_SCREW_ZS), "dir": frame_vec(sf, 0.0, 0.0, 1.0)}
            links[spiv] = s_link

    return links, joints, servos, boards_at, screws


LINKS, JOINTS, SERVOS, BOARDS_AT, SCREWS = _build_metadata()


# =============================================================================
# SOLID & CSG PRIMITIVE HELPERS (safe wrappers hiding raw build123d quirks)
# =============================================================================

def as_solid(shape):
    sols = shape.solids()
    assert len(sols) == 1, f"Part must be exactly 1 solid, got {len(sols)}"
    return sols[0]


def cyl_x(r, x0, x1, y=0.0, z=0.0):
    return place(bd.Cylinder(float(r), float(x1 - x0)), (0.5 * (x0 + x1), float(y), float(z)), z=(1, 0, 0), x=(0, 1, 0))


def cyl_y(r, y0, y1, x=0.0, z=0.0):
    return place(bd.Cylinder(float(r), float(y1 - y0)), (float(x), 0.5 * (y0 + y1), float(z)), z=(0, 1, 0), x=(1, 0, 0))


def sphere_at(r, x=0.0, y=0.0, z=0.0):
    return bd.Pos(float(x), float(y), float(z)) * bd.Sphere(float(r))


def cone_z(r0, r1, z0, z1, x=0.0, y=0.0):
    c = bd.Cone(float(r0), float(r1), float(z1 - z0), align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    return bd.Pos(float(x), float(y), float(z0)) * c


def poly_face(pts):
    closed = [(float(p[0]), float(p[1])) for p in pts]
    if closed[0] != closed[-1]:
        closed.append(closed[0])
    return bd.make_face(bd.Polyline(*closed))


def prism_xy(pts, z0, z1):
    return bd.Pos(0.0, 0.0, float(z0)) * bd.extrude(poly_face(pts), amount=float(z1 - z0))


def prism_xz(pts, y0, y1):
    pts2 = [(float(p[0]), -float(p[1])) for p in pts]
    s = bd.extrude(poly_face(pts2), amount=float(y1 - y0))
    return place(s, (0.0, float(y0), 0.0), z=(0.0, 1.0, 0.0), x=(1.0, 0.0, 0.0))


def prism_yz(pts, x0, x1):
    pts2 = [(float(p[0]), float(p[1])) for p in pts]
    s = bd.extrude(poly_face(pts2), amount=float(x1 - x0))
    return place(s, (float(x0), 0.0, 0.0), z=(1.0, 0.0, 0.0), x=(0.0, 1.0, 0.0))


def _capsule_quad(x1, y1, r1, x2, y2, r2):
    dx, dy = float(x2 - x1), float(y2 - y1)
    d = math.hypot(dx, dy)
    ux, uy = dx / d, dy / d
    ca = (r1 - r2) / d
    sa = math.sqrt(max(0.0, 1.0 - ca * ca))
    n1 = (ux * ca - uy * sa, uy * ca + ux * sa)
    n2 = (ux * ca + uy * sa, uy * ca - ux * sa)
    k = 0.995
    return [
        (x1 + k * r1 * n1[0], y1 + k * r1 * n1[1]),
        (x2 + k * r2 * n1[0], y2 + k * r2 * n1[1]),
        (x2 + k * r2 * n2[0], y2 + k * r2 * n2[1]),
        (x1 + k * r1 * n2[0], y1 + k * r1 * n2[1]),
    ]


def capsule_xy(x1, y1, r1, x2, y2, r2, z0, z1):
    s = hw_cyl(r1, z0, z1, x1, y1) + hw_cyl(r2, z0, z1, x2, y2)
    if math.hypot(x2 - x1, y2 - y1) > abs(r1 - r2) + 1e-3:
        s = s + prism_xy(_capsule_quad(x1, y1, r1, x2, y2, r2), z0, z1)
    return s


def capsule_xz(x1, z1_c, r1, x2, z2_c, r2, y0, y1):
    s = cyl_y(r1, y0, y1, x1, z1_c) + cyl_y(r2, y0, y1, x2, z2_c)
    if math.hypot(x2 - x1, z2_c - z1_c) > abs(r1 - r2) + 1e-3:
        s = s + prism_xz(_capsule_quad(x1, z1_c, r1, x2, z2_c, r2), y0, y1)
    return s


def dome_3view(xy_pts, z_min, z_max, xz_pts, y_min, y_max, yz_pts, x_min, x_max):
    return prism_xy(xy_pts, z_min, z_max) & prism_xz(xz_pts, y_min, y_max) & prism_yz(yz_pts, x_min, x_max)


# =============================================================================
# UNIVERSAL JOINT & CHASSIS INTERFACE HELPERS
# =============================================================================

def servo_cradle_add(fr, rail_side="neg_y"):
    """Ear pads (z=-21.5..-15), passive pivot boss (z=-49..-43), and connecting side rail."""
    s = (
        hw_box(-17.8, -10.4, -10.5, 10.5, -21.5, -15.0)
        + hw_box(30.7, 38.1, -10.5, 10.5, -21.5, -15.0)
        + hw_cyl(7.0, -49.0, -43.0, 0.0, 0.0)
    )
    if rail_side == "neg_y":
        s = (
            s
            + hw_box(-17.8, 38.1, -13.2, -10.3, -24.0, -15.0)
            + hw_box(-10.0, 22.0, -13.2, -10.3, -49.0, -23.0)
            + hw_box(-8.0, 8.0, -13.2, 0.0, -49.0, -43.0)
        )
    else:
        s = (
            s
            + hw_box(-17.8, 38.1, 10.3, 13.8, -24.0, -15.0)
            + hw_box(-10.0, 38.1, 10.3, 13.8, -49.0, -23.0)
            + hw_box(-8.0, 12.0, 0.0, 13.8, -49.0, -43.0)
        )
    return place_fr(s, fr)


def servo_cradle_cut(fr):
    """Exact servo pocket, ear/head clearance, 4x M3 ear pilots, and M3 passive pivot pilot."""
    c = (
        hw_box(-10.6, 30.9, -10.3, 10.3, -42.5, 0.5)
        + hw_box(-17.8, 38.1, -10.3, 10.3, -15.0, -8.5)
        + hw_cyl(10.8, -5.5, 3.0, 0.0, 0.0)
        + hw_cyl(11.0, -58.0, -49.5, 0.0, 0.0)
        + hw_cyl(1.5, -49.5, -42.5, 0.0, 0.0)
    )
    for hx, hy in SERVO_HOLES:
        c = c + hw_cyl(1.5, -22.5, -14.5, hx, hy) + hw_cyl(3.1, -15.0, -8.5, hx, hy)
    return place_fr(c, fr)


def clevis_arms_add(fr, r_outer=11.5):
    """Horn clevis lug (z=2.5..6.5) and passive bearing clevis lug (z=-53.5..-49.5)."""
    s = hw_cyl(r_outer, 2.5, 6.5, 0.0, 0.0) + hw_cyl(r_outer, -53.5, -49.5, 0.0, 0.0)
    return place_fr(s, fr)


def clevis_arms_cut(fr):
    """Interior clevis sweep gap, 2x M2 horn pilots, center access hole, and 693ZZ bearing bore."""
    c = (
        hw_cyl(11.0, -49.5, 2.5, 0.0, 0.0)
        + hw_cyl(2.0, 2.0, 7.0, 0.0, 0.0)
        + hw_cyl(4.0, -54.0, -49.0, 0.0, 0.0)
    )
    for hx, hy in HORN_BOLT_XY:
        c = c + hw_cyl(1.0, 2.0, 7.0, hx, hy)
    return place_fr(c, fr)


def body_bottom_iface_add():
    """8 coxa radial lobes + passive pivot bosses (z=0..6) and 6 chassis columns (z=0..30) in BODY_FRAME."""
    s = None
    for leg in LEG_NAMES:
        (x0, y0), u_out, _ = leg_vectors(leg)
        arm = capsule_xy(x0 - 34.0 * u_out[0], y0 - 34.0 * u_out[1], 13.0, x0, y0, 9.5, 0.0, 4.0)
        boss = hw_cyl(7.5, 0.0, 6.0, x0, y0)
        s = (arm + boss) if s is None else (s + arm + boss)
    for cx, cy in CHASSIS_COLS:
        s = s + hw_cyl(5.5, 0.0, 30.0, cx, cy)
    return s


def body_bottom_iface_cut():
    """8 coxa M3 pivot pilots (d=3.0) and 6 chassis column M3 pilots (d=3.0) in BODY_FRAME."""
    c = None
    for leg in LEG_NAMES:
        (x0, y0), _, _ = leg_vectors(leg)
        h = hw_cyl(1.5, -0.5, 6.5, x0, y0)
        c = h if c is None else (c + h)
    for cx, cy in CHASSIS_COLS:
        c = c + hw_cyl(1.5, 19.0, 30.5, cx, cy)
    return c


def body_top_iface_add():
    """8 coxa servo cradles/lobes (z=27.5..34) and 16 PCB standoffs (z=34..40) in BODY_FRAME."""
    s = None
    for leg in LEG_NAMES:
        (x0, y0), _, _ = leg_vectors(leg)
        sf = coxa_servo_body_frame(leg)
        pad = place_fr(hw_box(-11.0, 39.0, -13.5, 13.5, -21.5, -15.0), sf) + hw_cyl(19.0, 27.5, 34.0, x0, y0)
        s = pad if s is None else (s + pad)
    for bname, (bl, bw, ins) in BOARDS.items():
        bf_w = BOARDS_AT[bname]
        bf = {"origin": [bf_w["origin"][0], bf_w["origin"][1], 40.0], "x": bf_w["x"], "z": bf_w["z"]}
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                px, py, _ = frame_pt(bf, sx * (bl / 2.0 - ins), sy * (bw / 2.0 - ins), 0.0)
                s = s + hw_cyl(3.2, 34.0, 40.0, px, py)
    return s


def body_top_iface_cut():
    """8 coxa servo pockets & 32 M3 pilots, 16 PCB M2 pilots, 6 chassis & 4 shell clearance holes."""
    c = None
    for leg in LEG_NAMES:
        sf = coxa_servo_body_frame(leg)
        sc = hw_box(-10.6, 30.9, -10.4, 10.4, -25.0, 2.0)
        for hx, hy in SERVO_HOLES:
            sc = sc + hw_cyl(1.5, -22.5, -14.5, hx, hy)
        psc = place_fr(sc, sf)
        c = psc if c is None else (c + psc)
    for bname, (bl, bw, ins) in BOARDS.items():
        bf_w = BOARDS_AT[bname]
        bf = {"origin": [bf_w["origin"][0], bf_w["origin"][1], 40.0], "x": bf_w["x"], "z": bf_w["z"]}
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                px, py, _ = frame_pt(bf, sx * (bl / 2.0 - ins), sy * (bw / 2.0 - ins), 0.0)
                c = c + hw_cyl(1.0, 32.0, 40.5, px, py)
    for cx, cy in CHASSIS_COLS + HEAD_BOLT_XY + ABD_BOLT_XY:
        c = c + hw_cyl(1.7, 29.0, 35.0, cx, cy)
    return c


def _coxa_keepout_body():
    """Clearance envelope around all 8 coxa servos, ear screws, horns, and chassis screw heads."""
    k = None
    for leg in LEG_NAMES:
        (x0, y0), _, _ = leg_vectors(leg)
        sf = coxa_servo_body_frame(leg)
        env = place_fr(hw_box(-19.0, 39.0, -12.0, 12.0, -43.0, -3.5), sf) + hw_cyl(14.5, 44.0, 58.0, x0, y0)
        k = env if k is None else (k + env)
    for cx, cy in CHASSIS_COLS:
        k = k + hw_cyl(4.2, 33.5, 38.5, cx, cy)
    return k


def shell_head_iface_add():
    """Mounting keel & bosses at HEAD_BOLT_XY, ultrasonic backstop (x=90..92), and twin eye cowls."""
    s = (
        hw_box(63.5, 92.0, -5.0, 5.0, 34.0, 56.0)
        + hw_cyl(5.2, 34.0, 46.0, 67.5, 0.0)
        + hw_cyl(5.2, 34.0, 46.0, 87.5, 0.0)
        + hw_box(89.5, 92.0, -20.0, 20.0, 38.5, 43.5)
        + cyl_x(10.8, 93.0, 110.0, -13.0, 48.0)
        + cyl_x(10.8, 93.0, 110.0, 13.0, 48.0)
    )
    return s


def shell_head_iface_cut():
    """Ultrasonic board/eye seats, PCB bay clearance, M3 bolt pilots, and coxa/column keepouts."""
    c = (
        hw_box(92.0, 94.4, -23.2, 23.2, 37.4, 58.6)
        + cyl_x(8.4, 91.5, 112.0, -13.0, 48.0)
        + cyl_x(8.4, 91.5, 112.0, 13.0, 48.0)
        + hw_box(6.0, 63.2, -28.8, 28.8, 33.5, 57.5)
        + hw_cyl(1.5, 33.5, 43.0, 67.5, 0.0)
        + hw_cyl(1.5, 33.5, 43.0, 87.5, 0.0)
        + _coxa_keepout_body()
    )
    return c


def shell_abdomen_iface_add():
    """Mounting keel & bosses at ABD_BOLT_XY (z=34..58) in BODY_FRAME."""
    return (
        hw_box(-91.5, -62.5, -5.0, 5.0, 34.0, 59.0)
        + hw_cyl(5.2, 34.0, 46.0, -67.5, 0.0)
        + hw_cyl(5.2, 34.0, 46.0, -87.5, 0.0)
    )


def shell_abdomen_iface_cut():
    """PCB bay clearance, M3 bolt pilots at ABD_BOLT_XY, and coxa/column keepouts."""
    return (
        hw_box(-62.0, 3.2, -29.2, 29.2, 33.5, 57.5)
        + hw_cyl(1.5, 33.5, 43.0, -67.5, 0.0)
        + hw_cyl(1.5, 33.5, 43.0, -87.5, 0.0)
        + _coxa_keepout_body()
    )


def tibia_foot_socket_add():
    """Distal cylindrical collar on tibia at (x=DX_TIBIA, y=0, z=TIBIA_FOOT_Z..TIBIA_FOOT_Z+10)."""
    return hw_cyl(7.8, TIBIA_FOOT_Z, TIBIA_FOOT_Z + 10.0, DX_TIBIA, 0.0)


def tibia_foot_socket_cut():
    """Distal socket bore (r=4.5, depth 5.5) receiving replaceable foot tenon."""
    return hw_cyl(4.5, TIBIA_FOOT_Z - 0.5, TIBIA_FOOT_Z + 5.2, DX_TIBIA, 0.0)


def foot_tenon_add():
    """Plug-in cylindrical tenon (r=4.5, z=FOOT_SPLIT_Z..FOOT_SPLIT_Z+5) on top of foot."""
    return hw_cyl(4.5, FOOT_SPLIT_Z, FOOT_SPLIT_Z + 5.0, 0.0, 0.0)


# =============================================================================
# WORKER BUILD RECIPES (TASKS)
# =============================================================================

TASKS = [
    (
        "body_bottom",
        """Write `def task_body_bottom():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(local z=0 is world z=55.0, +X forward, +Y left, +Z up). Do NOT use fillet or chamfer.
1. Base plate & interfaces:
   `part = prism_xy(BODY_CORE_PTS, 0.0, 4.0) + body_bottom_iface_add()`
2. Stiffening side rails & battery tray walls (battery sits at x=-52.5..52.5, y=-17.5..17.5, z=4.0..29.0):
   - Add longitudinal exoskeleton stiffening ribs: `hw_box(-52.0, 52.0, 44.0, 48.0, 4.0, 8.5)` and `hw_box(-52.0, 52.0, -48.0, -44.0, 4.0, 8.5)`.
   - Add battery side walls: `hw_box(-48.0, 48.0, 18.0, 21.0, 4.0, 17.0)` and `hw_box(-48.0, 48.0, -21.0, -18.0, 4.0, 17.0)`.
   - Add battery end stops: `hw_box(53.0, 56.0, -15.0, 15.0, 4.0, 15.0)` and `hw_box(-56.0, -53.0, -15.0, 15.0, 4.0, 15.0)`.
3. Cuts (pilots, strap slots, cooling slots, wire pass-throughs):
   - Subtract `body_bottom_iface_cut()`.
   - Subtract 2 Velcro strap floor channels & wall slots (leaving z=0..2.0 solid floor):
     for `sx` in `(-25.0, 25.0)`: subtract `hw_box(sx - 7.0, sx + 7.0, -22.0, 22.0, 2.0, 4.0)` and `hw_box(sx - 7.0, sx + 7.0, -22.0, 22.0, 7.0, 10.5)`.
   - Subtract 4 ventral battery cooling slots: for `sy` in `(-10.5, -3.5, 3.5, 10.5)`: subtract `hw_box(-12.0, 12.0, sy - 1.5, sy + 1.5, -0.5, 4.5)`.
   - Subtract 4 wire routing grommet holes: for `wx` in `(-36.0, 36.0)` and `wy` in `(-31.0, 31.0)`: subtract `hw_cyl(4.8, -0.5, 4.5, wx, wy)`.
4. `return as_solid(part)`.""",
    ),
    (
        "body_top",
        """Write `def task_body_top():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(local main deck z=30.0..34.0, +X forward, +Y left, +Z up). Do NOT use fillet or chamfer.
1. Upper deck & servo/PCB interfaces:
   `part = prism_xy(BODY_CORE_PTS, 30.0, 34.0) + body_top_iface_add()`
2. Underside stiffening ribs (clear of battery y=-17.5..17.5 and servos):
   - Add `hw_box(-50.0, 50.0, 23.0, 26.5, 27.5, 30.0)` and `hw_box(-50.0, 50.0, -26.5, -23.0, 27.5, 30.0)`.
3. Cuts (servo windows, ear/PCB pilots, wire pass-through slots & grommets):
   - Subtract `body_top_iface_cut()`.
   - Subtract 3 central servo-bus wire pass-through slots along Y=0:
     for `wx` in `(-45.0, -27.0, -9.0)`: subtract `hw_box(wx - 4.5, wx + 4.5, -2.2, 2.2, 29.0, 35.0)`.
   - Subtract 4 lateral wire routing holes:
     for `wx` in `(-15.0, 15.0)` and `wy` in `(-33.5, 33.5)`: subtract `hw_cyl(4.0, 29.0, 35.0, wx, wy)`.
   - Subtract 2 front sensor wire holes: `hw_cyl(3.8, 29.0, 35.0, 74.0, 11.0)` and `hw_cyl(3.8, 29.0, 35.0, 74.0, -11.0)`.
4. `return as_solid(part)`.""",
    ),
    (
        "shell_head",
        """Write `def task_shell_head():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(cephalothorax carapace spanning x=7.5..110.0, holding ultrasonic eyes at x=92..105.6). Do NOT use fillet or chamfer.
1. Rear carapace dome (x=7.5..63.5) via `dome_3view`:
   - `xy1 = [(7.5, 32.0), (42.0, 32.0), (63.5, 25.0), (63.5, -25.0), (42.0, -32.0), (7.5, -32.0)]`
   - `xz1 = [(7.5, 34.0), (63.5, 34.0), (63.5, 60.0), (38.0, 63.0), (7.5, 61.0)]`
   - `yz1 = [(-32.0, 34.0), (32.0, 34.0), (32.0, 52.0), (18.0, 63.0), (-18.0, 63.0), (-32.0, 52.0)]`
   - `rear_dome = dome_3view(xy1, 34.0, 63.5, xz1, -33.0, 33.0, yz1, 7.0, 64.0)`
2. Front snout & brow visor (x=61.0..108.0, above z=45.0 with front faceplate down to z=37.0):
   - `xy2 = [(61.0, 25.0), (92.0, 25.0), (108.0, 22.0), (108.0, -22.0), (92.0, -25.0), (61.0, -25.0)]`
   - `xz2 = [(61.0, 45.0), (89.5, 45.0), (89.5, 37.0), (108.0, 37.0), (108.0, 57.0), (92.0, 60.5), (61.0, 60.5)]`
   - `yz2 = [(-25.0, 37.0), (25.0, 37.0), (25.0, 54.0), (14.0, 60.5), (-14.0, 60.5), (-25.0, 54.0)]`
   - `snout = dome_3view(xy2, 37.0, 61.0, xz2, -26.0, 26.0, yz2, 60.5, 108.5)`
3. Add dorsal crest, chelicerae cheek accents, and exact interfaces:
   - `crest = hw_box(10.0, 96.0, -2.5, 2.5, 58.0, 64.0)`
   - `fangs = hw_box(95.0, 108.5, 16.5, 21.5, 35.5, 41.0) + hw_box(95.0, 108.5, -21.5, -16.5, 35.5, 41.0)`
   - `part = rear_dome + snout + crest + fangs + shell_head_iface_add()`
4. Hollow brow & add dorsal cooling vents + interface cuts:
   - Subtract brow hollow `hw_box(60.0, 89.5, -21.0, -5.2, 44.5, 56.5) + hw_box(60.0, 89.5, 5.2, 21.0, 44.5, 56.5)`.
   - Subtract 2 pairs of dorsal vent slots: for `vx` in `(20.0, 34.0)` and `sy` in `(-1.0, 1.0)`:
     subtract `hw_box(vx, vx + 8.0, sy * 8.0 - 1.5, sy * 8.0 + 1.5, 56.0, 65.0)`.
   - Subtract `shell_head_iface_cut()`.
5. `return as_solid(part)`.""",
    ),
    (
        "shell_abdomen",
        """Write `def task_shell_abdomen():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(rounded spider opisthosoma & rear carapace spanning x=-122.0..6.0, z=34.0..82.0). Do NOT use fillet or chamfer.
1. Forward thorax saddle (x=-63.5..6.0) via `dome_3view`:
   - `xy1 = [(6.0, 32.5), (-44.0, 32.5), (-63.5, 25.0), (-63.5, -25.0), (-44.0, -32.5), (6.0, -32.5)]`
   - `xz1 = [(-63.5, 34.0), (6.0, 34.0), (6.0, 61.0), (-32.0, 64.0), (-63.5, 62.0)]`
   - `yz1 = [(-32.5, 34.0), (32.5, 34.0), (32.5, 52.0), (18.0, 64.0), (-18.0, 64.0), (-32.5, 52.0)]`
   - `saddle = dome_3view(xy1, 34.0, 64.5, xz1, -33.0, 33.0, yz1, -64.0, 6.5)`
2. Rounded spider abdomen bulb (x=-122.0..-46.0, elevated belly z>=56.5 clearing rear legs) via `dome_3view`:
   - `xy2 = [(-46.0, 25.0), (-68.0, 40.0), (-92.0, 43.0), (-112.0, 30.0), (-122.0, 13.0), (-122.0, -13.0), (-112.0, -30.0), (-92.0, -43.0), (-68.0, -40.0), (-46.0, -25.0)]`
   - `xz2 = [(-122.0, 62.0), (-106.0, 57.0), (-46.0, 57.0), (-46.0, 66.0), (-76.0, 82.0), (-104.0, 79.0), (-122.0, 68.0)]`
   - `yz2 = [(-43.0, 61.0), (-28.0, 57.0), (28.0, 57.0), (43.0, 61.0), (36.0, 74.0), (16.0, 82.0), (-16.0, 82.0), (-36.0, 74.0)]`
   - `bulb = dome_3view(xy2, 56.5, 82.5, xz2, -44.0, 44.0, yz2, -122.5, -45.5)`
   - Bridge waist `waist = hw_box(-66.0, -44.0, -22.0, 22.0, 56.5, 65.0)` and dorsal ridge `ridge = hw_box(-114.0, 4.0, -2.5, 2.5, 60.0, 83.0) & prism_xz([(-114.0, 60.0), (4.0, 60.0), (4.0, 62.5), (-32.0, 65.5), (-76.0, 83.0), (-104.0, 80.0), (-114.0, 70.0)], -2.5, 2.5)`.
   - `part = saddle + bulb + waist + ridge + shell_abdomen_iface_add()`
3. Hollow abdomen interior (keeping >=3.5 mm shell walls), cut 5 pairs of dorsal ventilation slots, and apply interface cuts:
   - Inner bulb hollow `cav = dome_3view([(-52.0, 19.0), (-70.0, 34.0), (-92.0, 37.0), (-108.0, 24.0), (-116.0, 9.0), (-116.0, -9.0), (-108.0, -24.0), (-92.0, -37.0), (-70.0, -34.0), (-52.0, -19.0)], 60.5, 77.5, [(-116.0, 64.0), (-104.0, 60.5), (-52.0, 60.5), (-52.0, 63.0), (-76.0, 77.5), (-102.0, 74.5), (-116.0, 67.0)], -38.0, 38.0, [(-37.0, 63.0), (-24.0, 60.5), (24.0, 60.5), (37.0, 63.0), (31.0, 71.0), (13.0, 77.5), (-13.0, 77.5), (-31.0, 71.0)], -117.0, -51.0)`.
   - Subtract `cav`.
   - For `vx` in `(-58.0, -70.0, -82.0, -94.0, -105.0)` and `sy` in `(-1.0, 1.0)`:
     subtract vent slot `hw_box(vx - 1.5, vx + 1.5, sy * 7.0, sy * 19.0, 70.0, 85.0)` (order y0 < y1: use `min(sy*7.0, sy*19.0)` and `max(sy*7.0, sy*19.0)`).
   - Subtract `shell_abdomen_iface_cut()`.
4. `return as_solid(part)`.""",
    ),
    (
        "coxa",
        """Write `def task_coxa():` returning one Solid via `as_solid(part)` in the coxa local frame
(origin at coxa yaw axis at z=H_FEMUR, +X outward to femur at x=35.0, +Z up, leg midplane at y=0). Do NOT use fillet or chamfer.
1. Joint interfaces:
   `part = clevis_arms_add(COXA_JOINT_LOCAL, r_outer=11.5) + servo_cradle_add(FEMUR_IN_COXA, rail_side="neg_y")`
2. Structural gussets & bulkhead (staying at x >= 21.8 in z=-33.5..18.5 to clear the body):
   - Top horn gusset (z=18.5..22.5): `capsule_xy(0.0, 0.0, 11.2, 23.2, 0.0, 13.0, 18.5, 22.5)`
   - Bottom bearing gusset (z=-37.5..-33.5): `capsule_xy(0.0, 0.0, 11.2, 23.2, 0.0, 13.0, -37.5, -33.5)`
   - Vertical ribbed bulkhead at x=21.8..24.7:
     `hw_box(21.8, 24.7, -13.2, 13.2, -37.5, 22.5)`
     plus passive cheek bridge `hw_box(21.8, 26.0, 10.0, 25.5, -9.0, 9.0)` (uniting bulkhead with passive pivot boss at y=19.5..25.5)
     plus exterior stiffening ribs `hw_box(12.0, 22.5, -2.0, 2.0, 18.5, 24.0)` and `hw_box(12.0, 22.5, -2.0, 2.0, -39.0, -33.5)`.
3. Lightening cutouts & exact interface cuts:
   - Subtract 2 bulkhead lightening windows: `cyl_x(5.5, 20.0, 26.0, 0.0, 8.0)` and `cyl_x(5.5, 20.0, 26.0, 0.0, -21.0)`.
   - Subtract `clevis_arms_cut(COXA_JOINT_LOCAL) + servo_cradle_cut(FEMUR_IN_COXA)`.
4. `return as_solid(part)`.""",
    ),
    (
        "femur",
        """Write `def task_femur():` returning one Solid via `as_solid(part)` in the femur local frame
(origin at femur axis (0,0,0), knee at (55.0, 0.0, 6.0), +X outward, +Z up, twin clevis plates at y=-30..-26 and y=26..30). Do NOT use fillet or chamfer.
1. Proximal & distal clevis interfaces:
   `part = clevis_arms_add(FEMUR_PROX_LOCAL, r_outer=11.5) + clevis_arms_add(FEMUR_DIST_LOCAL, r_outer=11.5)`
2. Twin arched spider femur side-plates & exterior perimeter ribs:
   - Define arched profile `pts_arch = [(0.0, -9.5), (55.0, -3.5), (55.0, 15.5), (27.5, 20.0), (0.0, 11.5)]`.
   - Add horn-side plate `prism_xz(pts_arch, -30.0, -26.0)` and bearing-side plate `prism_xz(pts_arch, 26.0, 30.0)`.
   - Add top arched stiffening flanges (1.5 mm proud on outer faces):
     `rib_pts = [(8.0, 9.0), (27.5, 16.5), (47.0, 12.0), (47.0, 15.5), (27.5, 20.0), (8.0, 12.5)]`
     add `prism_xz(rib_pts, -31.5, -30.0) + prism_xz(rib_pts, 30.0, 31.5)`.
3. Mid-span cross-bridge with integrated servo cable channel (x=22.8..32.8, >22.5 mm clear of both joints):
   - Add main cross-beam `hw_box(22.8, 32.8, -26.5, 26.5, 3.0, 17.5)`.
   - Subtract cable channel trough `hw_box(24.8, 30.8, -22.0, 22.0, 13.5, 18.0)` and add two cable retainer lips `hw_box(24.8, 26.3, -8.0, 8.0, 16.2, 17.5)` + `hw_box(29.3, 30.8, -8.0, 8.0, 16.2, 17.5)`.
4. Truss lightening cutouts & exact interface cuts:
   - Subtract 2 truss windows through both side plates (`y=-33..33`) outside the cross-bridge:
     `cyl_y(4.5, -33.0, 33.0, 14.5, 3.5)` and `cyl_y(4.5, -33.0, 33.0, 41.0, 6.5)`.
   - Subtract central cross-beam weight-relief hole `cyl_x(3.5, 22.0, 34.0, 0.0, 8.5)`.
   - Subtract `clevis_arms_cut(FEMUR_PROX_LOCAL) + clevis_arms_cut(FEMUR_DIST_LOCAL)`.
5. `return as_solid(part)`.""",
    ),
    (
        "tibia",
        """Write `def task_tibia():` returning one Solid via `as_solid(part)` in the tibia local frame
(origin at knee (0,0,0), distal foot shoulder at (8.0, 0.0, -74.0), +X outward, +Z up). Do NOT use fillet or chamfer.
1. Upper knee servo cradle & distal foot socket interfaces:
   `part = servo_cradle_add(TIBIA_PROX_LOCAL, rail_side="pos_y") + tibia_foot_socket_add()`
2. Tapered spider shin & dorsal spine connecting cradle (z=-49..17.5) to foot collar (x=8.0, y=0, z=-74.0..-64.0):
   - Dorsal spine web along outward side:
     `spine_pts = [(10.3, -20.0), (14.5, -20.0), (15.5, -44.0), (13.5, -68.0), (4.0, -68.0), (4.0, -43.5), (10.3, -38.0)]`
     add `prism_xz(spine_pts, -9.0, 9.0)`.
   - Bridge cradle rail (`x=10.3..13.8, y=10.3..13.8`) and passive boss (`y=19.5..25.5`) smoothly into the dorsal spine:
     add `hw_box(4.0, 14.2, -9.0, 22.0, -49.0, -43.0)` and `capsule_xz(12.0, -34.0, 4.0, 8.0, -67.0, 7.2, -7.5, 7.5)`.
   - Add lateral shin stiffening ribs: `capsule_xz(11.0, -42.0, 2.2, 8.0, -66.0, 2.2, -9.2, -7.2)` and `capsule_xz(11.0, -42.0, 2.2, 8.0, -66.0, 2.2, 7.2, 9.2)`.
3. Cable channel, lightening slots & exact interface cuts:
   - Subtract dorsal cable routing groove along outer spine: `hw_box(12.5, 16.5, -2.2, 2.2, -62.0, -24.0)`, then add cable clip bridge `hw_box(13.0, 15.0, -3.5, 3.5, -46.0, -43.0)`.
   - Subtract shin lightening slot: `cyl_y(3.0, -11.0, 11.0, 9.5, -55.0)`.
   - Subtract `servo_cradle_cut(TIBIA_PROX_LOCAL) + tibia_foot_socket_cut()`.
4. `return as_solid(part)`.""",
    ),
    (
        "foot",
        """Write `def task_foot():` returning one Solid via `as_solid(part)` in the foot local frame
(origin at ground contact (0,0,0), shoulder at z=20.0, plug tenon z=20.0..25.0, 100% Y-symmetric). Do NOT use fillet or chamfer.
1. Rounded hemispherical tip & tapered tarsus body:
   - Tip sphere `tip = sphere_at(6.0, 0.0, 0.0, 6.0)` (lowest point at exact z=0.0).
   - Tapered shaft `shaft = cone_z(6.0, 7.8, 6.0, 17.0) + hw_cyl(7.8, 17.0, 20.0, 0.0, 0.0)`.
   - Plug-in tenon `part = tip + shaft + foot_tenon_add()`.
2. Sculpted longitudinal grip flutes (preserving Y-symmetry and >= 1.5 mm walls):
   - For `ang_deg` in `(0.0, 60.0, 120.0, 180.0, 240.0, 300.0)`:
     compute `gx = 7.9 * math.cos(math.radians(ang_deg))`, `gy = 7.9 * math.sin(math.radians(ang_deg))`
     and subtract flute `hw_cyl(1.4, 8.5, 19.0, gx, gy)`.
3. `return as_solid(part)`.""",
    ),
]


# =============================================================================
# SHORT PART CHECKERS (3-6 asserts on single solid, volume, bbox, key features)
# =============================================================================

def check_body_bottom(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 40000.0 < solid.volume < 260000.0
    bb = solid.bounding_box()
    assert max(bb.size.X, bb.size.Y, bb.size.Z) <= 250.0
    assert -1.0 <= bb.min.Z <= 0.5 and 29.5 <= bb.max.Z <= 31.0


def check_body_top(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 35000.0 < solid.volume < 240000.0
    bb = solid.bounding_box()
    assert max(bb.size.X, bb.size.Y, bb.size.Z) <= 250.0
    assert 26.5 <= bb.min.Z <= 28.5 and 39.5 <= bb.max.Z <= 41.0


def check_shell_head(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 12000.0 < solid.volume < 120000.0
    bb = solid.bounding_box()
    assert max(bb.size.X, bb.size.Y, bb.size.Z) <= 250.0
    assert 5.0 <= bb.min.X <= 12.0 and 108.0 <= bb.max.X <= 112.0
    assert 33.5 <= bb.min.Z <= 34.5


def check_shell_abdomen(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 20000.0 < solid.volume < 180000.0
    bb = solid.bounding_box()
    assert max(bb.size.X, bb.size.Y, bb.size.Z) <= 250.0
    assert -124.0 <= bb.min.X <= -118.0 and 33.5 <= bb.min.Z <= 34.5


def check_coxa(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 6000.0 < solid.volume < 45000.0
    bb = solid.bounding_box()
    assert -13.0 <= bb.min.X <= -10.5 and 43.0 <= bb.max.X <= 48.0
    assert -39.5 <= bb.min.Z <= -37.0 and 22.0 <= bb.max.Z <= 25.0


def check_femur(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 8000.0 < solid.volume < 55000.0
    bb = solid.bounding_box()
    assert 74.0 <= bb.size.X <= 82.0 and 59.5 <= bb.size.Y <= 65.0
    assert bb.min.Y <= -29.5 and bb.max.Y >= 29.5


def check_tibia(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 8000.0 < solid.volume < 55000.0
    bb = solid.bounding_box()
    assert -75.0 <= bb.min.Z <= -73.0 and 14.5 <= bb.max.Z <= 20.0
    assert max(bb.size.X, bb.size.Y, bb.size.Z) <= 250.0


def check_foot(solid):
    assert isinstance(solid, bd.Solid) and len(solid.solids()) == 1
    assert 1500.0 < solid.volume < 12000.0
    bb = solid.bounding_box()
    assert abs(bb.min.Z) <= 0.3 and 24.5 <= bb.max.Z <= 25.5
    assert abs(bb.min.Y + bb.max.Y) <= 0.2


# =============================================================================
# STEP 2 REFINEMENTS TO INTERFACE CUT HELPERS
# =============================================================================

def body_bottom_iface_cut():
    """8 coxa M3 pivot pilots, coxa servo bottom clearances, and 6 column M3 pilots."""
    c = None
    for leg in LEG_NAMES:
        (x0, y0), _, _ = leg_vectors(leg)
        sf = coxa_servo_body_frame(leg)
        h = hw_cyl(1.5, -0.5, 6.5, x0, y0) + place_fr(hw_box(-10.6, 30.9, -10.4, 10.4, -42.6, -35.0), sf)
        c = h if c is None else (c + h)
    for cx, cy in CHASSIS_COLS:
        c = c + hw_cyl(1.5, 19.0, 30.5, cx, cy)
    return c


def shell_head_iface_cut():
    """Stepped PCB bay clearances preserving side-skirt arches, eye seats, pilots & keepouts."""
    pcb_bay = (
        hw_box(6.0, 40.5, -28.4, 28.4, 33.5, 44.5)
        + hw_box(6.0, 40.5, -23.4, 23.4, 44.0, 53.5)
        + hw_box(40.0, 62.2, -22.4, 22.4, 33.5, 44.5)
        + hw_box(62.0, 64.2, -22.4, -5.4, 33.5, 44.5)
        + hw_box(62.0, 64.2, 5.4, 22.4, 33.5, 44.5)
        + hw_box(40.0, 58.5, -17.8, 17.8, 44.0, 53.5)
    )
    return (
        pcb_bay
        + hw_box(92.0, 94.4, -23.2, 23.2, 37.4, 58.6)
        + cyl_x(8.4, 91.5, 112.0, -13.0, 48.0)
        + cyl_x(8.4, 91.5, 112.0, 13.0, 48.0)
        + hw_cyl(1.5, 33.5, 43.0, 67.5, 0.0)
        + hw_cyl(1.5, 33.5, 43.0, 87.5, 0.0)
        + _coxa_keepout_body()
    )


def shell_abdomen_iface_cut():
    """Stepped servo-PCB bay clearances preserving continuous carapace arch, pilots & keepouts."""
    pcb_bay = (
        hw_box(-44.0, 6.5, -29.4, 29.4, 33.5, 44.5)
        + hw_box(-61.5, -43.5, -5.6, 5.6, 33.5, 44.5)
        + hw_box(-64.5, -44.0, -33.5, -5.4, 33.5, 44.5)
        + hw_box(-64.5, -44.0, 5.4, 33.5, 33.5, 44.5)
        + hw_box(-56.5, 6.5, -24.5, 24.5, 44.0, 53.5)
    )
    return (
        pcb_bay
        + hw_cyl(1.5, 33.5, 43.0, -67.5, 0.0)
        + hw_cyl(1.5, 33.5, 43.0, -87.5, 0.0)
        + _coxa_keepout_body()
    )


# =============================================================================
# STEP 2 WORLD ASSEMBLY SUBSYSTEMS & METADATA EXPORT
# =============================================================================

BODY_PRINTED_NAMES = ("body_bottom", "body_top", "shell_head", "shell_abdomen")
JOINT_TYPES = ("coxa", "femur", "tibia")
LEG_SEGMENT_PLACERS = (
    ("coxa", coxa_part_frame),
    ("femur", femur_part_frame),
    ("tibia", tibia_part_frame),
    ("foot", foot_part_frame),
)


def _json_clean(obj):
    if isinstance(obj, dict):
        return {str(k): _json_clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_clean(v) for v in obj]
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return obj
    if isinstance(obj, int):
        return int(obj)
    return float(obj)


def _build_hw_cache(screw_specs):
    screw_keys = {(int(s["d"]), int(s["L"])) for s in screw_specs.values()}
    return {
        "servo": servo(),
        "horn": horn(),
        "bearing": bearing(),
        "battery": battery(),
        "ultrasonic": ultrasonic(),
        "boards": {bname: board(bname) for bname in BOARDS},
        "screws": {(d, length): screw(d, length) for d, length in screw_keys},
    }


def assemble_body_printed(P, parts):
    for bname in BODY_PRINTED_NAMES:
        parts[bname] = as_solid(place_fr(P[bname], BODY_FRAME))


def assemble_electronics(parts, boards_at, hw_s):
    parts["battery"] = as_solid(place_fr(hw_s["battery"], boards_at["battery"]))
    parts["sensor_ultrasonic"] = as_solid(place_fr(hw_s["ultrasonic"], boards_at["sensor_ultrasonic"]))
    for bname in BOARDS:
        parts[bname] = as_solid(place_fr(hw_s["boards"][bname], boards_at[bname]))


def assemble_leg_printed(P, leg, parts):
    for seg_name, frame_fn in LEG_SEGMENT_PLACERS:
        parts[f"{seg_name}_{leg}"] = as_solid(place_fr(P[seg_name], frame_fn(leg)))


def assemble_joint_hw(leg, jtype, parts, servos_at, hw_s):
    jkey = f"{leg}.{jtype}"
    sf = servos_at[jkey]
    bf = {"origin": frame_pt(sf, 0.0, 0.0, BEARING_ZS), "x": sf["x"], "z": sf["z"]}
    parts[f"servo_{leg}_{jtype}"] = as_solid(place_fr(hw_s["servo"], sf))
    parts[f"horn_{leg}_{jtype}"] = as_solid(place_fr(hw_s["horn"], sf))
    parts[f"bearing_{leg}_{jtype}"] = as_solid(place_fr(hw_s["bearing"], bf))


def place_screw_world(sc_spec, hw_s):
    base = hw_s["screws"][(int(sc_spec["d"]), int(sc_spec["L"]))]
    dvec = sc_spec["dir"]
    return as_solid(place(base, sc_spec["origin"], dvec, ortho_x_for_z(dvec)))


def assemble_all_screws(parts, screw_specs, hw_s):
    for sname, sc_spec in screw_specs.items():
        parts[sname] = place_screw_world(sc_spec, hw_s)


def assemble(P):
    links, joints, servos_at, boards_at, screw_specs = _build_metadata()
    hw_s = _build_hw_cache(screw_specs)
    parts = {}

    assemble_body_printed(P, parts)
    assemble_electronics(parts, boards_at, hw_s)

    for leg in LEG_NAMES:
        assemble_leg_printed(P, leg, parts)
        for jtype in JOINT_TYPES:
            assemble_joint_hw(leg, jtype, parts, servos_at, hw_s)

    assemble_all_screws(parts, screw_specs, hw_s)

    assert set(parts.keys()) == set(links.keys()), "Mismatch between placed parts and LINKS"
    meta = _json_clean({
        "LINKS": links,
        "JOINTS": joints,
        "SERVOS": servos_at,
        "BOARDS_AT": boards_at,
        "SCREWS": screw_specs,
    })
    return parts, meta
