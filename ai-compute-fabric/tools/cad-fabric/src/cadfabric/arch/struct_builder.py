"""Auto-Structural Framing Synthesizer (`P3` — TCVN 5574 Preliminary Sizing & OpenBIM Framing).

Synthesizes missing reinforced-concrete `columns`, longitudinal & transverse `beams` (avoiding
stair/skylight slab voids), and shallow `footings` directly from `DesignSpec` grid axes,
annotating preliminary `status='ASSUMED'` while preserving strict `Null != 0` rebar/geotech gates.
"""
import math
from .spec_schema import deterministic_ifc_guid


def _round_50(val_mm: float) -> int:
    return int(math.ceil(float(val_mm) / 50.0) * 50)


def _seg_crosses_void(x1: float, y1: float, x2: float, y2: float, voids: list) -> bool:
    mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    for vx, vy, vw, vd in voids:
        if (vx + 80) < mx < (vx + vw - 80) and (vy + 80) < my < (vy + vd - 80):
            return True
    return False


def ensure_structural_framing(spec: dict) -> dict:
    """Populate/complete `columns`, `beams` (X & Y grid framing), and `footings` on `spec` in place."""
    if spec.get("auto_structure") is False:
        return spec

    pid = spec.get("project_id", "ARCH-001")
    grids = spec.get("grids") or {}
    x_axes = sorted(grids.get("x_axes") or [], key=lambda g: float(g["coord_mm"]))
    y_axes = sorted(grids.get("y_axes") or [], key=lambda g: float(g["coord_mm"]))
    storeys = spec.get("storeys") or []
    if len(x_axes) < 2 or len(y_axes) < 2 or not storeys:
        return spec

    slabs_by_storey = {}
    for sl in spec.get("slabs") or []:
        slabs_by_storey.setdefault(sl["storey_id"], []).append(sl)

    non_roof = [st for st in storeys if not st.get("is_roof")]
    n_floors = len(non_roof)

    existing_cols = list(spec.get("columns") or [])
    col_coords = {(c["storey_id"], round(c["center_mm"][0], -1), round(c["center_mm"][1], -1)) for c in existing_cols}
    # Also match by id: load-based presizing moves facade columns flush to the face, so on the next load the
    # grid coordinate no longer matches and a duplicate COL-AUTO-* (double-charged in the BOQ) was added.
    col_ids = {c["id"] for c in existing_cols}

    existing_beams = list(spec.get("beams") or [])
    beam_keys = set()
    beam_ids = {bm["id"] for bm in existing_beams}
    for bm in existing_beams:
        p1 = (round(bm["start_mm"][0], -1), round(bm["start_mm"][1], -1))
        p2 = (round(bm["end_mm"][0], -1), round(bm["end_mm"][1], -1))
        beam_keys.add((bm["storey_id"], min(p1, p2), max(p1, p2)))

    for idx_s, st in enumerate(non_roof):
        sid = st["id"]
        st_slabs = slabs_by_storey.get(sid) or slabs_by_storey.get("F1") or []
        if st_slabs:
            max_y = max(sl["rect_mm"][1] + sl["rect_mm"][3] for sl in st_slabs)
            min_y = min(sl["rect_mm"][1] for sl in st_slabs)
        else:
            min_y, max_y = 0, int(spec["site"]["depth_mm"])

        # Preliminary column depth tapers slightly on upper storeys (TCVN 5574 residential practice)
        col_h = 350 if (n_floors >= 4 and idx_s < 2) else 300
        col_b = 200

        active_ys = [ya for ya in y_axes if (min_y - 250) <= float(ya["coord_mm"]) <= (max_y + 250)]
        for xa in x_axes:
            xc = int(xa["coord_mm"])
            # Keep column flush inside 200mm boundary walls
            W = int(spec["site"]["width_mm"])
            xc_eff = max(100, min(W - 100, xc))
            for ya in active_ys:
                yc = int(ya["coord_mm"])
                ckey = (sid, round(xc_eff, -1), round(yc, -1))
                if ckey not in col_coords and f"COL-AUTO-{sid}-{xa['label']}{ya['label']}" not in col_ids:
                    cid = f"COL-AUTO-{sid}-{xa['label']}{ya['label']}"
                    existing_cols.append({
                        "id": cid,
                        "storey_id": sid,
                        "center_mm": [xc_eff, yc],
                        "size_mm": [col_b, col_h],
                        "status": "ASSUMED",
                        "ifc_guid": deterministic_ifc_guid(pid, f"COL:{cid}"),
                    })
                    col_coords.add(ckey)

        # Ceiling slab voids on storey above (to avoid placing interior beams across stairwells/voids)
        next_sid = storeys[idx_s + 1]["id"] if (idx_s + 1) < len(storeys) else sid
        voids = []
        for sl in slabs_by_storey.get(next_sid) or []:
            voids.extend(sl.get("void_rects_mm") or [])

        # Transverse beams along X between grid lines
        for ya in active_ys:
            yc = int(ya["coord_mm"])
            for i in range(len(x_axes) - 1):
                x1 = max(100, int(x_axes[i]["coord_mm"]))
                x2 = min(int(spec["site"]["width_mm"]) - 100, int(x_axes[i + 1]["coord_mm"]))
                span = abs(x2 - x1)
                if span < 800 or _seg_crosses_void(x1, yc, x2, yc, voids):
                    continue
                p1, p2 = (round(x1, -1), round(yc, -1)), (round(x2, -1), round(yc, -1))
                bkey = (sid, min(p1, p2), max(p1, p2))
                bid = f"BMX-AUTO-{sid}-{ya['label']}-{x_axes[i]['label']}{x_axes[i+1]['label']}"
                if bkey not in beam_keys and bid not in beam_ids:
                    bh = _round_50(max(300.0, span / 12.0))
                    existing_beams.append({
                        "id": bid,
                        "storey_id": sid,
                        "start_mm": [x1, yc],
                        "end_mm": [x2, yc],
                        "size_mm": [200, bh],
                        "status": "ASSUMED",
                        "ifc_guid": deterministic_ifc_guid(pid, f"BEAM:{bid}"),
                    })
                    beam_keys.add(bkey)

        # Longitudinal tie/frame beams along Y between grid lines
        for xa in x_axes:
            xc = max(100, min(int(spec["site"]["width_mm"]) - 100, int(xa["coord_mm"])))
            for j in range(len(active_ys) - 1):
                y1 = int(active_ys[j]["coord_mm"])
                y2 = int(active_ys[j + 1]["coord_mm"])
                span = abs(y2 - y1)
                if span < 800 or _seg_crosses_void(xc, y1, xc, y2, voids):
                    continue
                p1, p2 = (round(xc, -1), round(y1, -1)), (round(xc, -1), round(y2, -1))
                bkey = (sid, min(p1, p2), max(p1, p2))
                bid = f"BMY-AUTO-{sid}-{xa['label']}-{active_ys[j]['label']}{active_ys[j+1]['label']}"
                if bkey not in beam_keys and bid not in beam_ids:
                    bh = _round_50(max(300.0, min(450.0, span / 14.0)))
                    existing_beams.append({
                        "id": bid,
                        "storey_id": sid,
                        "start_mm": [xc, y1],
                        "end_mm": [xc, y2],
                        "size_mm": [200, bh],
                        "status": "ASSUMED",
                        "ifc_guid": deterministic_ifc_guid(pid, f"BEAM:{bid}"),
                    })
                    beam_keys.add(bkey)

    # Shallow eccentric/pad footings under ground-storey columns (`F1`)
    footings = list(spec.get("footings") or [])
    if not footings and non_roof:
        g_sid = non_roof[0]["id"]
        W_lot = int(spec["site"]["width_mm"])
        for col in existing_cols:
            if col["storey_id"] != g_sid:
                continue
            cx, cy = col["center_mm"]
            fw, fd, fh = 1100, 1200, 450
            # Keep eccentric boundary footings strictly inside party-wall property lines [0, W_lot]
            fx = max(0, min(W_lot - fw, int(cx - 0.5 * fw)))
            fy = max(0, int(cy - 0.5 * fd))
            fid = f"FTG-{col['id']}"
            footings.append({
                "id": fid,
                "storey_id": g_sid,
                "rect_mm": [fx, fy, fw, fd],
                "thickness_mm": fh,
                "top_z_mm": -350,
                "status": "ASSUMED",
                "ifc_guid": deterministic_ifc_guid(pid, f"FOOTING:{fid}"),
            })

    spec["columns"] = existing_cols
    spec["beams"] = existing_beams
    spec["footings"] = footings
    return spec
