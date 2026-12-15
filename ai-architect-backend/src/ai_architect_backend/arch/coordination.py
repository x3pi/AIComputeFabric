"""Cross-discipline coordination (architecture <-> structure), the check a BIM coordinator runs before issue.

Found on the 12-storey tower: facade columns sat in the plane of the curtain wall / shopfront, i.e. columns
passing through glass (grid C column in the middle of window W1). Gate `C1_cross_discipline_coordination`
reports such clashes plus the clear height left under the deepest beam of each storey;
`setback_columns_behind_openings` is the automatic fix an architect makes: pull the facade column back
behind the glazing line so the facade runs in front of the structure.
"""
import math



def _C(spec: dict = None) -> dict:
    """Thresholds from engineering_presize_vn.json["coordination"] (+ company / spec["engineering_overrides"])."""
    from .lib_store import load_engineering_rules
    return load_engineering_rules(None, spec)["coordination"]


def _wall_axis(wall: dict):
    (x1, y1), (x2, y2) = wall["start_mm"], wall["end_mm"]
    L = math.hypot(x2 - x1, y2 - y1) or 1.0
    return x1, y1, (x2 - x1) / L, (y2 - y1) / L, L


def opening_rect(op: dict, wall: dict) -> tuple:
    """Axis-aligned footprint (x0, y0, x1, y1) of an opening through its host wall's thickness."""
    x1, y1, ux, uy, _L = _wall_axis(wall)
    t = float(wall.get("thickness_mm") or 200)
    off, w = float(op.get("offset_mm") or 0), float(op.get("width_mm") or 0)
    ax, ay = x1 + ux * off, y1 + uy * off
    bx, by = x1 + ux * (off + w), y1 + uy * (off + w)
    nx, ny = -uy * t / 2.0, ux * t / 2.0
    xs = [ax + nx, ax - nx, bx + nx, bx - nx]
    ys = [ay + ny, ay - ny, by + ny, by - ny]
    return min(xs), min(ys), max(xs), max(ys)


def column_rect(col: dict) -> tuple:
    cx, cy = col["center_mm"]
    bx, by = (col.get("size_mm") or [200, 300])[:2]
    return cx - bx / 2.0, cy - by / 2.0, cx + bx / 2.0, cy + by / 2.0


def _inter_area(a: tuple, b: tuple) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if (w > 0 and h > 0) else 0.0


def column_opening_clashes(spec: dict) -> list:
    walls = {w["id"]: w for w in spec.get("walls") or []}
    ops_by_storey = {}
    for op in spec.get("openings") or []:
        wall = walls.get(op.get("host_wall_id") or op.get("wall_id"))
        if wall is not None:
            ops_by_storey.setdefault(op["storey_id"], []).append((op, wall, opening_rect(op, wall)))
    out = []
    min_area = float(_C(spec)["clash_min_area_mm2"])  # ignore faces that only touch
    for col in spec.get("columns") or []:
        cr = column_rect(col)
        for op, wall, orc in ops_by_storey.get(col["storey_id"], []):
            a = _inter_area(cr, orc)
            if a >= min_area:
                out.append({"storey_id": col["storey_id"], "column": col["id"], "opening": op["id"], "wall": wall["id"], "area_mm2": round(a)})
    return out


def setback_columns_behind_openings(spec: dict) -> list:
    """Move ASSUMED columns that cut an opening inward, just behind the host wall, keeping their size."""
    walls = {w["id"]: w for w in spec.get("walls") or []}
    W, D = float(spec["site"]["width_mm"]), float(spec["site"]["depth_mm"])
    cols = {c["id"]: c for c in spec.get("columns") or []}
    moves = []
    for _ in range(3):
        clashes = column_opening_clashes(spec)
        if not clashes:
            break
        done = set()
        for cl in clashes:
            col = cols[cl["column"]]
            if cl["column"] in done or col.get("status", "ASSUMED") != "ASSUMED":
                continue
            wall = walls[cl["wall"]]
            x1, y1, ux, uy, _L = _wall_axis(wall)
            t = float(wall.get("thickness_mm") or 200)
            nx, ny = -uy, ux  # wall normal; point it to the building centre
            if (W / 2.0 - x1) * nx + (D / 2.0 - y1) * ny < 0:
                nx, ny = -nx, -ny
            cx, cy = col["center_mm"]
            bx, by = (col.get("size_mm") or [200, 300])[:2]
            half_n = abs(nx) * bx / 2.0 + abs(ny) * by / 2.0
            # distance from wall centre line to column centre along the inward normal
            d_now = (cx - x1) * nx + (cy - y1) * ny
            d_need = t / 2.0 + half_n + 10.0
            if d_now >= d_need:
                continue
            shift = d_need - d_now
            col["center_mm"] = [int(round(cx + nx * shift)), int(round(cy + ny * shift))]
            col["set_back_behind"] = cl["opening"]
            moves.append({"column": col["id"], "opening": cl["opening"], "shift_mm": int(round(shift))})
            done.add(cl["column"])
    return moves


def storey_clear_heights(spec: dict) -> list:
    """Clear height under the deepest beam and under the slab soffit, per occupied storey."""
    storeys = sorted([s for s in spec.get("storeys") or [] if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm", 0)))
    all_st = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm", 0)))
    slab_t = {}
    for sl in spec.get("slabs") or []:
        slab_t[sl["storey_id"]] = max(slab_t.get(sl["storey_id"], 0), int(sl.get("thickness_mm") or 120))
    beams_by = {}
    for b in spec.get("beams") or []:
        beams_by.setdefault(b["storey_id"], []).append(int((b.get("size_mm") or [200, 300])[1]))
    out = []
    for st in storeys:
        idx = all_st.index(st)
        above = all_st[idx + 1]["id"] if idx + 1 < len(all_st) else None
        t_above = slab_t.get(above, 120) if above else 120
        h = int(st.get("height_mm") or 3300)
        deepest = max(beams_by.get(st["id"], [0]) or [0])
        out.append({"storey_id": st["id"], "storey_height_mm": h, "slab_above_mm": t_above,
                    "deepest_beam_mm": deepest, "clear_under_beam_mm": h - max(t_above, deepest)})
    return out


def verify_coordination(spec: dict, rules: dict = None) -> dict:
    min_clear = int(_C(spec)["min_clear_under_beam_mm"])
    errs = []
    for cl in column_opening_clashes(spec):
        errs.append(f"[{cl['storey_id']}] Cột {cl['column']} cắt vào ô cửa {cl['opening']} ({cl['area_mm2']/1e4:.0f} dm²): cột xuyên kính/cửa")
    heights = storey_clear_heights(spec)
    for h in heights:
        if h["deepest_beam_mm"] and h["clear_under_beam_mm"] < min_clear:
            errs.append(f"[{h['storey_id']}] Thông thủy dưới dầm {h['clear_under_beam_mm']} mm < {min_clear} mm (tầng cao {h['storey_height_mm']}, dầm {h['deepest_beam_mm']})")
    worst = min((h["clear_under_beam_mm"] for h in heights if h["deepest_beam_mm"]), default=None)
    return {
        "gate": "C1_cross_discipline_coordination",
        "title": "Phối hợp Kiến trúc ↔ Kết cấu: cột không cắt cửa/kính, thông thủy dưới dầm",
        "ok": not errs,
        "issues": errs[:60] + ([f"... và {len(errs) - 60} lỗi khác"] if len(errs) > 60 else []),
        "summary": (f"0 va chạm cột–cửa; thông thủy dưới dầm nhỏ nhất {worst} mm (≥ {min_clear})" if not errs else f"{len(errs)} lỗi phối hợp"),
    }
