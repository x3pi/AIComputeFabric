"""Sheet PC-01: preliminary escape diagram per storey — exits, stairs, and the straight-line distance from each room to its nearest exit.

Straight-line distance is a LOWER bound of the walking distance; it is a screening aid for the fire engineer, not a compliance result. The permitted
distance is not invented here: it is read from engineering_presize_vn.json › life_safety › egress_straight_line_max_m, which ships empty until the
fire engineer fills it from the regulation. With no limit the sheet says so and marks nothing "đạt" or "không đạt".
"""
import math
import os

from .elevations_2d import SIDES, _fmt_elev, _prim_line, _prim_poly, _prim_text, _bounds, classify_openings, _wall_poly, to_svg, to_pdf

SKIP_KINDS = ("void", "courtyard", "balcony", "stair_hall", "wc", "corridor")


def _limit_m(spec):
    try:
        from .lib_store import load_engineering_rules
        v = (load_engineering_rules(None, spec).get("life_safety") or {}).get("egress_straight_line_max_m")
        return float(v) if v not in (None, "") else None
    except (ImportError, OSError, ValueError, TypeError):
        return None


def egress_scene(spec, sid, limit_m=None, cls=None) -> dict:
    storeys = sorted(spec.get("storeys") or [], key=lambda s: s["elevation_mm"])
    ids = [s["id"] for s in storeys]
    st = next(s for s in storeys if s["id"] == sid)
    first = ids[0] == sid
    prev = ids[ids.index(sid) - 1] if not first else None
    cls = cls if cls is not None else classify_openings(spec)
    prims = []
    for w in spec.get("walls") or []:
        if w.get("storey_id") == sid:
            prims.append(_prim_poly(_wall_poly(w), "A-WALL", "#374151", "#111827", 6.0))
    exits = []
    if first:
        walls = {w["id"]: w for w in (spec.get("walls") or [])}
        for op in spec.get("openings") or []:
            if op.get("storey_id") != sid or op.get("kind") != "door" or cls.get(op["id"]) not in SIDES:
                continue
            w = walls.get(op["host_wall_id"])
            if not w:
                continue
            (x0, y0), (x1, y1) = w["start_mm"], w["end_mm"]
            L = math.hypot(x1 - x0, y1 - y0)
            m = (float(op["offset_mm"]) + float(op["width_mm"]) / 2.0) / L
            exits.append(("cửa ra " + op["id"], (x0 + (x1 - x0) * m, y0 + (y1 - y0) * m)))
    for stn in spec.get("stairs") or []:
        if stn.get("storey_id") in (sid, prev):
            x, y, w, h = stn["rect_mm"]
            prims.append(_prim_poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], "A-STRS", "#FDE68A", "#B45309", 10.0))
            exits.append(("thang " + str(stn.get("id", "")), (x + w / 2, y + h / 2)))
    worst = None
    rows = []
    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or sp.get("kind") in SKIP_KINDS:
            continue
        x, y, w, h = sp["rect_mm"]
        c = (x + w / 2, y + h / 2)
        prims.append(_prim_poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], "A-ROOM", None, "#9CA3AF", 4.0, dash=True))
        prims.append(_prim_text((c[0], c[1] + 120), str(sp.get("name") or sp["id"])[:26], 200.0, "m", "A-TEXT", False, "#374151"))
        if not exits:
            continue
        nm, p = min(exits, key=lambda e: math.hypot(e[1][0] - c[0], e[1][1] - c[1]))
        d = math.hypot(p[0] - c[0], p[1] - c[1]) / 1000.0
        over = None if limit_m is None else d > limit_m
        prims.append(_prim_line(c, p, "A-ESC", "#DC2626" if over else "#16A34A" if over is False else "#2563EB", 14.0, True))
        prims.append(_prim_text((c[0], c[1] - 260), "%.1f m" % d, 220.0, "m", "A-ESC", True, "#DC2626" if over else "#111827"))
        rows.append({"space": sp["id"], "to": nm, "straight_m": round(d, 1), "over_limit": over})
        if worst is None or d > worst["straight_m"]:
            worst = rows[-1]
    for nm, p in exits:
        prims.append(_prim_poly([(p[0] - 250, p[1] - 250), (p[0] + 250, p[1] - 250), (p[0] + 250, p[1] + 250), (p[0] - 250, p[1] + 250)], "A-ESC", "#16A34A", "#14532D", 8.0))
    b = _bounds(prims) if prims else (0, 0, 1, 1)
    msg = "ngưỡng khoảng cách thoát nạn chưa được KS PCCC nhập: chưa kết luận đạt/không đạt" if limit_m is None else "ngưỡng %.0f m (đường chim bay)" % limit_m
    prims.append(_prim_text(((b[0] + b[2]) / 2, b[1] - 700), "%s (%s) — %s" % (st.get("name", sid)[:30], _fmt_elev(st["elevation_mm"]), msg), 260.0, "m", "A-TITL", True))
    return {"title": "THOÁT NẠN " + sid, "prims": prims, "bounds": _bounds(prims), "storey": sid, "rows": rows, "worst": worst, "exits": [e[0] for e in exits]}


def generate_egress_sheet(spec, out_dir) -> dict:
    import json
    os.makedirs(out_dir, exist_ok=True)
    storeys = [s["id"] for s in sorted(spec.get("storeys") or [], key=lambda s: s["elevation_mm"])]
    lim = _limit_m(spec)
    cls = classify_openings(spec)
    scenes = [egress_scene(spec, sid, lim, cls) for sid in storeys]
    scenes = [s for s in scenes if s["rows"]]          # a storey with no occupied room (roof) has no escape diagram
    files = []
    if scenes:
        try:
            files.append(to_pdf(scenes, os.path.join(out_dir, "PC01_So_Do_Thoat_Nan_So_Bo.pdf"), "SƠ ĐỒ THOÁT NẠN SƠ BỘ\n(chim bay, cận dưới)", "PC-01", spec,
                                min(3, max(1, len(scenes))), "Khoảng cách chim bay ≤ đường đi thực"))
        except ImportError:
            pass
        for sc in scenes:
            p = os.path.join(out_dir, "PC01_Thoat_Nan_%s.svg" % sc["storey"])
            open(p, "w", encoding="utf-8").write(to_svg(sc))
            files.append(p)
    rep = {"limit_m": lim, "limit_source": "engineering_presize_vn.json › life_safety › egress_straight_line_max_m" if lim is not None else "chưa có",
           "storeys": [{"storey": s["storey"], "exits": s["exits"], "worst": s["worst"], "rooms": s["rows"]} for s in scenes],
           "conclusion": "chua_ket_luan" if lim is None else ("co_phong_vuot" if any(r["over_limit"] for s in scenes for r in s["rows"]) else "khong_phong_nao_vuot_nguong_chim_bay")}
    with open(os.path.join(out_dir, "egress_check.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    return {"files": files, "report": rep}
