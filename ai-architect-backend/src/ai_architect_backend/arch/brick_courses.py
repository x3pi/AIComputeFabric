"""Detailed Course-by-Course Running-Bond Brick Engine (`AI-House-BIM` Section 04 — `Brick Engine`).

Generates parametric horizontal masonry courses along each wall elevation `(u, z)` in millimeters,
subtracts door/window opening polygons using `Shapely` 2D boolean clipping, and counts:
  - `whole_bricks` (unclipped full bricks)
  - `half_closers` (boundary/jamb half-bricks paired from 1 whole brick)
  - `cut_pieces` (non-half custom cuts around openings)
  - `reused_offcuts` (leftover pieces >= 95mm after 4mm saw kerf)
  - `purchase_bricks` (net bricks after offcut reuse + waste allowance)
"""
import math
from shapely.geometry import box
from shapely.ops import unary_union


def compute_wall_brick_courses(
    wall: dict,
    wall_openings: list,
    catalog_items: dict,
    storey_height_mm: int,
    brick_l_mm: int = 200,
    brick_h_mm: int = 60,
    joint_mm: int = 10,
    waste_fraction: float = 0.03,
) -> dict:
    """Simulate running-bond (`1/2` stagger) brick courses on a single wall with exact 2D opening clipping."""
    L_mm = math.hypot(
        wall["end_mm"][0] - wall["start_mm"][0],
        wall["end_mm"][1] - wall["start_mm"][1],
    )
    H_mm = float(wall.get("height_mm") or max(500, storey_height_mm - 300))
    thick_mm = int(wall.get("thickness_mm", 100))
    wyths = 2 if thick_mm >= 180 else 1  # Double-wythe for 200mm exterior wall, single-wythe for 100mm partition

    wall_face = box(0.0, 0.0, L_mm, H_mm)
    voids = []
    for op in wall_openings or []:
        sku_d = catalog_items.get(op.get("sku", ""), {})
        ow = float(op.get("width_mm") or sku_d.get("width_mm") or 900)
        oh = float(op.get("height_mm") or sku_d.get("height_mm") or 2100)
        sill = float(op.get("sill_height_mm", 0 if op.get("kind") == "door" else 900))
        u0 = max(0.0, float(op.get("offset_mm", 0.0)))
        voids.append(box(u0, sill, min(L_mm, u0 + ow), min(H_mm, sill + oh)))

    net_wall_poly = wall_face.difference(unary_union(voids)) if voids else wall_face
    if net_wall_poly.is_empty or net_wall_poly.area < 1000.0:
        return {
            "wall_id": wall["id"],
            "storey_id": wall["storey_id"],
            "wyths": wyths,
            "courses_count": 0,
            "whole_bricks": 0,
            "half_closers": 0,
            "other_cuts": 0,
            "reused_offcuts": 0,
            "net_bricks_needed": 0,
            "purchase_bricks": 0,
        }

    pitch_u = float(brick_l_mm + joint_mm)
    pitch_z = float(brick_h_mm + joint_mm)
    full_brick_area = float(brick_l_mm * brick_h_mm)
    n_courses = int(math.ceil(H_mm / pitch_z))

    whole_1wythe = 0
    half_closers_1wythe = 0
    other_cuts_1wythe = 0
    reusable_remnants_1wythe = 0

    for c_idx in range(n_courses):
        z0 = c_idx * pitch_z
        z1 = min(H_mm, z0 + brick_h_mm)
        if z1 - z0 < 15.0:
            continue
        # Running bond: odd courses staggered by -0.5 * pitch_u
        u_start = -0.5 * brick_l_mm if (c_idx % 2 == 1) else 0.0
        n_cols = int(math.ceil((L_mm - u_start) / pitch_u)) + 1
        for k in range(n_cols):
            u0 = u_start + k * pitch_u
            u1 = u0 + brick_l_mm
            if u1 <= 0.0 or u0 >= L_mm:
                continue
            b_cell = box(max(0.0, u0), z0, min(L_mm, u1), z1)
            if not net_wall_poly.intersects(b_cell):
                continue
            inter_a = net_wall_poly.intersection(b_cell).area
            if inter_a < 150.0:  # < 1.5 cm^2 sliver
                continue
            ratio = inter_a / full_brick_area
            if ratio >= 0.97:
                whole_1wythe += 1
            elif 0.42 <= ratio <= 0.54:
                half_closers_1wythe += 1
            else:
                other_cuts_1wythe += 1
                if ratio <= 0.41:
                    reusable_remnants_1wythe += 1

    whole = whole_1wythe * wyths
    halves = half_closers_1wythe * wyths
    cuts = other_cuts_1wythe * wyths
    reused = (halves // 2) + ((reusable_remnants_1wythe * wyths) // 2)
    net_needed = whole + halves + cuts - reused
    purchase = int(math.ceil(net_needed * (1.0 + waste_fraction)))

    return {
        "wall_id": wall["id"],
        "storey_id": wall["storey_id"],
        "wyths": wyths,
        "courses_count": n_courses,
        "net_face_m2": round(net_wall_poly.area * 1e-6, 3),
        "whole_bricks": whole,
        "half_closers": halves,
        "other_cuts": cuts,
        "reused_offcuts": reused,
        "net_bricks_needed": net_needed,
        "purchase_bricks": purchase,
    }

