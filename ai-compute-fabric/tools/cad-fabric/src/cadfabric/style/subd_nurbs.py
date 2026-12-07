"""Class-A Freeform Surfacing Kernel (`subd_nurbs.py`):
1. DeRose-Kass-Truong Semi-Sharp Crease Catmull-Clark Subdivision (`SubDCage` & structured quad grids)
   supporting smooth C2 organic expanses, accelerated automotive bone/tension creases (`sharpness` in 0..4),
   and exact `Y=0` centerline mirror tangent continuity.
2. Bidirectional Coons-Gordon 3D Curve-Network Interpolation (`gordon_surface_grid`) freeing styling
   surfaces from 1-axis planar lofting.
3. Exact OpenCASCADE `Geom_BSplineSurface` C2 fitting & quantitative Gaussian/Mean curvature diagnostics.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Sequence
import numpy as np


@dataclass
class SubDCage:
    """Quad-dominant Catmull-Clark control cage with semi-sharp edge & vertex crease weights."""
    vertices: np.ndarray                                   # (V, 3) float64 in mm
    quads: list[tuple[int, int, int, int]]                 # list of 4-tuples (CCW outward)
    edge_creases: dict[tuple[int, int], float] = field(default_factory=dict)
    vertex_creases: dict[int, float] = field(default_factory=dict)
    mirror_y0_vertices: set[int] = field(default_factory=set)

    def normalized_edge(self, a: int, b: int) -> tuple[int, int]:
        return (a, b) if a < b else (b, a)

    def set_crease(self, a: int, b: int, sharpness: float) -> None:
        if sharpness > 0.0:
            self.edge_creases[self.normalized_edge(a, b)] = float(sharpness)

    def subdivide_once(self) -> "SubDCage":
        """Perform 1 step of DeRose-Kass-Truong semi-sharp Catmull-Clark subdivision."""
        V = np.asarray(self.vertices, dtype=np.float64)
        n_v = len(V)
        n_f = len(self.quads)

        # 1. Face points: centroid of each quad
        face_pts = np.zeros((n_f, 3), dtype=np.float64)
        for fi, (v0, v1, v2, v3) in enumerate(self.quads):
            face_pts[fi] = 0.25 * (V[v0] + V[v1] + V[v2] + V[v3])

        # Build edge -> incident faces and vertex -> incident edges/faces adjacency
        edge_faces: dict[tuple[int, int], list[int]] = {}
        vert_faces: list[list[int]] = [[] for _ in range(n_v)]
        vert_edges: list[list[tuple[int, int]]] = [[] for _ in range(n_v)]

        for fi, q in enumerate(self.quads):
            for k in range(4):
                a, b = q[k], q[(k + 1) % 4]
                ek = (a, b) if a < b else (b, a)
                edge_faces.setdefault(ek, []).append(fi)
                vert_faces[a].append(fi)

        edge_list = list(edge_faces.keys())
        edge_idx_map: dict[tuple[int, int], int] = {}
        for ei, ek in enumerate(edge_list):
            edge_idx_map[ek] = ei
            vert_edges[ek[0]].append(ek)
            vert_edges[ek[1]].append(ek)

        # 2. Edge points (blending smooth Catmull-Clark rule with sharp midpoint rule via sharpness `s`)
        edge_pts = np.zeros((len(edge_list), 3), dtype=np.float64)
        for ei, ek in enumerate(edge_list):
            a, b = ek
            sharp_pt = 0.5 * (V[a] + V[b])
            inc_f = edge_faces[ek]
            s = float(self.edge_creases.get(ek, 0.0))
            if len(inc_f) < 2:
                # Open boundary edge (unless BOTH vertices lie on Y=0 mirror plane, where mirror face exists!)
                if a in self.mirror_y0_vertices and b in self.mirror_y0_vertices and len(inc_f) == 1:
                    fp = face_pts[inc_f[0]].copy()
                    fp_mir = np.array([fp[0], -fp[1], fp[2]], dtype=np.float64)
                    smooth_pt = 0.25 * (V[a] + V[b] + fp + fp_mir)
                    w = min(1.0, max(0.0, s))
                    edge_pts[ei] = (1.0 - w) * smooth_pt + w * sharp_pt
                    edge_pts[ei][1] = 0.0
                else:
                    edge_pts[ei] = sharp_pt
            else:
                smooth_pt = 0.25 * (V[a] + V[b] + face_pts[inc_f[0]] + face_pts[inc_f[1]])
                w = min(1.0, max(0.0, s))
                edge_pts[ei] = (1.0 - w) * smooth_pt + w * sharp_pt

        # 3. Updated original vertices (smooth vs dart vs crease vs corner)
        new_orig_v = np.zeros_like(V)
        for vi in range(n_v):
            inc_e = vert_edges[vi]
            inc_f = vert_faces[vi]
            if not inc_e:
                new_orig_v[vi] = V[vi]
                continue

            # Boundary edges & sharp edges incident to vi
            bnd_e = [ek for ek in inc_e if len(edge_faces[ek]) < 2 and not (
                ek[0] in self.mirror_y0_vertices and ek[1] in self.mirror_y0_vertices
            )]
            sharp_e = [ek for ek in inc_e if self.edge_creases.get(ek, 0.0) > 0.0]

            if bnd_e:
                # Boundary vertex: cubic B-spline boundary rule [1/8, 6/8, 1/8]
                if len(bnd_e) == 2:
                    n0 = bnd_e[0][1] if bnd_e[0][0] == vi else bnd_e[0][0]
                    n1 = bnd_e[1][1] if bnd_e[1][0] == vi else bnd_e[1][0]
                    vs = float(self.vertex_creases.get(vi, 0.0))
                    creased = 0.125 * V[n0] + 0.75 * V[vi] + 0.125 * V[n1]
                    w = min(1.0, max(0.0, vs))
                    new_orig_v[vi] = (1.0 - w) * creased + w * V[vi]
                else:
                    new_orig_v[vi] = V[vi]
                if vi in self.mirror_y0_vertices:
                    new_orig_v[vi][1] = 0.0
                continue

            # Smooth Catmull-Clark vertex rule (accounting for virtual mirror faces if vi on Y=0)
            if vi in self.mirror_y0_vertices:
                f_list = [face_pts[fi] for fi in inc_f]
                f_list += [np.array([fp[0], -fp[1], fp[2]]) for fp in f_list]
                mid_list = []
                for ek in inc_e:
                    nb = ek[1] if ek[0] == vi else ek[0]
                    mid = 0.5 * (V[vi] + V[nb])
                    mid_list.append(mid)
                    if not (ek[0] in self.mirror_y0_vertices and ek[1] in self.mirror_y0_vertices):
                        mid_list.append(np.array([mid[0], -mid[1], mid[2]]))
                n_val = len(f_list)
                F = np.mean(f_list, axis=0)
                R = np.mean(mid_list, axis=0)
                smooth_v = (F + 2.0 * R + (n_val - 3.0) * V[vi]) / n_val
                smooth_v[1] = 0.0
            else:
                n_val = len(inc_f)
                F = np.mean([face_pts[fi] for fi in inc_f], axis=0)
                R = np.mean([0.5 * (V[ek[0]] + V[ek[1]]) for ek in inc_e], axis=0)
                smooth_v = (F + 2.0 * R + (n_val - 3.0) * V[vi]) / n_val

            vs = float(self.vertex_creases.get(vi, 0.0))
            if vs > 0.0:
                w = min(1.0, max(0.0, vs))
                new_orig_v[vi] = (1.0 - w) * smooth_v + w * V[vi]
            elif len(sharp_e) >= 3:
                avg_s = float(np.mean([self.edge_creases[ek] for ek in sharp_e]))
                w = min(1.0, max(0.0, avg_s))
                new_orig_v[vi] = (1.0 - w) * smooth_v + w * V[vi]
            elif len(sharp_e) == 2:
                n0 = sharp_e[0][1] if sharp_e[0][0] == vi else sharp_e[0][0]
                n1 = sharp_e[1][1] if sharp_e[1][0] == vi else sharp_e[1][0]
                crease_v = 0.125 * V[n0] + 0.75 * V[vi] + 0.125 * V[n1]
                avg_s = 0.5 * (self.edge_creases[sharp_e[0]] + self.edge_creases[sharp_e[1]])
                w = min(1.0, max(0.0, avg_s))
                new_orig_v[vi] = (1.0 - w) * smooth_v + w * crease_v
            else:
                new_orig_v[vi] = smooth_v

            if vi in self.mirror_y0_vertices:
                new_orig_v[vi][1] = 0.0

        # 4. Assemble subdivided vertex array: [orig_v (n_v), face_pts (n_f), edge_pts (n_e)]
        all_v = np.vstack([new_orig_v, face_pts, edge_pts])
        f_off = n_v
        e_off = n_v + n_f

        new_quads: list[tuple[int, int, int, int]] = []
        new_e_creases: dict[tuple[int, int], float] = {}
        new_v_creases: dict[int, float] = {}
        new_mir: set[int] = set(self.mirror_y0_vertices)

        for vi, s in self.vertex_creases.items():
            if s > 1.0:
                new_v_creases[vi] = s - 1.0

        for ek, s in self.edge_creases.items():
            ei = edge_idx_map[ek]
            e_vid = e_off + ei
            if ek[0] in self.mirror_y0_vertices and ek[1] in self.mirror_y0_vertices:
                new_mir.add(e_vid)
            if s > 1.0:
                s_next = s - 1.0
                a, b = ek
                new_e_creases[(min(a, e_vid), max(a, e_vid))] = s_next
                new_e_creases[(min(b, e_vid), max(b, e_vid))] = s_next

        for ek in edge_list:
            if ek[0] in self.mirror_y0_vertices and ek[1] in self.mirror_y0_vertices:
                new_mir.add(e_off + edge_idx_map[ek])

        for fi, q in enumerate(self.quads):
            f_vid = f_off + fi
            ev = [e_off + edge_idx_map[(q[k], q[(k + 1) % 4]) if q[k] < q[(k + 1) % 4] else (q[(k + 1) % 4], q[k])] for k in range(4)]
            # 4 child quads preserving CCW orientation
            new_quads.append((q[0], ev[0], f_vid, ev[3]))
            new_quads.append((ev[0], q[1], ev[1], f_vid))
            new_quads.append((f_vid, ev[1], q[2], ev[2]))
            new_quads.append((ev[3], f_vid, ev[2], q[3]))

        return SubDCage(
            vertices=all_v,
            quads=new_quads,
            edge_creases=new_e_creases,
            vertex_creases=new_v_creases,
            mirror_y0_vertices=new_mir,
        )

    def subdivide(self, levels: int = 2) -> "SubDCage":
        cur = self
        for _ in range(max(0, int(levels))):
            cur = cur.subdivide_once()
        return cur


def eval_structured_subd_grid(
    ctrl_grid: Sequence[Sequence[Sequence[float]]],
    u_creases: dict[int, float] | None = None,
    v_creases: dict[int, float] | None = None,
    corner_sharpness: float = 2.0,
    mirror_u0_y0: bool = False,
    levels: int = 2,
) -> np.ndarray:
    """Subdivide a structured `(Nu, Nv, 3)` control cage using DeRose-Kass-Truong semi-sharp
    Catmull-Clark rules and return the exact structured `((Nu-1)*2^L + 1, (Nv-1)*2^L + 1, 3)`
    surface grid ready for single-patch Class-A NURBS fitting & flanged thickening!

    - `u_creases = {i_row: sharpness}` creates a continuous accelerated bone/tension line along `v`!
    - `v_creases = {j_col: sharpness}` creates a continuous accelerated bone/tension line along `u`!
    - `mirror_u0_y0 = True` locks row `u=0` onto `Y=0` with smooth horizontal tangent across centerline!
    """
    G = np.asarray(ctrl_grid, dtype=np.float64)
    if G.ndim != 3 or G.shape[2] != 3 or G.shape[0] < 2 or G.shape[1] < 2:
        raise ValueError(f"ctrl_grid must have shape (Nu>=2, Nv>=2, 3), got {G.shape}")

    u_cr = dict(u_creases or {})
    v_cr = dict(v_creases or {})

    for _ in range(max(0, int(levels))):
        Nu, Nv, _ = G.shape
        Nu2, Nv2 = 2 * Nu - 1, 2 * Nv - 1
        N = np.zeros((Nu2, Nv2, 3), dtype=np.float64)

        # 1. Face centers at odd-odd indices (2*i+1, 2*j+1)
        F = 0.25 * (G[:-1, :-1] + G[1:, :-1] + G[1:, 1:] + G[:-1, 1:])
        N[1::2, 1::2] = F

        # 2. Horizontal edges along v at (2*i, 2*j+1)
        for i in range(Nu):
            s = float(u_cr.get(i, 0.0))
            sharp = 0.5 * (G[i, :-1] + G[i, 1:])
            if i == 0:
                if mirror_u0_y0:
                    f_top = F[0]
                    f_mir = f_top.copy()
                    f_mir[:, 1] *= -1.0
                    smooth = 0.25 * (G[0, :-1] + G[0, 1:] + f_top + f_mir)
                    w = min(1.0, max(0.0, s))
                    pt = (1.0 - w) * smooth + w * sharp
                    pt[:, 1] = 0.0
                    N[0, 1::2] = pt
                else:
                    N[0, 1::2] = sharp
            elif i == Nu - 1:
                N[2 * i, 1::2] = sharp
            else:
                smooth = 0.25 * (G[i, :-1] + G[i, 1:] + F[i - 1] + F[i])
                w = min(1.0, max(0.0, s))
                N[2 * i, 1::2] = (1.0 - w) * smooth + w * sharp

        # 3. Vertical edges along u at (2*i+1, 2*j)
        for j in range(Nv):
            s = float(v_cr.get(j, 0.0))
            sharp = 0.5 * (G[:-1, j] + G[1:, j])
            if j == 0 or j == Nv - 1:
                N[1::2, 2 * j] = sharp
            else:
                smooth = 0.25 * (G[:-1, j] + G[1:, j] + F[:, j - 1] + F[:, j])
                w = min(1.0, max(0.0, s))
                N[1::2, 2 * j] = (1.0 - w) * smooth + w * sharp

        # 4. Original vertices at even-even indices (2*i, 2*j)
        for i in range(Nu):
            for j in range(Nv):
                is_u_bnd = (i == 0 and not mirror_u0_y0) or (i == Nu - 1)
                is_v_bnd = (j == 0) or (j == Nv - 1)
                if is_u_bnd and is_v_bnd:
                    # Corner vertex
                    w = min(1.0, max(0.0, corner_sharpness))
                    nb_u = G[i + (1 if i == 0 else -1), j]
                    nb_v = G[i, j + (1 if j == 0 else -1)]
                    sm_c = 0.5 * G[i, j] + 0.25 * (nb_u + nb_v)
                    N[2 * i, 2 * j] = (1.0 - w) * sm_c + w * G[i, j]
                elif is_u_bnd:
                    N[2 * i, 2 * j] = 0.125 * G[i, j - 1] + 0.75 * G[i, j] + 0.125 * G[i, j + 1]
                elif is_v_bnd:
                    if i == 0 and mirror_u0_y0:
                        nb = G[1, j]
                        nb_m = np.array([nb[0], -nb[1], nb[2]])
                        pt = 0.125 * nb_m + 0.75 * G[0, j] + 0.125 * nb
                        pt[1] = 0.0
                        N[0, 2 * j] = pt
                    else:
                        N[2 * i, 2 * j] = 0.125 * G[i - 1, j] + 0.75 * G[i, j] + 0.125 * G[i + 1, j]
                else:
                    # Interior (or on mirror centerline i=0)
                    if i == 0 and mirror_u0_y0:
                        f0, f1 = F[0, j - 1], F[0, j]
                        f0m = np.array([f0[0], -f0[1], f0[2]])
                        f1m = np.array([f1[0], -f1[1], f1[2]])
                        favg = 0.25 * (f0 + f1 + f0m + f1m)
                        m_up = 0.5 * (G[0, j] + G[1, j])
                        m_up_m = np.array([m_up[0], -m_up[1], m_up[2]])
                        m_l = 0.5 * (G[0, j] + G[0, j - 1])
                        m_r = 0.5 * (G[0, j] + G[0, j + 1])
                        ravg = 0.25 * (m_up + m_up_m + m_l + m_r)
                        sm = (favg + 2.0 * ravg + G[0, j]) / 4.0
                        sm[1] = 0.0
                    else:
                        favg = 0.25 * (F[i - 1, j - 1] + F[i - 1, j] + F[i, j - 1] + F[i, j])
                        ravg = 0.25 * (
                            0.5 * (G[i, j] + G[i - 1, j]) +
                            0.5 * (G[i, j] + G[i + 1, j]) +
                            0.5 * (G[i, j] + G[i, j - 1]) +
                            0.5 * (G[i, j] + G[i, j + 1])
                        )
                        sm = (favg + 2.0 * ravg + G[i, j]) / 4.0

                    su = float(u_cr.get(i, 0.0))
                    sv = float(v_cr.get(j, 0.0))
                    if su > 0.0 and sv > 0.0:
                        w = min(1.0, 0.5 * (su + sv))
                        pt = (1.0 - w) * sm + w * G[i, j]
                    elif su > 0.0:
                        cr = 0.125 * G[i, j - 1] + 0.75 * G[i, j] + 0.125 * G[i, j + 1]
                        w = min(1.0, su)
                        pt = (1.0 - w) * sm + w * cr
                    elif sv > 0.0:
                        if i == 0 and mirror_u0_y0:
                            nb = G[1, j]
                            nb_m = np.array([nb[0], -nb[1], nb[2]])
                            cr = 0.125 * nb_m + 0.75 * G[0, j] + 0.125 * nb
                        else:
                            cr = 0.125 * G[i - 1, j] + 0.75 * G[i, j] + 0.125 * G[i + 1, j]
                        w = min(1.0, sv)
                        pt = (1.0 - w) * sm + w * cr
                    else:
                        pt = sm

                    if i == 0 and mirror_u0_y0:
                        pt[1] = 0.0
                    N[2 * i, 2 * j] = pt

        G = N
        u_cr = {2 * k: v - 1.0 for k, v in u_cr.items() if v > 1.0}
        v_cr = {2 * k: v - 1.0 for k, v in v_cr.items() if v > 1.0}
        corner_sharpness = max(0.0, corner_sharpness - 1.0)

    return G


def _catmull_rom_resample(pts: np.ndarray, u_eval: np.ndarray) -> np.ndarray:
    """Smooth centripetal cubic spline interpolation of a 3D curve onto `u_eval` in [0, 1]."""
    from scipy.interpolate import CubicSpline

    P = np.asarray(pts, dtype=np.float64)
    diffs = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(np.maximum(diffs, 1e-6))])
    s /= s[-1]
    cs = CubicSpline(s, P, axis=0, bc_type="natural")
    return cs(np.clip(u_eval, 0.0, 1.0))


def gordon_surface_grid(
    u_profiles: Sequence[Sequence[Sequence[float]]],
    v_guides: Sequence[Sequence[Sequence[float]]],
    u_params: Sequence[float] | None = None,
    v_params: Sequence[float] | None = None,
    nu_out: int = 25,
    nv_out: int = 25,
) -> np.ndarray:
    """Transfinite Bidirectional Coons-Gordon 3D Curve-Network Surface:
        S(u, v) = S_u(u, v) + S_v(u, v) - S_uv(u, v)
    Given `M` cross-section curves `u_profiles[i](v)` at parameters `u_i` in [0, 1] and
    `N` longitudinal feature/guide curves `v_guides[j](u)` at parameters `v_j` in [0, 1]
    that intersect consistently (`u_profiles[i](v_j) ~= v_guides[j](u_i)`), returns a
    smooth doubly-curved `(nu_out, nv_out, 3)` Class-A surface grid!
    """
    from scipy.interpolate import CubicSpline

    M = len(u_profiles)
    N = len(v_guides)
    if M < 2 or N < 2:
        raise ValueError("Gordon surface requires >=2 u_profiles and >=2 v_guides.")

    up = np.linspace(0.0, 1.0, M) if u_params is None else np.asarray(u_params, dtype=np.float64)
    vp = np.linspace(0.0, 1.0, N) if v_params is None else np.asarray(v_params, dtype=np.float64)

    uu = np.linspace(0.0, 1.0, nu_out)
    vv = np.linspace(0.0, 1.0, nv_out)

    # Resample each u_profile onto `vv` -> shape (M, nv_out, 3), then spline along `u` -> S_u(uu, vv)
    prof_samples = np.stack([_catmull_rom_resample(np.asarray(c, dtype=np.float64), vv) for c in u_profiles], axis=0)
    Su = CubicSpline(up, prof_samples, axis=0, bc_type="natural")(uu)  # (nu_out, nv_out, 3)

    # Resample each v_guide onto `uu` -> shape (N, nu_out, 3), then spline along `v` -> S_v(uu, vv)
    guide_samples = np.stack([_catmull_rom_resample(np.asarray(g, dtype=np.float64), uu) for g in v_guides], axis=1)  # (nu_out, N, 3)
    Sv = CubicSpline(vp, guide_samples, axis=1, bc_type="natural")(vv)  # (nu_out, nv_out, 3)

    # Tensor-product intersection net P_ij = average of profile & guide at (u_i, v_j) for tolerance safety
    P_prof = np.stack([_catmull_rom_resample(np.asarray(c, dtype=np.float64), vp) for c in u_profiles], axis=0)      # (M, N, 3)
    P_guid = np.stack([_catmull_rom_resample(np.asarray(g, dtype=np.float64), up) for g in v_guides], axis=1)        # (M, N, 3)
    P_net = 0.5 * (P_prof + P_guid)
    Suv_tmp = CubicSpline(up, P_net, axis=0, bc_type="natural")(uu)     # (nu_out, N, 3)
    Suv = CubicSpline(vp, Suv_tmp, axis=1, bc_type="natural")(vv)       # (nu_out, nv_out, 3)

    return Su + Sv - Suv


def fit_class_a_bspline_surface(grid_3d: np.ndarray, deg_min: int = 3, deg_max: int = 5, tol: float = 0.08):
    """Fit a smooth C2 continuous OpenCASCADE `Geom_BSplineSurface` directly to a `(Nu, Nv, 3)` surface grid."""
    from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCP.GeomAbs import GeomAbs_C2
    from OCP.TColgp import TColgp_Array2OfPnt
    from OCP.gp import gp_Pnt

    G = np.asarray(grid_3d, dtype=np.float64)
    Nu, Nv, _ = G.shape
    arr = TColgp_Array2OfPnt(1, Nu, 1, Nv)
    for i in range(Nu):
        for j in range(Nv):
            p = G[i, j]
            arr.SetValue(i + 1, j + 1, gp_Pnt(float(p[0]), float(p[1]), float(p[2])))

    fitter = GeomAPI_PointsToBSplineSurface(arr, int(deg_min), int(deg_max), GeomAbs_C2, float(tol))
    if not fitter.IsDone():
        # Fallback to exact C2 interpolation
        fitter = GeomAPI_PointsToBSplineSurface(arr)
    return fitter.Surface()


def surface_curvature_stats(grid_3d: np.ndarray) -> dict:
    """Compute discrete differential-geometry Class-A quality metrics on a `(Nu, Nv, 3)` surface grid:
    - Unit normal smoothness (max adjacent normal jump in deg)
    - Mean & Gaussian curvature RMS (detects flat spots vs wavy ripples)
    """
    G = np.asarray(grid_3d, dtype=np.float64)
    du = np.gradient(G, axis=0)
    dv = np.gradient(G, axis=1)
    nrm = np.cross(du, dv)
    nlen = np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-9)
    N = nrm / nlen

    # Adjacent normal variation (Zebra highlight smoothness indicator)
    dot_u = np.clip(np.sum(N[:-1, :] * N[1:, :], axis=-1), -1.0, 1.0)
    dot_v = np.clip(np.sum(N[:, :-1] * N[:, 1:], axis=-1), -1.0, 1.0)
    ang_u = np.degrees(np.arccos(dot_u))
    ang_v = np.degrees(np.arccos(dot_v))

    # Second fundamental form estimate
    duu = np.gradient(du, axis=0)
    dvv = np.gradient(dv, axis=1)
    duv = np.gradient(du, axis=1)
    E = np.sum(du * du, axis=-1)
    F = np.sum(du * dv, axis=-1)
    Gv = np.sum(dv * dv, axis=-1)
    e = np.sum(duu * N, axis=-1)
    f = np.sum(duv * N, axis=-1)
    g = np.sum(dvv * N, axis=-1)
    denom = np.maximum(E * Gv - F * F, 1e-9)
    K = (e * g - f * f) / denom
    H = 0.5 * (e * Gv - 2.0 * f * F + g * E) / denom

    return {
        "grid_shape": [int(G.shape[0]), int(G.shape[1])],
        "mean_adj_normal_deg": round(float(0.5 * (np.mean(ang_u) + np.mean(ang_v))), 3),
        "p95_adj_normal_deg": round(float(max(np.percentile(ang_u, 95), np.percentile(ang_v, 95))), 3),
        "max_adj_normal_deg": round(float(max(np.max(ang_u), np.max(ang_v))), 3),
        "mean_curvature_rms_inv_m": round(float(np.sqrt(np.mean(H * H)) * 1000.0), 3),
        "gaussian_curvature_rms_inv_m2": round(float(np.sqrt(np.mean(np.abs(K))) * 1e6), 3),
    }
