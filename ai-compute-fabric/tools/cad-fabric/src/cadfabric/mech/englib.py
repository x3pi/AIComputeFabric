"""Engineering research & verification library for Mechanical CAD (`mech` mode).

Dual-use module (pure Python stdlib, zero external dependencies):
1. Host: `inspect_calc_script(source)` validates AST safety of advisor-written
   calculation scripts before execution in the Docker sandbox.
2. Sandbox (`python calc.py`): provides structural, mechanical, geotechnical, and
   kinematic helpers (EN 10219 / EC3 / EC2 / ISO 898 / EN 13411) plus `CalcSuite`
   which prints a machine-readable `CALC {...}` JSON line.
"""
import ast
import json
import math

ALLOWED_IMPORTS = {
    "math", "json", "os", "sys", "re", "itertools", "statistics",
    "collections", "functools", "englib",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "system", "popen", "open"}

# EN 1993-1-1 buckling curve imperfection factors alpha
IMPERFECTION = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}

# ISO 898-1 bolt nominal strength & tensile stress area As (mm^2)
_BOLT_AT = {
    6: 20.1, 8: 36.6, 10: 58.0, 12: 84.3, 14: 115.0, 16: 157.0,
    20: 245.0, 22: 303.0, 24: 353.0, 27: 459.0, 30: 561.0, 36: 817.0,
}
_BOLT_GRADE = {
    "4.6": (240.0, 400.0), "5.6": (300.0, 500.0), "8.8": (640.0, 800.0),
    "10.9": (900.0, 1000.0), "12.9": (1080.0, 1200.0),
}

# EN 12385-4 6x36WS-IWRC 1960 MPa Minimum Breaking Force MBF (kN)
_ROPE_6X36_MBF_KN = {
    8: 43.0, 10: 67.4, 12: 97.1, 14: 132.0, 16: 173.0, 18: 218.0,
    20: 270.0, 22: 327.0, 24: 389.0, 26: 456.0, 28: 529.0, 32: 691.0,
}

# Selected common rolled H-Beam sections (h, b, tw, tf, area_mm2, Ix_mm4, Iy_mm4, kg_m)
_HBEAM_TABLE = {
    "H150": (150.0, 150.0, 7.0, 10.0, 4014.0, 1640e4, 563e4, 31.5),
    "H200": (200.0, 200.0, 8.0, 12.0, 6353.0, 4720e4, 1600e4, 49.9),
    "H250": (250.0, 250.0, 9.0, 14.0, 9218.0, 10800e4, 3650e4, 72.4),
    "H300": (300.0, 300.0, 10.0, 15.0, 11980.0, 20400e4, 6750e4, 94.0),
    "H350": (350.0, 350.0, 12.0, 19.0, 17390.0, 40300e4, 13600e4, 137.0),
    "H400": (400.0, 400.0, 13.0, 21.0, 21870.0, 66600e4, 22400e4, 172.0),
}

ENGLIB_DOC = """`englib` sandbox calculation API (`import englib`):
- `suite = englib.CalcSuite(params={...})`
- `suite.check(id, ok_or_fn, text="", detail="")` -> records named check (`fn` returns `(bool, detail)` or `(ok, text, detail)`)
- `suite.set_param(key, value)` -> stores verified numeric dimensions/parameters for `spec.md` & `plan.py`
- `suite.emit()` -> prints required `CALC {...}` JSON line
- `englib.shs(b_mm, t_mm)` -> `{A_mm2, I_mm4, W_mm3, i_mm, kg_m}` (square hollow section, EN 10219 approximation)
- `englib.rhs(h_mm, b_mm, t_mm)` -> `{A_mm2, Ix_mm4, Iy_mm4, Wx_mm3, Wy_mm3, ix_mm, iy_mm, kg_m}`
- `englib.chs(d_mm, t_mm)` -> `{A_mm2, I_mm4, W_mm3, i_mm, kg_m}` (circular hollow section)
- `englib.hbeam(name_or_dims)` -> `"H150".."H400"` or `(h, b, tw, tf)` -> `{A_mm2, Ix_mm4, Iy_mm4, Wx_mm3, Wy_mm3, ix_mm, iy_mm, kg_m}`
- `englib.wire_rope_6x36(d_mm, safety_factor=3.0)` -> `{d_mm, mbf_kN, wll_kN, kN_per_mm_m}`
- `englib.bolt_iso(d_mm, grade="8.8", shear_planes=1)` -> `{d_mm, As_mm2, Fv_Rd_kN, Ft_Rd_kN}`
- `englib.pin_ec3(d_mm, t_plate_mm, fy_MPa=355, fub_pin_MPa=600, shear_planes=2)` -> `{Fv_Rd_kN, Fb_Rd_kN, Rd_kN}`
- `englib.ec3_buckling(A_mm2, I_mm4, L_eff_mm, fy_MPa=355, curve="a", gamma_M1=1.0, E_MPa=210000)` -> `{lambda_bar, chi, N_b_Rd_kN, N_cr_kN}`
- `englib.stepped_column_flex(segments, P_axial_kN=0.0, H_top_kN=0.0, q_wind_kN_per_m=0.0, E_MPa=210000)` -> `{total_height_mm, tip_deflection_mm, max_moment_kNm, min_N_cr_kN, critical_ratio}` (`segments=[(L_mm, I_mm4, joint_rot_stiff_kNm_per_rad), ...]`)
- `englib.p_delta_factor(N_Ed_kN, N_cr_kN)` -> `{alpha_cr, amp_factor}`
- `englib.concrete_cone_ec2(h_ef_mm, fck_cube_MPa=30, cracked=False)` -> `{N_Rk_c_kN, N_Rd_c_kN}`
- `englib.pier_stability(W_pier_kN, B_mm, H_load_kN, arm_mm, mu=0.5, k_passive_kN=0.0)` -> `{SF_overturn, SF_slide, eccentricity_mm}`
- `englib.tilt_up_kinematics(L_col_mm, anchor_x_mm, anchor_z_mm, lug_s_mm, attach_s_mm=None, mass_kg=0.0, theta_deg=5.0)` -> `{T_cable_kN, F_cylinder_kN, R_hinge_kN, rope_len_mm}`
- `englib.hydraulic_thrust_kN(bore_mm, rod_mm=0.0, pressure_bar=210.0, extend=True, eta=0.9)` -> `float` (kN)"""


def inspect_calc_script(source):
    """Validate AST safety of a generated engineering calculation script -> problem description or ''."""
    if not source or not str(source).strip():
        return "empty script"
    try:
        tree = ast.parse(source)
    except SyntaxError as err:
        return "SyntaxError at line %s: %s" % (err.lineno, err.msg)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return "forbidden import %r" % alias.name
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORTS:
                return "forbidden import from %r" % node.module
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return "forbidden call %r" % node.func.id
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                return "forbidden call %r" % node.func.attr
    return ""


class CalcSuite:
    """Collector and JSON reporter for sandbox verification scripts."""

    def __init__(self, params=None):
        self.params = dict(params or {})
        self.results = []

    def set_param(self, key, value):
        self.params[str(key)] = value
        return value

    def check(self, check_id, ok_or_fn, text="", detail=""):
        cid = str(check_id or ("C%d" % (len(self.results) + 1))).strip()
        txt = str(text or cid).strip()
        det = str(detail or "").strip()
        ok = False
        if callable(ok_or_fn):
            try:
                res = ok_or_fn()
                if isinstance(res, tuple):
                    if len(res) >= 3:
                        ok, txt, det = bool(res[0]), str(res[1] or txt), str(res[2] or det)
                    elif len(res) == 2:
                        ok, det = bool(res[0]), str(res[1] or det)
                    elif len(res) == 1:
                        ok = bool(res[0])
                else:
                    ok = bool(res)
            except Exception as err:
                ok = False
                det = "%s: %s" % (type(err).__name__, err)
        else:
            ok = bool(ok_or_fn)
        self.results.append({"id": cid, "ok": ok, "text": txt, "detail": det})
        return ok

    def summary(self):
        passed = sum(1 for r in self.results if r["ok"])
        return {
            "passed": passed,
            "total": len(self.results),
            "results": self.results,
            "params": self.params,
        }

    def emit(self):
        payload = self.summary()
        print("CALC " + json.dumps(payload, ensure_ascii=False))
        return payload


def shs(b_mm, t_mm):
    """Square hollow section (EN 10219 approx with rounded corners r=1.5*t)."""
    b = float(b_mm); t = float(t_mm)
    if b <= 2.0 * t or t <= 0:
        raise ValueError("invalid SHS dimensions")
    bi = b - 2.0 * t
    # Outer/inner corner subtraction correction ~ 0.858 * (ro^2 - ri^2)
    ro = 1.5 * t; ri = 0.5 * t
    A = b * b - bi * bi - 0.858 * (ro * ro - ri * ri)
    I = (b ** 4 - bi ** 4) / 12.0 * 0.96
    W = I / (b / 2.0)
    i = math.sqrt(I / A)
    kg_m = A * 7850e-6
    return {"A_mm2": A, "I_mm4": I, "W_mm3": W, "i_mm": i, "kg_m": kg_m}


def rhs(h_mm, b_mm, t_mm):
    """Rectangular hollow section (EN 10219 approximation)."""
    h = float(h_mm); b = float(b_mm); t = float(t_mm)
    if h <= 2.0 * t or b <= 2.0 * t or t <= 0:
        raise ValueError("invalid RHS dimensions")
    hi = h - 2.0 * t; bi = b - 2.0 * t
    ro = 1.5 * t; ri = 0.5 * t
    A = h * b - hi * bi - 0.858 * (ro * ro - ri * ri)
    Ix = (b * (h ** 3) - bi * (hi ** 3)) / 12.0 * 0.96
    Iy = (h * (b ** 3) - hi * (bi ** 3)) / 12.0 * 0.96
    Wx = Ix / (h / 2.0); Wy = Iy / (b / 2.0)
    return {
        "A_mm2": A, "Ix_mm4": Ix, "Iy_mm4": Iy, "Wx_mm3": Wx, "Wy_mm3": Wy,
        "ix_mm": math.sqrt(Ix / A), "iy_mm": math.sqrt(Iy / A), "kg_m": A * 7850e-6,
    }


def chs(d_mm, t_mm):
    """Circular hollow section."""
    d = float(d_mm); t = float(t_mm)
    if d <= 2.0 * t or t <= 0:
        raise ValueError("invalid CHS dimensions")
    di = d - 2.0 * t
    A = math.pi / 4.0 * (d * d - di * di)
    I = math.pi / 64.0 * (d ** 4 - di ** 4)
    W = I / (d / 2.0)
    return {"A_mm2": A, "I_mm4": I, "W_mm3": W, "i_mm": math.sqrt(I / A), "kg_m": A * 7850e-6}


def hbeam(name_or_dims):
    """Wide-flange H-Beam section properties from table ('H150'..'H400') or (h, b, tw, tf)."""
    if isinstance(name_or_dims, str):
        key = name_or_dims.strip().upper()
        if key not in _HBEAM_TABLE:
            raise ValueError("unknown H-beam %r (choices: %s)" % (name_or_dims, ", ".join(_HBEAM_TABLE)))
        h, b, tw, tf, A, Ix, Iy, kg_m = _HBEAM_TABLE[key]
        return {
            "A_mm2": A, "Ix_mm4": Ix, "Iy_mm4": Iy,
            "Wx_mm3": Ix / (h / 2.0), "Wy_mm3": Iy / (b / 2.0),
            "ix_mm": math.sqrt(Ix / A), "iy_mm": math.sqrt(Iy / A), "kg_m": kg_m,
        }
    h, b, tw, tf = (float(x) for x in name_or_dims)
    hw = h - 2.0 * tf
    A = 2.0 * b * tf + hw * tw
    Ix = (b * (h ** 3) - (b - tw) * (hw ** 3)) / 12.0
    Iy = (2.0 * tf * (b ** 3) + hw * (tw ** 3)) / 12.0
    return {
        "A_mm2": A, "Ix_mm4": Ix, "Iy_mm4": Iy,
        "Wx_mm3": Ix / (h / 2.0), "Wy_mm3": Iy / (b / 2.0),
        "ix_mm": math.sqrt(Ix / A), "iy_mm": math.sqrt(Iy / A), "kg_m": A * 7850e-6,
    }


def wire_rope_6x36(d_mm, safety_factor=3.0):
    """EN 12385-4 6x36WS-IWRC 1960 MPa wire rope breaking force & axial stiffness k = EA/L."""
    d = float(d_mm); sf = max(1.0, float(safety_factor))
    if d <= 0:
        raise ValueError("diameter must be positive")
    # Use table lookup with d^2 scaling fallback
    if int(round(d)) in _ROPE_6X36_MBF_KN and abs(d - round(d)) < 1e-6:
        mbf = _ROPE_6X36_MBF_KN[int(round(d))]
    else:
        mbf = 0.674 * (d * d)
    # Effective metallic area ~ 0.455 * (pi/4) * d^2, E_rope ~ 105000 MPa
    A_eff = 0.455 * math.pi / 4.0 * d * d
    EA_kN = A_eff * 105.0
    return {"d_mm": d, "mbf_kN": mbf, "wll_kN": mbf / sf, "EA_kN": EA_kN}


def bolt_iso(d_mm, grade="8.8", shear_planes=1):
    """EN 1993-1-8 ISO bolt design shear (Fv,Rd) and tension (Ft,Rd) resistance (gamma_M2 = 1.25)."""
    d = int(round(float(d_mm)))
    if d not in _BOLT_AT:
        As = 0.785 * math.pi / 4.0 * float(d_mm) ** 2
    else:
        As = _BOLT_AT[d]
    g = str(grade).strip()
    if g not in _BOLT_GRADE:
        raise ValueError("unsupported bolt grade %r" % grade)
    _, fub = _BOLT_GRADE[g]
    alpha_v = 0.5 if g in ("10.9", "12.9") else 0.6
    gamma_M2 = 1.25
    Fv_Rd = int(shear_planes) * alpha_v * fub * As / gamma_M2 / 1000.0
    Ft_Rd = 0.9 * fub * As / gamma_M2 / 1000.0
    return {"d_mm": float(d_mm), "As_mm2": As, "Fv_Rd_kN": Fv_Rd, "Ft_Rd_kN": Ft_Rd}


def pin_ec3(d_mm, t_plate_mm, fy_MPa=355.0, fub_pin_MPa=600.0, shear_planes=2):
    """EN 1993-1-8 Section 3.13 pin shear and bearing resistance (gamma_M0=1.0, gamma_M2=1.25)."""
    d = float(d_mm); t = float(t_plate_mm)
    A = math.pi / 4.0 * d * d
    Fv_Rd = int(shear_planes) * 0.6 * A * float(fub_pin_MPa) / 1.25 / 1000.0
    Fb_Rd = 1.5 * t * d * float(fy_MPa) / 1.0 / 1000.0
    return {"Fv_Rd_kN": Fv_Rd, "Fb_Rd_kN": Fb_Rd, "Rd_kN": min(Fv_Rd, Fb_Rd)}


def ec3_buckling(A_mm2, I_mm4, L_eff_mm, fy_MPa=355.0, curve="a", gamma_M1=1.0, E_MPa=210000.0):
    """EN 1993-1-1 Clause 6.3.1 flexural buckling resistance N_b,Rd."""
    A = float(A_mm2); I = float(I_mm4); L = float(L_eff_mm)
    fy = float(fy_MPa); E = float(E_MPa); gM1 = float(gamma_M1)
    if A <= 0 or I <= 0 or L <= 0:
        raise ValueError("A, I, L_eff must be positive")
    N_cr_N = (math.pi ** 2) * E * I / (L ** 2)
    N_pl_N = A * fy
    lambda_bar = math.sqrt(N_pl_N / N_cr_N)
    if lambda_bar <= 0.2:
        chi = 1.0
    else:
        alpha = IMPERFECTION.get(str(curve).lower(), 0.34)
        phi = 0.5 * (1.0 + alpha * (lambda_bar - 0.2) + lambda_bar ** 2)
        disc = max(0.0, phi * phi - lambda_bar * lambda_bar)
        chi = min(1.0, 1.0 / (phi + math.sqrt(disc)))
    N_b_Rd_kN = chi * N_pl_N / gM1 / 1000.0
    return {"lambda_bar": lambda_bar, "chi": chi, "N_b_Rd_kN": N_b_Rd_kN, "N_cr_kN": N_cr_N / 1000.0}


def stepped_column_flex(segments, P_axial_kN=0.0, H_top_kN=0.0, q_wind_kN_per_m=0.0, E_MPa=210000.0):
    """Euler-Bernoulli integration for multi-stage stepped cantilever column with optional joint slip stiffness.

    `segments`: list bottom-to-top of `(L_mm, I_mm4)` or `(L_mm, I_mm4, joint_rot_stiff_kNm_per_rad)`.
    Returns tip deflection (mm), base moment (kNm), and harmonic-equivalent critical buckling load `min_N_cr_kN`.
    """
    if not segments:
        raise ValueError("segments cannot be empty")
    segs = []
    H_tot_mm = 0.0
    for seg in segments:
        L = float(seg[0]); I = float(seg[1])
        kj = float(seg[2]) if len(seg) > 2 and seg[2] else 0.0
        segs.append((L, I, kj))
        H_tot_mm += L
    E_kN_mm2 = float(E_MPa) / 1000.0

    def moment_at(z_mm):
        rem = H_tot_mm - z_mm
        M_kNmm = float(H_top_kN) * rem + 0.5 * (float(q_wind_kN_per_m) / 1000.0) * (rem ** 2)
        return M_kNmm

    steps = 40
    z_base = 0.0
    slope = 0.0
    defl = 0.0
    max_M_kNm = 0.0
    inv_EI_weighted = 0.0
    for L, I, kj in segs:
        EI = E_kN_mm2 * I
        dz = L / steps
        if kj > 0:
            # Joint at bottom of segment rotates proportionally to moment at z_base
            M_j_kNm = moment_at(z_base) / 1000.0
            slope += M_j_kNm / kj
        for i in range(steps):
            zm = z_base + (i + 0.5) * dz
            M = moment_at(zm)
            max_M_kNm = max(max_M_kNm, abs(M) / 1000.0)
            kappa = M / EI
            defl += slope * dz + 0.5 * kappa * dz * dz
            slope += kappa * dz
            w_sin = math.sin(math.pi * zm / (2.0 * H_tot_mm)) ** 2
            inv_EI_weighted += (w_sin / EI) * dz
        z_base += L
    max_M_kNm = max(max_M_kNm, abs(moment_at(0.0)) / 1000.0)
    EI_eff = (0.5 * H_tot_mm) / max(inv_EI_weighted, 1e-18)
    N_cr_kN = (math.pi ** 2) * EI_eff / ((2.0 * H_tot_mm) ** 2)
    amp = 1.0
    if float(P_axial_kN) > 0 and N_cr_kN > float(P_axial_kN):
        amp = 1.0 / (1.0 - float(P_axial_kN) / N_cr_kN)
    elif float(P_axial_kN) >= N_cr_kN:
        amp = 999.0
    return {
        "total_height_mm": H_tot_mm,
        "tip_deflection_mm": defl * amp,
        "first_order_deflection_mm": defl,
        "max_moment_kNm": max_M_kNm * amp,
        "min_N_cr_kN": N_cr_kN,
        "amp_factor": amp,
    }


def p_delta_factor(N_Ed_kN, N_cr_kN):
    """EN 1993-1-1 Clause 5.2.1 alpha_cr = N_cr / N_Ed and P-Delta amplification 1/(1 - 1/alpha_cr)."""
    n_ed = float(N_Ed_kN); n_cr = float(N_cr_kN)
    if n_ed <= 0:
        return {"alpha_cr": 999.0, "amp_factor": 1.0}
    alpha_cr = n_cr / n_ed
    amp = (1.0 / (1.0 - 1.0 / alpha_cr)) if alpha_cr > 1.0 else 999.0
    return {"alpha_cr": alpha_cr, "amp_factor": amp}


def concrete_cone_ec2(h_ef_mm, fck_cube_MPa=30.0, cracked=False, gamma_Mc=1.5):
    """EN 1992-4 Clause 7.2.1.4 uncracked/cracked concrete cone breakout tensile capacity."""
    hef = float(h_ef_mm); fck = float(fck_cube_MPa)
    k1 = 7.7 if cracked else 11.0
    N_Rk_c_kN = k1 * math.sqrt(fck) * (hef ** 1.5) / 1000.0
    return {"N_Rk_c_kN": N_Rk_c_kN, "N_Rd_c_kN": N_Rk_c_kN / float(gamma_Mc)}


def pier_stability(W_pier_kN, B_mm, H_load_kN, arm_mm, mu=0.5, k_passive_kN=0.0):
    """Pier footing overturning and sliding stability safety factors."""
    W = float(W_pier_kN); B = float(B_mm); H = float(H_load_kN); arm = float(arm_mm)
    M_stab = W * (B / 2.0) / 1000.0
    M_ovt = max(1e-9, H * arm / 1000.0)
    sf_ovt = M_stab / M_ovt
    R_slide = W * float(mu) + float(k_passive_kN)
    sf_slide = R_slide / max(1e-9, H)
    ecc_mm = (H * arm) / max(1e-9, W)
    return {"SF_overturn": sf_ovt, "SF_slide": sf_slide, "eccentricity_mm": ecc_mm}


def tilt_up_kinematics(L_col_mm, anchor_x_mm, anchor_z_mm, lug_s_mm, attach_s_mm=None, mass_kg=0.0, theta_deg=5.0):
    """Single-hinge base column tilt-up statics at angle theta_deg above horizontal (0=flat, 90=vertical)."""
    L = float(L_col_mm); ax = float(anchor_x_mm); az = float(anchor_z_mm); s_lug = float(lug_s_mm)
    s_cyl = float(attach_s_mm if attach_s_mm is not None else 0.25 * L)
    th = math.radians(float(theta_deg))
    W_kN = float(mass_kg) * 9.81 / 1000.0
    M_grav_kNmm = W_kN * (0.5 * L) * math.cos(th)
    lx = s_lug * math.cos(th); lz = s_lug * math.sin(th)
    dx = ax - lx; dz = az - lz
    rope_len = math.hypot(dx, dz)
    # Moment arm of vector from hinge (0,0) -> (lx,lz) crossed with unit rope force (dx,dz)/rope_len
    arm_rope = abs(lx * (dz / max(rope_len, 1e-6)) - lz * (dx / max(rope_len, 1e-6)))
    T_cable = M_grav_kNmm / max(arm_rope, 1e-6)
    cx = s_cyl * math.cos(th); cz = s_cyl * math.sin(th)
    cdx = -0.35 * L - cx; cdz = 0.0 - cz
    clen = max(1e-6, math.hypot(cdx, cdz))
    arm_cyl = abs(cx * (cdz / clen) - cz * (cdx / clen))
    F_cyl = M_grav_kNmm / max(arm_cyl, 1e-6)
    return {
        "T_cable_kN": T_cable,
        "F_cylinder_kN": F_cyl,
        "R_hinge_kN": max(W_kN, T_cable),
        "rope_len_mm": rope_len,
    }


def hydraulic_thrust_kN(bore_mm, rod_mm=0.0, pressure_bar=210.0, extend=True, eta=0.9):
    """Hydraulic cylinder effective push/pull thrust in kN."""
    Ab = math.pi / 4.0 * float(bore_mm) ** 2
    Ar = 0.0 if extend else (math.pi / 4.0 * float(rod_mm) ** 2)
    A_eff = max(0.0, Ab - Ar)
    p_MPa = float(pressure_bar) * 0.1
    return A_eff * p_MPa * float(eta) / 1000.0

