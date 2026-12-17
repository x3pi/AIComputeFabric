"""Fast standalone layered GLB 2.0 generator & node classifier for AI Architect (Phương án B).

- Generates `<rev>/ai_architect/building_standalone.glb` in < 250ms without launching Blender.
- Enforces `CF_STOREY_<storeyId>__CF_PART_<partId>__<elemId>` node naming for:
  - 9-part click/material editing (`walls`, `facade`, `roof`, `mainDoor`, `windows`, `balcony`, `railing`, `gateFence`, `garden`)
  - Stage 05 exploded storeys, hide roof, hide walls, toggle individual floors
  - Stage 09 BOQ 3D highlighting
- Strictly obeys Guardrail #2 (standalone_mode: NO neighbor buildings or street/asphalt blocks)
  and Guardrail #3 (wall height inherits `storey.height_mm` cleanly with zero inter-storey gaps).
"""
import json
import math
import os
import re
import struct
from typing import Any

PART_IDS = (
    "walls",
    "facade",
    "roof",
    "mainDoor",
    "windows",
    "balcony",
    "railing",
    "gateFence",
    "garden",
)

_STOREY_RE = re.compile(r"(?:^|[_-])(F\d{1,2}|ROOF|RF|B\d)(?:$|[_-])", re.I)


def _hex_to_rgba(hex_str: str, alpha: float = 1.0) -> list[float]:
    s = str(hex_str or "#EAE4D8").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return [0.92, 0.90, 0.85, float(alpha)]
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        # Convert sRGB to linear for glTF baseColorFactor
        lin = [pow(c, 2.2) for c in (r, g, b)]
        return [round(lin[0], 4), round(lin[1], 4), round(lin[2], 4), round(float(alpha), 4)]
    except ValueError:
        return [0.92, 0.90, 0.85, float(alpha)]


def classify_cf_node(
    name: str,
    mat_name: str = "",
    z_min_m: float = 0.0,
    z_max_m: float = 0.0,
    storeys: list | None = None,
) -> tuple[str, str]:
    """Classify a Blender/spec object into `(storeyId, partId)` for `CF_STOREY_<id>__CF_PART_<partId>`."""
    u = f"{name} {mat_name}".upper()

    # 1. Storey detection
    storey_id = ""
    m = _STOREY_RE.search(str(name or ""))
    if m:
        tok = m.group(1).upper()
        storey_id = "ROOF" if tok in ("ROOF", "RF") else tok
    elif "ROOF" in u or "PERGOLA" in u or "CROWN" in u or "PARAPET" in u:
        storey_id = "ROOF"
    elif storeys:
        z_mid_mm = ((z_min_m + z_max_m) * 0.5) * 1000.0
        for st in storeys:
            z0 = float(st.get("elevation_mm") or 0)
            z1 = z0 + float(st.get("height_mm") or 3400)
            if z0 - 150 <= z_mid_mm <= z1 + 150:
                storey_id = "ROOF" if st.get("is_roof") else str(st.get("id") or "F1")
                break
        if not storey_id:
            non_roof = [s for s in storeys if not s.get("is_roof")]
            storey_id = str((non_roof[0] if non_roof else storeys[0]).get("id") or "F1")
    else:
        storey_id = "F1"

    # 2. Part detection
    if any(k in u for k in ("GATE", "FENCE", "LS-GATE", "LS-FENCE")):
        part_id = "gateFence"
    elif any(k in u for k in ("TREE", "LEAF", "FROND", "PLANT", "GARDEN", "PLANTER", "HEDGE", "YARD", "KOI", "LAWN", "LS-TREES", "FOLIAGE")):
        part_id = "garden"
    elif any(k in u for k in ("RAIL", "BALUSTER", "HANDRAIL")):
        part_id = "railing"
    elif any(k in u for k in ("BALC", "LOGGIA", "TERRACE")):
        part_id = "balcony"
    elif any(k in u for k in ("MAIN_DOOR", "DOOR-MAIN", "ENTRANCE", "SHOPFRONT")) or ("DOOR" in u and storey_id == "F1" and "WC" not in u):
        part_id = "mainDoor"
    elif any(k in u for k in ("WIN", "GLAZ", "GLASS", "SKYLIGHT", "CURTAIN")):
        part_id = "windows"
    elif any(k in u for k in ("ROOF", "PERGOLA", "CROWN", "EAVE", "SLAB-ROOF")):
        part_id = "roof"
        storey_id = "ROOF"
    elif any(k in u for k in ("FAC_", "FACADE", "LOUVER", "PILASTER", "SPANDREL", "SIGN", "CANOPY", "WOOD", "SOFFIT")):
        part_id = "facade"
    elif any(k in u for k in ("WALL", "WALLS", "W-F", "W_F")):
        part_id = "walls"
    elif any(k in u for k in ("SLAB", "PLINTH")):
        part_id = "roof" if storey_id == "ROOF" else "walls"
    elif any(k in u for k in ("DOOR",)):
        part_id = "mainDoor"
    else:
        part_id = "facade"

    return storey_id, part_id


def _append_box_yup(
    verts: list[tuple[float, float, float]],
    norms: list[tuple[float, float, float]],
    indices: list[int],
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
) -> None:
    """Append an axis-aligned CAD box `(x, y, z)` in meters converted to glTF Y-up `(x, z, -y)`."""
    xa, xb = min(x0, x1), max(x0, x1)
    ya, yb = min(y0, y1), max(y0, y1)
    za, zb = min(z0, z1), max(z0, z1)
    if (xb - xa) < 1e-4 or (yb - ya) < 1e-4 or (zb - za) < 1e-4:
        return

    # Map CAD Z-up [xa..xb, ya..yb, za..zb] -> glTF Y-up [xa..xb, za..zb, -yb..-ya]
    gx0, gx1 = xa, xb
    gy0, gy1 = za, zb
    gz0, gz1 = -yb, -ya

    faces = [
        # +Y (top)
        ((0.0, 1.0, 0.0), [(gx0, gy1, gz1), (gx1, gy1, gz1), (gx1, gy1, gz0), (gx0, gy1, gz0)]),
        # -Y (bottom)
        ((0.0, -1.0, 0.0), [(gx0, gy0, gz0), (gx1, gy0, gz0), (gx1, gy0, gz1), (gx0, gy0, gz1)]),
        # +Z (front street face, CAD y=0)
        ((0.0, 0.0, 1.0), [(gx0, gy0, gz1), (gx1, gy0, gz1), (gx1, gy1, gz1), (gx0, gy1, gz1)]),
        # -Z (rear face)
        ((0.0, 0.0, -1.0), [(gx1, gy0, gz0), (gx0, gy0, gz0), (gx0, gy1, gz0), (gx1, gy1, gz0)]),
        # +X (right)
        ((1.0, 0.0, 0.0), [(gx1, gy0, gz1), (gx1, gy0, gz0), (gx1, gy1, gz0), (gx1, gy1, gz1)]),
        # -X (left)
        ((-1.0, 0.0, 0.0), [(gx0, gy0, gz0), (gx0, gy0, gz1), (gx0, gy1, gz1), (gx0, gy1, gz0)]),
    ]
    for n, quad in faces:
        base = len(verts)
        verts.extend(quad)
        norms.extend([n, n, n, n])
        indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])


def _append_tri_yup(
    verts: list[tuple[float, float, float]],
    norms: list[tuple[float, float, float]],
    indices: list[int],
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
) -> None:
    """Append a single CAD Z-up triangle converted to glTF Y-up `(x, z, -y)` with outward normal."""
    a = (float(p0[0]), float(p0[2]), -float(p0[1]))
    b = (float(p1[0]), float(p1[2]), -float(p1[1]))
    c = (float(p2[0]), float(p2[2]), -float(p2[1]))
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag < 1e-8:
        return
    n = (nx / mag, ny / mag, nz / mag)
    base = len(verts)
    verts.extend([a, b, c])
    norms.extend([n, n, n])
    indices.extend([base, base + 1, base + 2])


def _oriented_box_tris(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    rot_x_deg: float = 0.0,
    rot_y_deg: float = 0.0,
    rot_z_deg: float = 0.0,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Generate 12 outward triangles for an oriented CAD Z-up prism centered at `(cx, cy, cz)` in meters."""
    hx, hy, hz = max(1e-3, sx * 0.5), max(1e-3, sy * 0.5), max(1e-3, sz * 0.5)
    corners = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
    ]
    rx, ry, rz = math.radians(rot_x_deg), math.radians(rot_y_deg), math.radians(rot_z_deg)
    cx_r, sx_r = math.cos(rx), math.sin(rx)
    cy_r, sy_r = math.cos(ry), math.sin(ry)
    cz_r, sz_r = math.cos(rz), math.sin(rz)

    pts: list[tuple[float, float, float]] = []
    for x, y, z in corners:
        if rot_x_deg:
            y, z = y * cx_r - z * sx_r, y * sx_r + z * cx_r
        if rot_y_deg:
            x, z = x * cy_r + z * sy_r, -x * sy_r + z * cy_r
        if rot_z_deg:
            x, y = x * cz_r - y * sz_r, x * sz_r + y * cz_r
        pts.append((cx + x, cy + y, cz + z))

    quads = [
        (4, 5, 6, 7),  # +Z top
        (0, 3, 2, 1),  # -Z bottom
        (0, 1, 5, 4),  # -Y front (+bz)
        (2, 3, 7, 6),  # +Y back (-bz)
        (1, 2, 6, 5),  # +X right
        (3, 0, 4, 7),  # -X left
    ]
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    for a, b, c, d in quads:
        tris.append((pts[a], pts[b], pts[c]))
        tris.append((pts[a], pts[c], pts[d]))
    return tris


def _pitched_roof_tris(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    peak_h: float,
    is_gable: bool,
    ridge_axis: str | None = None,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Generate clean closed 4-slope hip or 2-slope gable triangles in CAD Z-up meters."""
    xa, xb = min(x0, x1), max(x0, x1)
    ya, yb = min(y0, y1), max(y0, y1)
    w = xb - xa
    d = yb - ya
    cx = (xa + xb) * 0.5
    cy = (ya + yb) * 0.5
    fl = (xa, ya, z0)
    fr = (xb, ya, z0)
    br = (xb, yb, z0)
    bl = (xa, yb, z0)

    if ridge_axis == "z":
        ridge_along_y = True
    elif ridge_axis == "x":
        ridge_along_y = False
    else:
        ridge_along_y = d >= w

    if is_gable:
        if ridge_along_y:
            rf = (cx, ya, z0 + peak_h)
            rb = (cx, yb, z0 + peak_h)
            return [
                # Left & right sloped planes + front & back gable triangles + soffit underside
                (fl, rf, rb), (fl, rb, bl),
                (fr, br, rb), (fr, rb, rf),
                (fl, fr, rf),
                (br, bl, rb),
                (fl, bl, br), (fl, br, fr),
            ]
        rl = (xa, cy, z0 + peak_h)
        rr = (xb, cy, z0 + peak_h)
        return [
            (fl, fr, rr), (fl, rr, rl),
            (br, bl, rl), (br, rl, rr),
            (fr, br, rr),
            (bl, fl, rl),
            (fl, bl, br), (fl, br, fr),
        ]

    # 4-slope Japanese hip roof with horizontal ridge
    ridge_along_y = d >= w
    half_span = (w if ridge_along_y else d) * 0.5
    if ridge_along_y:
        half_ridge = max(0.25, d * 0.5 - half_span * 0.65)
        ra = (cx, cy - half_ridge, z0 + peak_h)
        rb = (cx, cy + half_ridge, z0 + peak_h)
        return [
            (fl, fr, ra),
            (br, bl, rb),
            (bl, fl, ra), (bl, ra, rb),
            (fr, br, rb), (fr, rb, ra),
            (fl, bl, br), (fl, br, fr),
        ]
    half_ridge = max(0.25, w * 0.5 - half_span * 0.65)
    ra = (cx - half_ridge, cy, z0 + peak_h)
    rb = (cx + half_ridge, cy, z0 + peak_h)
    return [
        (fl, fr, rb), (fl, rb, ra),
        (br, bl, ra), (br, ra, rb),
        (bl, fl, ra),
        (fr, br, rb),
        (fl, bl, br), (fl, br, fr),
    ]


def _wall_boxes_with_openings(
    w: dict,
    wall_openings: list[dict],
    z0_m: float,
    h_m: float,
) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """Return `(wall_boxes, door_boxes, window_boxes)` in CAD Z-up meters."""
    ax, ay = float(w["start_mm"][0]) / 1000.0, float(w["start_mm"][1]) / 1000.0
    bx, by = float(w["end_mm"][0]) / 1000.0, float(w["end_mm"][1]) / 1000.0
    th = max(0.05, float(w.get("thickness_mm") or 110) / 1000.0)
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy)
    if L < 0.05:
        return [], [], []
    ux, uy = dx / L, dy / L
    nx, ny = -uy * (th * 0.5), ux * (th * 0.5)

    def seg_box(s0: float, s1: float, bz0: float, bz1: float, half_t: float = 0.0) -> tuple:
        px0, py0 = ax + ux * s0, ay + uy * s0
        px1, py1 = ax + ux * s1, ay + uy * s1
        hnx = nx if half_t <= 0 else -uy * half_t
        hny = ny if half_t <= 0 else ux * half_t
        xs = (px0 - hnx, px0 + hnx, px1 - hnx, px1 + hnx)
        ys = (py0 - hny, py0 + hny, py1 - hny, py1 + hny)
        return (min(xs), min(ys), bz0, max(xs), max(ys), bz1)

    ops = sorted(wall_openings, key=lambda o: float(o.get("offset_mm") or 0))
    if not ops:
        return [seg_box(0.0, L, z0_m, z0_m + h_m)], [], []

    w_boxes, d_boxes, win_boxes = [], [], []
    cursor = 0.0
    for op in ops:
        off = max(cursor, float(op.get("offset_mm") or 0) / 1000.0)
        ow = max(0.3, min(L - off, float(op.get("width_mm") or 900) / 1000.0))
        if ow <= 0.05:
            continue
        if off - cursor > 0.02:
            w_boxes.append(seg_box(cursor, off, z0_m, z0_m + h_m))
        kind = str(op.get("kind") or "door").lower()
        oh = min(h_m - 0.05, float(op.get("height_mm") or (1400 if kind == "window" else 2200)) / 1000.0)
        sill = float(op.get("sill_mm") if op.get("sill_mm") is not None else (900 if kind == "window" else 0)) / 1000.0
        sill = max(0.0, min(h_m - oh, sill))
        if sill > 0.02:
            w_boxes.append(seg_box(off, off + ow, z0_m, z0_m + sill))
        if sill + oh < h_m - 0.02:
            w_boxes.append(seg_box(off, off + ow, z0_m + sill + oh, z0_m + h_m))
        g_box = seg_box(off, off + ow, z0_m + sill, z0_m + sill + oh, half_t=0.03)
        if kind == "window":
            win_boxes.append((op, g_box))
        else:
            d_boxes.append((op, g_box))
        cursor = off + ow
    if L - cursor > 0.02:
        w_boxes.append(seg_box(cursor, L, z0_m, z0_m + h_m))
    return w_boxes, d_boxes, win_boxes


def _build_glb_bytes(meshes_spec: list[dict]) -> bytes:
    """Serialize `[{name, rgba, metallic, roughness, alpha_mode, boxes:[...]}]` into valid glTF 2.0 GLB bytes."""
    nodes = []
    meshes = []
    materials = []
    accessors = []
    buffer_views = []
    bin_chunks = bytearray()

    def _pad_bin():
        while len(bin_chunks) % 4 != 0:
            bin_chunks.append(0)

    for idx, item in enumerate(meshes_spec):
        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        inds: list[int] = []
        for b in item.get("boxes") or []:
            _append_box_yup(verts, norms, inds, *b)
        for tri in item.get("triangles") or []:
            _append_tri_yup(verts, norms, inds, tri[0], tri[1], tri[2])
        if not verts or not inds:
            continue

        _pad_bin()
        pos_off = len(bin_chunks)
        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        zs = [v[2] for v in verts]
        for v in verts:
            bin_chunks.extend(struct.pack("<fff", v[0], v[1], v[2]))
        pos_len = len(bin_chunks) - pos_off

        _pad_bin()
        nrm_off = len(bin_chunks)
        for n in norms:
            bin_chunks.extend(struct.pack("<fff", n[0], n[1], n[2]))
        nrm_len = len(bin_chunks) - nrm_off

        _pad_bin()
        ind_off = len(bin_chunks)
        for i in inds:
            bin_chunks.extend(struct.pack("<I", i))
        ind_len = len(bin_chunks) - ind_off

        bv_pos = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": pos_off, "byteLength": pos_len, "target": 34962})
        bv_nrm = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": nrm_off, "byteLength": nrm_len, "target": 34962})
        bv_ind = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": ind_off, "byteLength": ind_len, "target": 34963})

        acc_pos = len(accessors)
        accessors.append({
            "bufferView": bv_pos,
            "componentType": 5126,
            "count": len(verts),
            "type": "VEC3",
            "min": [round(min(xs), 5), round(min(ys), 5), round(min(zs), 5)],
            "max": [round(max(xs), 5), round(max(ys), 5), round(max(zs), 5)],
        })
        acc_nrm = len(accessors)
        accessors.append({
            "bufferView": bv_nrm,
            "componentType": 5126,
            "count": len(norms),
            "type": "VEC3",
        })
        acc_ind = len(accessors)
        accessors.append({
            "bufferView": bv_ind,
            "componentType": 5125,
            "count": len(inds),
            "type": "SCALAR",
        })

        mat_idx = len(materials)
        mat_def: dict[str, Any] = {
            "name": item["mat_name"],
            "pbrMetallicRoughness": {
                "baseColorFactor": item["rgba"],
                "metallicFactor": float(item.get("metallic", 0.05)),
                "roughnessFactor": float(item.get("roughness", 0.6)),
            },
        }
        if item.get("emissive_factor"):
            mat_def["emissiveFactor"] = item["emissive_factor"]
        if item.get("alpha_mode"):
            mat_def["alphaMode"] = item["alpha_mode"]
            mat_def["doubleSided"] = True
        materials.append(mat_def)

        mesh_idx = len(meshes)
        meshes.append({
            "name": item["name"],
            "primitives": [{
                "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm},
                "indices": acc_ind,
                "material": mat_idx,
            }],
        })
        nodes.append({"name": item["name"], "mesh": mesh_idx})

    _pad_bin()
    gltf = {
        "asset": {"version": "2.0", "generator": "AIArchitect-OpenBIM-StandaloneGLB"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    j_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)
    b_hdr = struct.pack("<II", len(bin_chunks), 0x004E4942)
    return header + j_hdr + json_bytes + b_hdr + bytes(bin_chunks)


def export_fast_standalone_glb(spec: dict, out_glb_path: str) -> dict:
    """Build a lightweight, multi-layer PBR GLB with `CF_STOREY_<id>__CF_PART_<partId>` nodes directly from `spec`."""
    storeys = spec.get("storeys") or []
    storey_map = {s["id"]: s for s in storeys if s.get("id")}
    pal = spec.get("palette") or {}
    ext_cfg = spec.get("exterior_config") or {}
    p_mats = ext_cfg.get("part_materials") or {}

    def part_style(part_id: str, default_hex: str, rough: float = 0.65, metal: float = 0.05, alpha: float = 1.0) -> dict:
        cfg = p_mats.get(part_id) or {}
        hx = cfg.get("colorHex") or cfg.get("hex") or default_hex
        r = float(cfg.get("roughness", rough))
        m = float(cfg.get("metalness", metal))
        return {
            "rgba": _hex_to_rgba(hx, alpha),
            "roughness": r,
            "metallic": m,
            "alpha_mode": "BLEND" if alpha < 0.99 else None,
        }

    styles = {
        "walls": part_style("walls", pal.get("wall_hex") or "#F2EEE7", 0.78, 0.02),
        "facade": part_style("facade", pal.get("wood_hex") or "#C59A6C", 0.54, 0.05),
        "roof": part_style("roof", pal.get("roof_hex") or "#56606A", 0.45, 0.25),
        "mainDoor": part_style("mainDoor", pal.get("frame_hex") or "#7A583E", 0.40, 0.12),
        "windows": part_style("windows", "#9EC8DC", 0.10, 0.18, alpha=0.42),
        "balcony": part_style("balcony", pal.get("trim_hex") or "#D8CAB6", 0.65, 0.04),
        "railing": part_style("railing", "#B8D4E2", 0.12, 0.20, alpha=0.52),
        "gateFence": part_style("gateFence", pal.get("frame_hex") or "#4A535D", 0.35, 0.68),
        "garden": part_style("garden", "#4C8C4A", 0.78, 0.02),
        "stairs": part_style("stairs", pal.get("wood_hex") or "#A87B50", 0.56, 0.05),
        "interior": part_style("interior", "#C8B8A2", 0.62, 0.04),
    }

    buckets: dict[tuple[str, str, str, bool], list[tuple]] = {}
    tri_buckets: dict[tuple[str, str, str, bool], list[tuple]] = {}

    def add_box_bucket(sid: str, pid: str, box_t: tuple, color_hex: str = "", emissive: bool = False):
        buckets.setdefault((sid, pid, str(color_hex or "").upper(), bool(emissive)), []).append(box_t)

    def add_tri_bucket(sid: str, pid: str, tri_list: list[tuple], color_hex: str = "", emissive: bool = False):
        if tri_list:
            tri_buckets.setdefault((sid, pid, str(color_hex or "").upper(), bool(emissive)), []).extend(tri_list)

    def _emit_glb_result() -> dict:
        if spec.get("bim_cad_features"):
            try:
                from .bim_cad_tools import build_ocp_shape_and_metrics
                for feat in spec.get("bim_cad_features") or []:
                    m_bc = build_ocp_shape_and_metrics(feat, spec)
                    vs = m_bc["vertices_m"]
                    tris_cad = [
                        (tuple(vs[t[0]]), tuple(vs[t[1]]), tuple(vs[t[2]]))
                        for t in m_bc["triangles"]
                    ]
                    add_tri_bucket(
                        str(feat.get("storey_id") or "F2"),
                        str(feat.get("part_id") or "facade"),
                        tris_cad,
                        color_hex=str(feat.get("material_hex") or ""),
                    )
            except Exception:
                pass
        meshes_spec = []
        all_keys = sorted(set(buckets.keys()) | set(tri_buckets.keys()))
        for idx_k, (sid, pid, c_hex, is_em) in enumerate(all_keys):
            st_cfg = dict(styles.get(pid, styles["walls"]))
            if c_hex:
                alpha = 0.42 if pid in ("windows", "railing") else 1.0
                st_cfg["rgba"] = _hex_to_rgba(c_hex, alpha)
            if is_em:
                em_hx = c_hex or "#FFD28E"
                rgba_em = _hex_to_rgba(em_hx, 1.0)
                st_cfg["emissive_factor"] = [round(min(1.0, rgba_em[i] * 0.92), 4) for i in range(3)]
                st_cfg["roughness"] = 0.28
            node_name = f"CF_STOREY_{sid}__CF_PART_{pid}__MESH"
            if c_hex or is_em:
                node_name = f"{node_name}_{idx_k}"
            meshes_spec.append({
                "name": node_name,
                "mat_name": f"CF_MAT_{pid}_{sid}_{idx_k}" if (c_hex or is_em) else f"CF_MAT_{pid}_{sid}",
                **st_cfg,
                "boxes": buckets.get((sid, pid, c_hex, is_em), []),
                "triangles": tri_buckets.get((sid, pid, c_hex, is_em), []),
            })
        os.makedirs(os.path.dirname(os.path.abspath(out_glb_path)), exist_ok=True)
        glb_bytes = _build_glb_bytes(meshes_spec)
        with open(out_glb_path, "wb") as f:
            f.write(glb_bytes)
        try:
            from . import walk_tags  # type: ignore
        except Exception:  # noqa: BLE001  (imported Blender-side as a sibling module)
            import walk_tags  # type: ignore
        walk_tags.annotate_glb_file(out_glb_path, spec=spec)
        return {
            "glb_path": out_glb_path,
            "bytes": len(glb_bytes),
            "nodes": len(meshes_spec),
            "parts": sorted({pid for (_sid, pid, _ch, _em) in all_keys}),
        }

    bp3d = spec.get("blueprint_3d") if isinstance(spec.get("blueprint_3d"), dict) else None
    bp_elems = bp3d.get("elements") if isinstance(bp3d, dict) and isinstance(bp3d.get("elements"), list) else None
    if bp_elems and (spec.get("schema_stage") != "FULL_BIM" or isinstance(spec.get("facade_grammar"), dict)):
        # Map blueprint_3d partId -> canonical glTF partId (preserving water->garden, stairs->stairs, floor slabs->walls)
        part_alias = {
            "wall": "walls",
            "slab": "walls",
            "plinth": "garden",
            "column": "facade",
            "louvers": "facade",
            "pergola": "facade",
            "soffit": "facade",
            "cornice": "balcony",
            "roof": "roof",
            "door": "mainDoor",
            "window": "windows",
            "frame": "gateFence",
            "railing": "railing",
            "gate": "gateFence",
            "greenery": "garden",
            "planter": "balcony",
            "water": "garden",
            "tank": "facade",
            "light": "facade",
            "stairs": "stairs",
            "interior": "interior",
        }
        site_w = float((spec.get("site") or {}).get("width_mm") or 5000) / 1000.0
        site_d = float((spec.get("site") or {}).get("depth_mm") or 16000) / 1000.0
        off_x = site_w * 0.5
        off_y = site_d * 0.5
        bp_pal = bp3d.get("palette") or {}
        bp_fh = float(bp3d.get("floorHeight") or 3.45)
        bp_plinth = float((bp3d.get("bimTransform") or {}).get("plinthY") or 0.0)
        non_roof_st = [s for s in storeys if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]

        def _remap_bp_y(el_y: float, el_h: float, fl_num: int, is_roof_el: bool) -> tuple[float, float]:
            if not non_roof_st or bp3d.get("storeyHeightsRemapped"):
                return el_y, el_h
            if is_roof_el:
                top_spec_m = sum(float(s.get("height_mm") or 3400) for s in non_roof_st) / 1000.0
                top_bp_m = bp_plinth + len(non_roof_st) * bp_fh
                return el_y + (top_spec_m - (top_bp_m - bp_plinth)), el_h
            idx_fl = max(0, min(len(non_roof_st) - 1, fl_num - 1))
            st_target = non_roof_st[idx_fl]
            st_elev_m = float(st_target.get("elevation_mm") or 0.0) / 1000.0
            st_h_m = float(st_target.get("height_mm") or (bp_fh * 1000.0)) / 1000.0
            bp_fl_base = bp_plinth + idx_fl * bp_fh
            rel_y = el_y - bp_fl_base
            scale_h = st_h_m / max(0.5, bp_fh)
            return bp_plinth + st_elev_m + rel_y * scale_h, el_h * scale_h

        for el in bp_elems:
            raw_pid = str(el.get("partId") or "wall")
            tag = str(el.get("tag") or "").lower()
            if raw_pid == "slab" and ("balc" in tag or "terrace" in tag or "cantilever" in tag):
                gl_pid = "balcony"
            elif raw_pid == "slab" and int(el.get("floor") or 1) >= 99:
                gl_pid = "roof"
            else:
                gl_pid = part_alias.get(raw_pid, "walls")
            fl = int(el.get("floor") or 1)
            is_roof_el = fl >= 99 or raw_pid == "roof"
            sid = "ROOF" if is_roof_el else f"F{max(1, fl)}"
            pos = el.get("pos") or [0.0, 0.0, 0.0]
            bx, by, bz = float(pos[0]), float(pos[1]), float(pos[2])
            kind = str(el.get("kind") or "box")
            el_hex = str(el.get("colorHex") or "")
            is_em = bool(el.get("emissive")) or str(el.get("matKind") or "").lower() == "emissive"
            if not el_hex and (gl_pid not in p_mats or is_em):
                mk = str(el.get("matKind") or "")
                if mk and bp_pal.get(mk):
                    el_hex = str(bp_pal[mk])
            if kind in ("hip_roof", "gable_roof"):
                s = el.get("size") or [4.0, 1.5, 4.0]
                sx, rh, sz = float(s[0]), float(s[1]), float(s[2])
                by_m, _ = _remap_bp_y(by, rh, fl, True)
                add_tri_bucket(
                    sid,
                    gl_pid,
                    _pitched_roof_tris(
                        off_x + bx - sx * 0.5,
                        off_y - (bz + sz * 0.5),
                        by_m,
                        off_x + bx + sx * 0.5,
                        off_y - (bz - sz * 0.5),
                        rh,
                        is_gable=(kind == "gable_roof"),
                        ridge_axis=str(el.get("ridgeAxis") or ""),
                    ),
                    color_hex=el_hex,
                    emissive=is_em,
                )
            elif kind == "sloped_box" or any(abs(float(el.get(rk) or 0.0)) > 0.05 for rk in ("pitchDeg", "rotX", "rotY", "rotZ")):
                s = el.get("size") or [1.0, 0.2, 1.0]
                sx_m, sy_m, sz_m = float(s[0]), float(s[1]), float(s[2])
                by_m, sy_scaled = _remap_bp_y(by, sy_m, fl, is_roof_el)
                pitch = float(el.get("pitchDeg") or 0.0)
                rot_x = float(el.get("rotX") if el.get("rotX") is not None else -pitch)
                rot_y = float(el.get("rotY") or 0.0)
                rot_z = float(el.get("rotZ") or 0.0)
                add_tri_bucket(
                    sid,
                    gl_pid,
                    _oriented_box_tris(
                        off_x + bx,
                        off_y - bz,
                        by_m,
                        sx_m,
                        sz_m,
                        sy_scaled,
                        rot_x_deg=rot_x,
                        rot_y_deg=rot_y,
                        rot_z_deg=rot_z,
                    ),
                    color_hex=el_hex,
                    emissive=is_em,
                )
            elif kind == "cylinder":
                r = max(float(el.get("rTop") or 0.2), float(el.get("rBot") or 0.2))
                h = float(el.get("h") or 0.5)
                by_m, h_m = _remap_bp_y(by, h, fl, is_roof_el)
                add_box_bucket(
                    sid,
                    gl_pid,
                    (
                        off_x + bx - r,
                        off_y - (bz + r),
                        by_m - h_m * 0.5,
                        off_x + bx + r,
                        off_y - (bz - r),
                        by_m + h_m * 0.5,
                    ),
                    color_hex=el_hex,
                    emissive=is_em,
                )
            else:
                s = el.get("size") or [1.0, 1.0, 1.0]
                sx_m, sy_m, sz_m = float(s[0]), float(s[1]), float(s[2])
                by_m, sy_scaled = _remap_bp_y(by, sy_m, fl, is_roof_el)
                hx, hy, hz = sx_m * 0.5, sy_scaled * 0.5, sz_m * 0.5
                add_box_bucket(
                    sid,
                    gl_pid,
                    (
                        off_x + bx - hx,
                        off_y - (bz + hz),
                        by_m - hy,
                        off_x + bx + hx,
                        off_y - (bz - hz),
                        by_m + hy,
                    ),
                    color_hex=el_hex,
                    emissive=is_em,
                )
        return _emit_glb_result()

    # 1. Slabs -> walls / balcony / roof (subtracting void_rects_mm for stairwells/skylights)
    def _subtract_void_boxes(rx0: float, ry0: float, rw0: float, rd0: float, voids: list) -> list[tuple[float, float, float, float]]:
        rects = [(rx0, ry0, rx0 + rw0, ry0 + rd0)]
        for vr in voids or []:
            if not isinstance(vr, (list, tuple)) or len(vr) < 4:
                continue
            vx0 = float(vr[0]) / 1000.0
            vy0 = float(vr[1]) / 1000.0
            vx1 = vx0 + float(vr[2]) / 1000.0
            vy1 = vy0 + float(vr[3]) / 1000.0
            next_rects: list[tuple[float, float, float, float]] = []
            for ax0, ay0, ax1, ay1 in rects:
                ix0, iy0 = max(ax0, vx0), max(ay0, vy0)
                ix1, iy1 = min(ax1, vx1), min(ay1, vy1)
                if ix1 - ix0 <= 0.05 or iy1 - iy0 <= 0.05:
                    next_rects.append((ax0, ay0, ax1, ay1))
                    continue
                if ix0 - ax0 > 0.05:
                    next_rects.append((ax0, ay0, ix0, ay1))
                if ax1 - ix1 > 0.05:
                    next_rects.append((ix1, ay0, ax1, ay1))
                if iy0 - ay0 > 0.05:
                    next_rects.append((ix0, ay0, ix1, iy0))
                if ay1 - iy1 > 0.05:
                    next_rects.append((ix0, iy1, ix1, ay1))
            rects = next_rects
        return rects

    for sl in spec.get("slabs") or []:
        sid = str(sl.get("storey_id") or "F1")
        st = storey_map.get(sid) or {}
        is_roof = bool(st.get("is_roof")) or "ROOF" in str(sl.get("id", "")).upper()
        z_top = float(st.get("elevation_mm") or 0) / 1000.0
        th = max(0.08, float(sl.get("thickness_mm") or 120) / 1000.0)
        rx, ry, rw, rd = (float(v) / 1000.0 for v in (sl.get("rect_mm") or [0, 0, 5000, 16000])[:4])
        pieces = _subtract_void_boxes(rx, ry, rw, rd, sl.get("void_rects_mm") or [])
        target_sid = "ROOF" if is_roof else sid
        target_pid = "roof" if is_roof else ("balcony" if "BALC" in str(sl.get("id", "")).upper() else "walls")
        for px0, py0, px1, py1 in pieces:
            add_box_bucket(target_sid, target_pid, (px0, py0, z_top - th, px1, py1, z_top))

    # 2. Walls + openings (inherit storey.height_mm when wall.height_mm is omitted — Guardrail #3!)
    ops_by_wall: dict[str, list[dict]] = {}
    for op in spec.get("openings") or []:
        if op.get("host_wall_id"):
            ops_by_wall.setdefault(op["host_wall_id"], []).append(op)

    for w in spec.get("walls") or []:
        sid = str(w.get("storey_id") or "F1")
        st = storey_map.get(sid) or {}
        z0 = float(st.get("elevation_mm") or 0) / 1000.0
        # Inherit storey.height_mm accurately; never hardcode 3400
        h_mm = w.get("height_mm") if w.get("height_mm") is not None else st.get("height_mm")
        if not h_mm:
            continue
        h_m = float(h_mm) / 1000.0
        w_boxes, d_boxes, win_boxes = _wall_boxes_with_openings(w, ops_by_wall.get(w["id"], []), z0, h_m)
        for b in w_boxes:
            add_box_bucket(sid, "walls", b)
        for op, b in d_boxes:
            is_main = sid == "F1" and (
                bool(w.get("is_exterior"))
                or "MAIN" in str(op.get("id", "")).upper()
                or "FRONT" in str(w.get("id", "")).upper()
            )
            pid = "mainDoor" if is_main else "interior"
            add_box_bucket(sid, pid, b)
        for _op, b in win_boxes:
            add_box_bucket(sid, "windows", b)

    # 3. Railings
    for rl in spec.get("railings") or []:
        sid = str(rl.get("storey_id") or "F2")
        st = storey_map.get(sid) or {}
        z0 = float(st.get("elevation_mm") or 0) / 1000.0
        rh = float(rl.get("height_mm") or 1100) / 1000.0
        ax, ay = float(rl["start_mm"][0]) / 1000.0, float(rl["start_mm"][1]) / 1000.0
        bx, by = float(rl["end_mm"][0]) / 1000.0, float(rl["end_mm"][1]) / 1000.0
        add_box_bucket(sid, "railing", (min(ax, bx) - 0.03, min(ay, by) - 0.03, z0, max(ax, bx) + 0.03, max(ay, by) + 0.03, z0 + rh))

    # 4. Facade elements & roof / balcony accents
    for fe in spec.get("facade_elements") or []:
        sid = str(fe.get("storey_id") or "F2")
        bmin = [float(v) / 1000.0 for v in (fe.get("bbox_min_mm") or [0, 0, 0])[:3]]
        bmax = [float(v) / 1000.0 for v in (fe.get("bbox_max_mm") or [1000, 200, 1000])[:3]]
        _, pid = classify_cf_node(fe.get("id") or fe.get("kind") or "facade", "", bmin[2], bmax[2], storeys)
        target_sid = "ROOF" if pid == "roof" else sid
        add_box_bucket(target_sid, pid, (bmin[0], bmin[1], bmin[2], bmax[0], bmax[1], bmax[2]))

    # 5. Roof accent if roof_type is pitched / Japanese / Thai (smooth sloped hip/gable geometry)
    site_w = float((spec.get("site") or {}).get("width_mm") or 5000) / 1000.0
    site_d = float((spec.get("site") or {}).get("depth_mm") or 18000) / 1000.0
    non_roof_storeys = [s for s in storeys if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    top_z = max([float(s.get("elevation_mm") or 0) + float(s.get("height_mm") or 0) for s in (non_roof_storeys or storeys)] or [10200]) / 1000.0
    roof_type = str(ext_cfg.get("roof_type") or pal.get("roof_style") or "").lower()
    if any(k in roof_type for k in ("nhật", "thái", "dốc", "ngói", "gable", "hip", "pitched")):
        slope_deg = float(ext_cfg.get("roof_slope_deg") or 22.0)
        peak_h = max(0.75, min(2.8, (site_w * 0.5) * math.tan(math.radians(slope_deg))))
        is_gable = ("thái" in roof_type or "gable" in roof_type or "chữ a" in roof_type)
        # Estimate actual building Y footprint from slabs or fallback to site_d
        x_min_b, x_max_b = 0.0, site_w
        y_min_b, y_max_b = 0.0, site_d * 0.9
        f1_slabs = [sl for sl in (spec.get("slabs") or []) if sl.get("storey_id") == (non_roof_storeys[0]["id"] if non_roof_storeys else "F1") and "BALC" not in str(sl.get("id", "")).upper()]
        if f1_slabs and isinstance(f1_slabs[0].get("rect_mm"), list) and len(f1_slabs[0]["rect_mm"]) >= 4:
            r = f1_slabs[0]["rect_mm"]
            x_min_b = float(r[0]) / 1000.0
            y_min_b = float(r[1]) / 1000.0
            x_max_b = (float(r[0]) + float(r[2])) / 1000.0
            y_max_b = (float(r[1]) + float(r[3])) / 1000.0
        overhang = 0.42
        # Dark eaves fascia band + smooth sloped roof mesh
        add_box_bucket(
            "ROOF",
            "roof",
            (
                x_min_b - overhang,
                y_min_b - overhang,
                top_z - 0.14,
                x_max_b + overhang,
                y_max_b + overhang * 0.7,
                top_z + 0.02,
            ),
        )
        add_tri_bucket(
            "ROOF",
            "roof",
            _pitched_roof_tris(
                x_min_b - overhang,
                y_min_b - overhang,
                top_z + 0.02,
                x_max_b + overhang,
                y_max_b + overhang * 0.7,
                peak_h,
                is_gable=is_gable,
            ),
        )

    # 6. Gate & Garden trees (from exterior_config / landscape_elements)
    gate_style = str(ext_cfg.get("gate_style") or "")
    if gate_style and gate_style != "open-none" and gate_style != "none":
        add_box_bucket("F1", "gateFence", (0.0, -0.15, 0.0, 0.35, 0.15, 2.2))
        add_box_bucket("F1", "gateFence", (site_w - 0.35, -0.15, 0.0, site_w, 0.15, 2.2))
        add_box_bucket("F1", "gateFence", (0.35, -0.06, 0.08, site_w - 0.35, 0.06, 1.95))

    for idx_t, tr in enumerate(ext_cfg.get("trees") or []):
        tx = max(0.3, min(site_w - 0.3, (0.5 + float(tr.get("x", 0))) * site_w))
        z_norm = float(tr.get("z", 0.5))
        ty = max(-1.6, min(site_d + 1.6, (0.5 - z_norm) * site_d))
        sc = max(0.5, float(tr.get("scale", 1.0)))
        add_box_bucket("F1", "garden", (tx - 0.10 * sc, ty - 0.10 * sc, 0.0, tx + 0.10 * sc, ty + 0.10 * sc, 1.1 * sc))
        add_box_bucket("F1", "garden", (tx - 0.48 * sc, ty - 0.48 * sc, 1.1 * sc, tx + 0.48 * sc, ty + 0.48 * sc, 2.2 * sc))

    for ls in spec.get("landscape_elements") or []:
        bmin = ls.get("bbox_min_mm")
        bmax = ls.get("bbox_max_mm")
        if isinstance(bmin, list) and isinstance(bmax, list) and len(bmin) >= 3 and len(bmax) >= 3:
            _, pid = classify_cf_node(ls.get("id") or "garden", "", bmin[2] / 1000.0, bmax[2] / 1000.0, storeys)
            add_box_bucket("F1", pid, tuple(v / 1000.0 for v in (*bmin[:3], *bmax[:3])))

    return _emit_glb_result()
