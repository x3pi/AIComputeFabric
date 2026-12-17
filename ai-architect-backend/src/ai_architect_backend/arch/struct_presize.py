"""Preliminary load-based structural sizing (architect's pre-sizing before the structural engineer's model).

Why: every auto-generated column was 200x300 and every Y-beam <= 450 deep whatever the building, so a
12-storey tower with 10.8 m spans was drawn, modelled and costed with members carrying a fraction of the
load. This module sizes the ASSUMED members with the standard Vietnamese preliminary formulas and writes a
transparent calculation log; gate `A8_structural_presize` re-checks the result independently.

Method (all values are ASSUMPTIONS for concept/basic design, recorded in `spec["structural_presize"]`):
- Column axial load  N = sum over supported floors (q_floor * A_trib) + q_roof * A_trib_top
- Column area        A = k * N / Rb        (k = 1.2 interior, 1.3 edge, 1.5 corner)
- Beam depth         h >= L / 12 (frame beam), width b >= max(200, 0.35 h)
- Slab thickness     t >= L_short / 35, >= 120 mm
- Foundation         pad B = sqrt(1.1 N / sigma); above 3.0 m or >= 9 storeys -> pile cap (pile load assumed)
Members whose `status` is not ASSUMED (engineer-entered) are never resized.
"""
import math

ASSUMED = "ASSUMED"

# Every number (loads, concrete grades, k, span ratios, soil, piles) comes from
# arch_libraries/norms_materials/engineering_presize_vn.json (+ company / spec["engineering_overrides"] layers).


def _S(spec: dict = None) -> dict:
    from .lib_store import load_engineering_rules
    return load_engineering_rules(None, spec)["structure"]


def _q_floor(S: dict, use: str) -> float:
    return float(S["q_floor_kN_m2_by_use"].get(use, S["q_floor_default_kN_m2"]))



def _ceil50(v: float) -> int:
    return int(math.ceil(float(v) / 50.0) * 50)


def _ceil10(v: float) -> int:
    return int(math.ceil(float(v) / 10.0) * 10)


def _user_struct_override(spec: dict = None) -> dict:
    ov = (spec or {}).get("engineering_overrides")
    st = ov.get("structure") if isinstance(ov, dict) else None
    return st if isinstance(st, dict) else {}


def concrete_rb_mpa(n_floors: int, S: dict = None, spec: dict = None) -> tuple:
    ov = _user_struct_override(spec)
    cg = str(ov.get("concrete_grade") or "").strip().upper()
    if cg == "M200":
        return "B15 (M200)", 8.5
    if cg == "M250":
        return "B20 (M250)", 11.5
    if cg == "M300":
        return "B22.5 (M300)", 13.0
    S = S or _S(spec)
    for max_f, grade, rb in S["concrete_by_max_floors"]:
        if n_floors <= max_f:
            return grade, float(rb)
    grade, rb = S["concrete_by_max_floors"][-1][1:]
    return grade, float(rb)


def _use_text(spec: dict) -> str:
    return " ".join(str(spec.get(k) or "") for k in ("typology_id", "building_type", "name")).lower()


def floor_use(spec: dict) -> str:
    """Occupancy class from the name/typology: the keyword table is DATA (structure.use_keywords in engineering_presize_vn.json,
    first class in structure.use_keywords_order that matches wins; add your own via engineering_overrides)."""
    S = _S(spec)
    txt = _use_text(spec)
    kw = S.get("use_keywords") or {}
    for use in S.get("use_keywords_order") or list(kw):
        if any(t in txt for t in kw.get(use, ())):
            return use
    return S.get("use_fallback", "residential")


def floor_use_matched(spec: dict) -> bool:
    """False when no keyword matched and floor_use() fell back — the report must say so."""
    S = _S(spec)
    txt = _use_text(spec)
    return any(t in txt for ts in (S.get("use_keywords") or {}).values() for t in ts)


def _occupied_storeys(spec: dict) -> list:
    st = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    return sorted(st, key=lambda s: float(s.get("elevation_mm", 0)))


def _footprint(spec: dict, sid: str) -> tuple:
    rects = [sl["rect_mm"] for sl in (spec.get("slabs") or []) if sl.get("storey_id") == sid and sl.get("rect_mm")]
    if not rects:
        rects = [sl["rect_mm"] for sl in (spec.get("slabs") or []) if sl.get("rect_mm")]
    if not rects:
        W, D = float(spec["site"]["width_mm"]), float(spec["site"]["depth_mm"])
        return 0.0, 0.0, W, D
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))


def _axis_vals(vals: list, tol: float = None) -> list:
    tol = tol if tol is not None else _S()["axis_merge_tol_mm"]
    out = []
    for v in sorted(vals):
        if not out or abs(v - out[-1]) > tol:
            out.append(v)
    return out


def _half_span(v: float, axis: list, lo: float, hi: float) -> float:
    """Tributary width around `v` on a grid line set: half the bay on each side, to the slab edge at the ends."""
    idx = min(range(len(axis)), key=lambda i: abs(axis[i] - v))
    left = (axis[idx] - axis[idx - 1]) / 2.0 if idx > 0 else max(0.0, axis[idx] - lo)
    right = (axis[idx + 1] - axis[idx]) / 2.0 if idx < len(axis) - 1 else max(0.0, hi - axis[idx])
    return left + right


def column_demands(spec: dict) -> dict:
    """Axial demand per column id: {id: {N_kN, A_trib_m2, k, position, floors_supported, Rb_MPa, A_req_mm2}}."""
    occ = _occupied_storeys(spec)
    n = len(occ)
    if not n:
        return {}
    S = _S(spec)
    grade, rb = concrete_rb_mpa(n, S, spec=spec)
    q_floor = _q_floor(S, floor_use(spec))
    cols = spec.get("columns") or []
    by_storey = {}
    for c in cols:
        by_storey.setdefault(c["storey_id"], []).append(c)

    trib = {}  # (storey_idx, xr, yr) -> (A_m2, position)
    for si, st in enumerate(occ):
        sc = by_storey.get(st["id"]) or []
        if not sc:
            continue
        x0, y0, x1, y1 = _footprint(spec, st["id"])
        xs = _axis_vals([c["center_mm"][0] for c in sc])
        ys = _axis_vals([c["center_mm"][1] for c in sc])
        band = _S(spec)["edge_band_mm"]
        for c in sc:
            cx, cy = c["center_mm"]
            a_m2 = _half_span(cx, xs, x0, x1) * _half_span(cy, ys, y0, y1) / 1e6
            edge_x = abs(cx - x0) < band or abs(cx - x1) < band
            edge_y = abs(cy - y0) < band or abs(cy - y1) < band
            pos = "corner" if (edge_x and edge_y) else ("edge" if (edge_x or edge_y) else "interior")
            trib[(si, round(cx, -2), round(cy, -2))] = (a_m2, pos)

    sid_idx = {st["id"]: i for i, st in enumerate(occ)}
    out = {}
    for c in cols:
        si = sid_idx.get(c["storey_id"])
        if si is None:
            continue
        key = (si, round(c["center_mm"][0], -2), round(c["center_mm"][1], -2))
        a_own, pos = trib.get(key, (0.0, "interior"))
        n_kn = 0.0
        for sj in range(si + 1, n):  # floor slabs carried above this storey
            a_j = trib.get((sj, key[1], key[2]), (a_own, pos))[0]
            n_kn += q_floor * a_j
        a_top = trib.get((n - 1, key[1], key[2]), (a_own, pos))[0]
        n_kn += float(S["q_roof_kN_m2"]) * a_top
        k = float(S["k_by_position"][pos])
        out[c["id"]] = {
            "N_kN": round(n_kn, 1), "A_trib_m2": round(a_own, 2), "position": pos, "k": k,
            "floors_supported": n - si, "concrete": grade, "Rb_MPa": rb,
            "A_req_mm2": int(k * n_kn * 1000.0 / rb),
        }
    return out


def _rect_of(cx: float, cy: float, bx: float, by: float) -> tuple:
    return cx - bx / 2.0, cy - by / 2.0, cx + bx / 2.0, cy + by / 2.0


def _overlaps(a: tuple, b: tuple, tol: float = 20.0) -> bool:
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def _keepouts(spec: dict, sid: str) -> list:
    """Stair flights and lift shafts a column must not intrude into."""
    out = []
    for s in spec.get("stairs") or []:
        if s.get("storey_id") == sid and s.get("rect_mm"):
            x, y, w, d = s["rect_mm"]
            out.append(("stair " + s["id"], (x, y, x + w, y + d)))
    for f in spec.get("fixtures") or []:
        if f.get("storey_id") == sid and "LIFT" in str(f.get("id", "")).upper() and f.get("rect_mm"):
            x, y, w, d = f["rect_mm"]
            out.append(("lift " + f["id"], (x, y, x + w, y + d)))
    return out


def _fit_column(cx, cy, area, pos, fp, keepouts, cur, S=None):
    """Choose (cx, cy, bx, by) with bx*by >= area, flush to the facade, avoiding stairs/lifts if possible."""
    x0, y0, x1, y1 = fp
    side = max(250, _ceil50(math.sqrt(area)))
    band = (S or _S())["edge_band_mm"]
    on_x_edge = abs(cx - x0) < band or abs(cx - x1) < band
    on_y_edge = abs(cy - y0) < band or abs(cy - y1) < band
    shapes = [(side, side)]
    for perp in (400, 450, 500, 600, 700, 800):
        par = _ceil50(area / perp)
        if perp < side and par / perp <= 3.0:
            if on_x_edge and not on_y_edge:
                shapes.append((perp, par))      # thin across the facade, long along it
            elif on_y_edge and not on_x_edge:
                shapes.append((par, perp))
            else:
                shapes.extend([(perp, par), (par, perp)])
    shapes.sort(key=lambda s: (max(s), s[0] * s[1]))
    best = None
    for bx, by in shapes:
        nx, ny = cx, cy
        if abs(cx - (x0 + cur[0] / 2.0)) < 80 or abs(cx - x0) < 400:
            nx = x0 + bx / 2.0
        elif abs(cx - (x1 - cur[0] / 2.0)) < 80 or abs(cx - x1) < 400:
            nx = x1 - bx / 2.0
        if abs(cy - (y0 + cur[1] / 2.0)) < 80 or abs(cy - y0) < 400:
            ny = y0 + by / 2.0
        elif abs(cy - (y1 - cur[1] / 2.0)) < 80 or abs(cy - y1) < 400:
            ny = y1 - by / 2.0
        # slide along the grid line (eccentric column) to clear a stair/lift if needed
        for dx, dy in ((0, 0), (0, -(by / 2 - 100)), (0, by / 2 - 100), (-(bx / 2 - 100), 0), (bx / 2 - 100, 0)):
            r = _rect_of(nx + dx, ny + dy, bx, by)
            if r[0] < x0 - 1 or r[2] > x1 + 1 or r[1] < y0 - 1 or r[3] > y1 + 1:
                continue
            hits = [name for name, kr in keepouts if _overlaps(r, kr)]
            if not hits:
                return (nx + dx, ny + dy, bx, by, [])
            if best is None:
                best = (nx + dx, ny + dy, bx, by, hits)
    return best or (cx, cy, side, side, ["no placement inside footprint"])


def presize_structure(spec: dict) -> dict:
    """Resize ASSUMED columns / beams / slabs / footings in place from loads; return the spec."""
    if spec.get("auto_structure") is False:
        return spec
    occ = _occupied_storeys(spec)
    n = len(occ)
    if not n or not spec.get("columns"):
        return spec
    grade, rb = concrete_rb_mpa(n, _S(spec), spec=spec)
    use = floor_use(spec)
    sid_idx = {st["id"]: i for i, st in enumerate(occ)}
    from .coordination import setback_columns_behind_openings
    setbacks = []
    for _it in range(5):  # resizing / setting back facade columns changes their tributary area: iterate
        dem = column_demands(spec)
        log_cols, issues, n_changed = _size_columns(spec, occ, sid_idx, dem)
        moved = setback_columns_behind_openings(spec)  # columns never run through glazing or doors
        setbacks.extend(moved)
        if n_changed == 0 and not moved:
            break
    dem = column_demands(spec)
    _presize_beams_slabs_footings(spec, occ, dem, use, log_cols, issues, grade, rb)
    spec["structural_presize"]["facade_setbacks"] = setbacks
    return spec


def _size_columns(spec, occ, sid_idx, dem):
    col_by_key = {}
    for c in spec["columns"]:
        col_by_key[(c["storey_id"], round(c["center_mm"][0], -2), round(c["center_mm"][1], -2))] = c
    col_by_id = {c["id"]: c for c in spec["columns"]}
    log_cols, issues, n_changed = [], [], 0
    band = max(1, int(_S(spec)["column_band_storeys"]))
    for c in spec["columns"]:
        d = dem.get(c["id"])
        si = sid_idx.get(c["storey_id"])
        if d is None or si is None or c.get("status", ASSUMED) != ASSUMED:
            continue
        # size changes in bands of `column_band_storeys`: use the demand of the lowest storey of the band
        band_sid = occ[(si // band) * band]["id"]
        # same grid position on the band's lowest storey: by id (COL-AUTO-F7-A1 -> COL-AUTO-F7.. F7 band), else by xy
        band_col = col_by_id.get(c["id"].replace(f"-{c['storey_id']}-", f"-{band_sid}-")) or \
            col_by_key.get((band_sid, round(c["center_mm"][0], -2), round(c["center_mm"][1], -2)))
        a_req = dem.get(band_col["id"], d)["A_req_mm2"] if band_col else d["A_req_mm2"]
        cur = [float(v) for v in c.get("size_mm") or [200, 300]]
        if cur[0] * cur[1] >= a_req and min(cur) >= 200:
            log_cols.append({"id": c["id"], **d, "size_mm": [int(cur[0]), int(cur[1])], "changed": False})
            continue
        fp = _footprint(spec, c["storey_id"])
        nx, ny, bx, by, hits = _fit_column(c["center_mm"][0], c["center_mm"][1], a_req, d["position"], fp, _keepouts(spec, c["storey_id"]), cur, S=_S(spec))
        c["center_mm"] = [int(round(nx)), int(round(ny))]
        c["size_mm"] = [int(bx), int(by)]
        c["presized"] = True
        n_changed += 1
        if hits:
            issues.append(f"[{c['storey_id']}] Cột {c['id']} {int(bx)}x{int(by)} chạm {', '.join(hits)}: cần dời lưới cột hoặc chuyển thành vách lõi")
        log_cols.append({"id": c["id"], **d, "A_req_band_mm2": a_req, "size_mm": [int(bx), int(by)], "changed": True})
    return log_cols, issues, n_changed


def _presize_beams_slabs_footings(spec, occ, dem, use, log_cols, issues, grade, rb):
    n = len(occ)
    S = _S(spec)
    log_beams = []
    for b in spec.get("beams") or []:
        if b.get("status", ASSUMED) != ASSUMED:
            continue
        L = math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1])
        h_req = max(int(S["beam_min_h_mm"]), _ceil50(L / float(S["beam_span_ratio"])))
        cur_b, cur_h = (b.get("size_mm") or [200, 300])[:2]
        if cur_h < h_req:
            b_req = max(int(cur_b), 200, _ceil50(0.35 * h_req))
            b["size_mm"] = [b_req, h_req]
            b["presized"] = True
            log_beams.append({"id": b["id"], "L_mm": int(L), "size_mm": b["size_mm"], "rule": f"h>=L/{S['beam_span_ratio']:g}, b>=0.35h"})

    log_slabs = []
    for sl in spec.get("slabs") or []:
        if sl.get("elevated") is False or str(sl.get("status", ASSUMED)).startswith("ENGINEER"):
            continue
        xs = _axis_vals([c["center_mm"][0] for c in spec["columns"] if c["storey_id"] == sl["storey_id"]])
        ys = _axis_vals([c["center_mm"][1] for c in spec["columns"] if c["storey_id"] == sl["storey_id"]])
        x_spans = [b - a for a, b in zip(xs, xs[1:])]
        y_spans = [b - a for a, b in zip(ys, ys[1:])]
        if not x_spans or not y_spans:
            continue
        # governing panel = the one with the largest short side
        ls = min(max(x_spans), max(y_spans))
        t_req = max(int(S["slab_min_mm"]), _ceil10(ls / float(S["slab_span_ratio"])))
        if int(sl.get("thickness_mm") or 120) < t_req:
            sl["thickness_mm"] = t_req
            log_slabs.append({"id": sl["id"], "L_short_mm": int(ls), "thickness_mm": t_req})

    log_fdn = []
    _size_foundations(spec, occ, dem, use, log_fdn)
    spec["structural_presize"] = _report(spec, use, grade, rb, log_cols, log_beams, log_slabs, log_fdn, issues)


def _size_foundations(spec, occ, dem, use, log_fdn):
    n = len(occ)
    S = _S(spec)
    g_sid = occ[0]["id"]
    W_lot = float(spec["site"]["width_mm"])
    D_lot = float(spec["site"]["depth_mm"])
    col_by_id = {c["id"]: c for c in spec["columns"]}
    todo = []
    for f in spec.get("footings") or []:
        if f.get("status", ASSUMED) != ASSUMED:
            continue
        cid = str(f.get("id", ""))[4:] if str(f.get("id", "")).startswith("FTG-") else None
        col = col_by_id.get(cid)
        if col is None or col["storey_id"] != g_sid:
            continue
        n_base = dem.get(col["id"], {}).get("N_kN", 0.0) + _q_floor(S, use) * dem.get(col["id"], {}).get("A_trib_m2", 0.0)
        todo.append((f, col, n_base))

    def _place(col, fw, fd):
        cx, cy = col["center_mm"]
        return [int(max(0, min(W_lot - fw, cx - fw / 2.0))), int(max(0, min(D_lot - fd, cy - fd / 2.0))), int(fw), int(fd)]

    # 1) try isolated pads
    ov = _user_struct_override(spec)
    soil_kpa = float(ov.get("soil_allowable_kPa") or S["soil_allowable_kPa"])
    pads = []
    for f, col, n_base in todo:
        b = max(int(S["pad_min_mm"]), _ceil50(math.sqrt(1.1 * n_base / soil_kpa) * 1000.0))
        pads.append(_place(col, b, b))
    # pads closer than 300 mm (or touching across a narrow lot) are not buildable as isolated footings
    hc = float(S["pad_clearance_mm"]) / 2.0
    pads_clash = any(_overlaps((a[0] - hc, a[1] - hc, a[0] + a[2] + hc, a[1] + a[3] + hc),
                               (b[0] - hc, b[1] - hc, b[0] + b[2] + hc, b[1] + b[3] + hc), tol=0.0)
                     for i, a in enumerate(pads) for b in pads[i + 1:])
    fd_override = str(ov.get("foundation_type") or "").strip().lower()
    tall = n >= int(S["piles_from_storeys"])
    use_piles = (fd_override == "coc") or (fd_override not in ("don", "bang") and (tall or pads_clash or any(p[2] > int(S["pad_max_mm"]) for p in pads)))
    pile_key = "bored_D500" if n >= int(S["bored_piles_from_storeys"]) else "pressed_250"
    pt = S["pile_types"][pile_key]
    for (f, col, n_base), pad in zip(todo, pads):
        if use_piles:
            n_p = max(2, int(math.ceil(1.1 * n_base / pt["working_load_kN"])))
            nc = int(math.ceil(math.sqrt(n_p)))
            nr = int(math.ceil(n_p / nc))
            fw = (nc - 1) * pt["spacing_mm"] + 2 * pt["edge_mm"]
            fd = (nr - 1) * pt["spacing_mm"] + 2 * pt["edge_mm"]
            fh = (1200 if n_p > 4 else 900) if pile_key == "bored_D500" else 600
            f["foundation_type"] = "pile_cap"
            f["piles"] = {"type": pile_key, "label": pt["label"], "count": n_p, "size_mm": pt["size_mm"],
                          "assumed_working_load_kN": pt["working_load_kN"], "status": "REQUIRES_GEOTECH_AND_PILE_TEST"}
            f["rect_mm"] = _place(col, fw, fd)
        elif fd_override == "bang":
            fw = max(900, pad[2])
            fd = max(1200, int(round(pad[2] * 1.35)))
            fh = max(550, _ceil50(fw / 2.5))
            f["foundation_type"] = "strip"
            f.pop("piles", None)
            f["rect_mm"] = _place(col, fw, fd)
        else:
            fw = fd = pad[2]
            fh = max(450, _ceil50(fw / 3.0))
            f["foundation_type"] = "pad"
            f.pop("piles", None)
            f["rect_mm"] = pad
        f["thickness_mm"] = int(fh)
        f["presized"] = True
        log_fdn.append({"id": f["id"], "N_base_kN": round(n_base, 1), "type": f["foundation_type"],
                        "size_mm": [int(f["rect_mm"][2]), int(f["rect_mm"][3]), int(fh)], "piles": f.get("piles"),
                        "reason": ("pads would overlap" if pads_clash else ("tall building" if tall else ("pad too large" if use_piles else "")))})


def _report(spec, use, grade, rb, log_cols, log_beams, log_slabs, log_fdn, issues):
    S = _S(spec)
    ov = _user_struct_override(spec)
    return {
        "method": f"Sơ bộ kết cấu theo tải (A = k·N/Rb; dầm h ≥ L/{S['beam_span_ratio']:g}; sàn t ≥ L/{S['slab_span_ratio']:g}) — giả định khái niệm, KS kết cấu phải tính lại",
        "assumptions": {
            "floor_use": use, "floor_use_matched": floor_use_matched(spec),
            "q_floor_kN_m2": _q_floor(S, use), "q_roof_kN_m2": S["q_roof_kN_m2"],
            "load_note": ("tải sàn kho là GIẢ ĐỊNH — tải hàng hóa thật do chủ đầu tư/KS kết cấu cung cấp" if use == "warehouse"
                          else ("không nhận ra loại công trình từ tên/kiểu — đang dùng mặc định nhà ở" if not floor_use_matched(spec) else "")),
            "concrete": grade, "Rb_MPa": rb, "steel_grade": str(ov.get("steel_grade") or "CB400-V"),
            "foundation_override": str(ov.get("foundation_type") or ""),
            "k": S["k_by_position"],
            "soil_allowable_kPa": float(ov.get("soil_allowable_kPa") or S["soil_allowable_kPa"]), "pile_types": S["pile_types"],
            "rules_source": "engineering_presize_vn.json",
            "status": "ASSUMED — cần hồ sơ địa chất, mô hình kết cấu & thẩm tra",
        },
        "columns": log_cols,
        "beams": log_beams,
        "slabs": log_slabs,
        "foundations": log_fdn,
        "issues": issues,
    }


def verify_structural_presize(spec: dict) -> dict:
    """Gate A8: independently re-derive column demand and check capacity, beam depth and placement."""
    errs = []
    occ = _occupied_storeys(spec)
    n_floors = len(occ)
    ov = _user_struct_override(spec)
    fd_ov = str(ov.get("foundation_type") or "").strip().lower()
    cg_ov = str(ov.get("concrete_grade") or "").strip().upper()
    if fd_ov == "don" and n_floors >= 3:
        errs.append(f"Móng đơn không an toàn cho công trình {n_floors} tầng (tải trọng lớn / nguy cơ lún lệch theo TCVN 9362); khuyến nghị chuyển sang Móng băng hoặc Móng cọc.")
    max_span = max(
        [math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1]) for b in (spec.get("beams") or [])]
        + [0.0]
    )
    if cg_ov == "M200" and (n_floors >= 3 or max_span >= 5500):
        errs.append(f"Bê tông M200 (B15) thấp hơn mức tối thiểu TCVN 5574:2018 (≥ M250/B20) cho nhà {n_floors} tầng hoặc nhịp {max_span/1000:.1f}m.")
    dem = column_demands(spec)
    for c in spec.get("columns") or []:
        if c.get("status", ASSUMED) not in (ASSUMED,):
            continue
        d = dem.get(c["id"])
        if not d:
            continue
        bx, by = (c.get("size_mm") or [0, 0])[:2]
        cap_kn = float(bx) * float(by) * d["Rb_MPa"] / d["k"] / 1000.0
        if cap_kn + 1e-6 < d["N_kN"]:
            errs.append(f"[{c['storey_id']}] Cột {c['id']} {bx}x{by}: N={d['N_kN']:.0f} kN > khả năng sơ bộ {cap_kn:.0f} kN ({d['concrete']}, k={d['k']})")
    GATE_BEAM_MIN_RATIO = float(_S(spec)["beam_gate_min_ratio"])  # gate is looser than the design ratio
    for b in spec.get("beams") or []:
        if b.get("status", ASSUMED) != ASSUMED:
            continue
        L = math.hypot(b["end_mm"][0] - b["start_mm"][0], b["end_mm"][1] - b["start_mm"][1])
        h = float((b.get("size_mm") or [0, 0])[1])
        if L > 0 and h < L / GATE_BEAM_MIN_RATIO - 1e-6:
            errs.append(f"[{b['storey_id']}] Dầm {b['id']} cao {h:.0f} < L/{GATE_BEAM_MIN_RATIO:.0f} = {L / GATE_BEAM_MIN_RATIO:.0f} mm (nhịp {L:.0f})")
    errs.extend((spec.get("structural_presize") or {}).get("issues") or [])
    n_cols = sum(1 for c in spec.get("columns") or [] if c["id"] in dem)
    return {
        "gate": "A8_structural_presize",
        "title": "Sơ bộ kết cấu theo tải: khả năng chịu lực cột, chiều cao dầm, vị trí cột (giả định khái niệm)",
        "ok": len(errs) == 0,
        "issues": errs[:60] + ([f"... và {len(errs) - 60} lỗi khác"] if len(errs) > 60 else []),
        "summary": (f"{n_cols} cột & {len(spec.get('beams') or [])} dầm đạt sơ bộ (k·N/Rb, h ≥ L/{GATE_BEAM_MIN_RATIO:.0f})" if not errs else f"{len(errs)} lỗi sơ bộ kết cấu"),
    }
