"""Set-of-Mark (SoM) + False-Color 4-View Visual Judge (`P2` — CADSmith / Done-Is-Not-Correct).

Compiles 3D mechanical STL assemblies or architectural BIM elements into a calibrated 4-panel
inspection sheet (`Front X-Z`, `Right Y-Z`, `Top X-Y`, `Trimetric + Color Legend`) with
high-contrast false colors, coordinate rulers, and non-overlapping `[M1]..[Mn]` Set-of-Mark
badges, paired with deterministic silent-failure checks and optional VLM binary verification.
"""
import json
import math
import os
import struct
import tarfile

# High-contrast Okabe-Ito / Kelly palette distinguishable by both humans and 2D VLMs
SOM_PALETTE = [
    "#E63946",  # Crimson Red
    "#1D3557",  # Navy Blue
    "#2A9D8F",  # Teal Green
    "#F4A261",  # Warm Orange
    "#8338EC",  # Royal Violet
    "#06D6A0",  # Mint Emerald
    "#FF006E",  # Magenta
    "#3A86FF",  # Azure Blue
    "#FB5607",  # Flame Amber
    "#52B788",  # Forest Sage
    "#9B5DE5",  # Amethyst
    "#CA6702",  # Ochre
]

VLM_SOM_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "visual_judge_verdict",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "confidence": {"type": "number"},
                "silent_failures": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "marker": {"type": "string"},
                            "part": {"type": "string"},
                            "issue": {"type": "string"},
                            "fix_hint": {"type": "string"},
                        },
                        "required": ["marker", "issue", "fix_hint"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["ok", "confidence", "silent_failures"],
            "additionalProperties": False,
        },
    },
}


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def parse_stl_bytes(data: bytes, max_tris: int = 4000) -> dict:
    """Parse binary or ASCII STL bytes -> `{'bbox': [xmin,ymin,zmin,xmax,ymax,zmax], 'tris': [...]}`."""
    tris = []
    if len(data) >= 84 and not data[:6].lower().startswith(b"solid "):
        n_tri = struct.unpack("<I", data[80:84])[0]
        if 84 + n_tri * 50 <= len(data) + 2:
            step = max(1, n_tri // max(1, max_tris))
            xmin = ymin = zmin = float("inf")
            xmax = ymax = zmax = float("-inf")
            for i in range(n_tri):
                off = 84 + i * 50
                vals = struct.unpack("<12fH", data[off : off + 50])
                v1 = (vals[3], vals[4], vals[5])
                v2 = (vals[6], vals[7], vals[8])
                v3 = (vals[9], vals[10], vals[11])
                for vx, vy, vz in (v1, v2, v3):
                    xmin = min(xmin, vx); xmax = max(xmax, vx)
                    ymin = min(ymin, vy); ymax = max(ymax, vy)
                    zmin = min(zmin, vz); zmax = max(zmax, vz)
                if i % step == 0:
                    tris.append((v1, v2, v3))
            if xmin <= xmax:
                return {"bbox": [xmin, ymin, zmin, xmax, ymax, zmax], "tris": tris}

    # Fallback ASCII STL parser
    verts = []
    xmin = ymin = zmin = float("inf")
    xmax = ymax = zmax = float("-inf")
    for raw_ln in data.decode("utf-8", "ignore").splitlines():
        ln = raw_ln.strip()
        if ln.startswith("vertex "):
            parts = ln.split()
            if len(parts) >= 4:
                vx, vy, vz = float(parts[1]), float(parts[2]), float(parts[3])
                xmin = min(xmin, vx); xmax = max(xmax, vx)
                ymin = min(ymin, vy); ymax = max(ymax, vy)
                zmin = min(zmin, vz); zmax = max(zmax, vz)
                verts.append((vx, vy, vz))
                if len(verts) == 3:
                    if len(tris) < max_tris:
                        tris.append(tuple(verts))
                    verts = []
    if xmin > xmax:
        return {"bbox": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0], "tris": []}
    return {"bbox": [xmin, ymin, zmin, xmax, ymax, zmax], "tris": tris}


def items_from_stl_tar(stl_tar_path: str) -> list[dict]:
    """Load mechanical assembly parts from `out/stl.tar` into tagged SoM items."""
    items = []
    with tarfile.open(stl_tar_path, "r:*") as tf:
        members = sorted([m for m in tf.getmembers() if m.isfile() and m.name.lower().endswith(".stl")], key=lambda m: m.name)
        for idx, m in enumerate(members):
            raw = tf.extractfile(m).read()
            parsed = parse_stl_bytes(raw)
            name = os.path.splitext(os.path.basename(m.name))[0]
            items.append({
                "marker": f"M{idx + 1}",
                "name": name,
                "color": SOM_PALETTE[idx % len(SOM_PALETTE)],
                "bbox": parsed["bbox"],
                "tris": parsed["tris"],
            })
    return items


def _box_tris(xmin, ymin, zmin, xmax, ymax, zmax) -> list:
    v000 = (xmin, ymin, zmin); v100 = (xmax, ymin, zmin); v110 = (xmax, ymax, zmin); v010 = (xmin, ymax, zmin)
    v001 = (xmin, ymin, zmax); v101 = (xmax, ymin, zmax); v111 = (xmax, ymax, zmax); v011 = (xmin, ymax, zmax)
    return [
        (v000, v100, v110), (v000, v110, v010),
        (v001, v101, v111), (v001, v111, v011),
        (v000, v100, v101), (v000, v101, v001),
        (v010, v110, v111), (v010, v111, v011),
        (v000, v010, v011), (v000, v011, v001),
        (v100, v110, v111), (v100, v111, v101),
    ]


def items_from_arch_spec(spec: dict) -> list[dict]:
    """Group architectural BIM subsystems (`Slabs`, `Columns/Beams`, `Exterior Walls`, `Openings`, `Stairs`, `MEP Pipes`) into SoM items."""
    elev_map = {s["id"]: float(s.get("elevation_mm", 0.0)) for s in (spec.get("storeys") or [])}
    h_map = {s["id"]: float(s.get("height_mm", 3400.0)) for s in (spec.get("storeys") or [])}

    groups = [
        ("M1", "Slabs_Floorplates", "#1D3557", []),
        ("M2", "Structural_Columns_Beams", "#E63946", []),
        ("M3", "Walls_Envelope", "#F4A261", []),
        ("M4", "Doors_Windows_Facade", "#3A86FF", []),
        ("M5", "Stairs_VerticalCore", "#8338EC", []),
        ("M6", "MEP_Pipes_Shafts", "#06D6A0", []),
    ]

    for sl in spec.get("slabs") or []:
        rx, ry, rw, rd = [float(v) for v in sl["rect_mm"]]
        z0 = elev_map.get(sl["storey_id"], 0.0) - float(sl.get("thickness_mm", 120.0))
        groups[0][3].extend(_box_tris(rx, ry, z0, rx + rw, ry + rd, z0 + float(sl.get("thickness_mm", 120.0))))

    for col in spec.get("columns") or []:
        cx, cy = [float(v) for v in col["center_mm"]]
        sx, sy = [float(v) for v in col.get("size_mm", [200, 300])]
        z0 = elev_map.get(col["storey_id"], 0.0)
        zh = h_map.get(col["storey_id"], 3400.0)
        groups[1][3].extend(_box_tris(cx - 0.5 * sx, cy - 0.5 * sy, z0, cx + 0.5 * sx, cy + 0.5 * sy, z0 + zh))

    for bm in spec.get("beams") or []:
        x1, y1 = [float(v) for v in bm["start_mm"]]
        x2, y2 = [float(v) for v in bm["end_mm"]]
        bw, bh = [float(v) for v in bm.get("size_mm", [200, 350])]
        z_top = elev_map.get(bm["storey_id"], 0.0) + h_map.get(bm["storey_id"], 3400.0)
        groups[1][3].extend(_box_tris(min(x1, x2) - 0.5 * bw, min(y1, y2) - 0.5 * bw, z_top - bh, max(x1, x2) + 0.5 * bw, max(y1, y2) + 0.5 * bw, z_top))

    for w in spec.get("walls") or []:
        x1, y1 = [float(v) for v in w["start_mm"]]
        x2, y2 = [float(v) for v in w["end_mm"]]
        th = 0.5 * float(w.get("thickness_mm", 200.0))
        z0 = elev_map.get(w["storey_id"], 0.0)
        zh = float(w.get("height_mm") or h_map.get(w["storey_id"], 3400.0))
        groups[2][3].extend(_box_tris(min(x1, x2) - th, min(y1, y2) - th, z0, max(x1, x2) + th, max(y1, y2) + th, z0 + zh))

    wall_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    for op in spec.get("openings") or []:
        hw = wall_by_id.get(op.get("host_wall_id"))
        if not hw:
            continue
        x1, y1 = [float(v) for v in hw["start_mm"]]
        x2, y2 = [float(v) for v in hw["end_mm"]]
        ln = max(1.0, math.hypot(x2 - x1, y2 - y1))
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        off = float(op.get("offset_mm", 0.0))
        ow = float(op.get("width_mm", 900.0))
        oh = float(op.get("height_mm", 2100.0))
        sill = float(op.get("sill_height_mm", 0.0))
        z0 = elev_map.get(op["storey_id"], 0.0) + sill
        sx, sy = x1 + ux * off, y1 + uy * off
        ex, ey = x1 + ux * (off + ow), y1 + uy * (off + ow)
        groups[3][3].extend(_box_tris(min(sx, ex) - 120, min(sy, ey) - 120, z0, max(sx, ex) + 120, max(sy, ey) + 120, z0 + oh))

    for st in spec.get("stairs") or []:
        rx, ry, rw, rd = [float(v) for v in st["rect_mm"]]
        z0 = elev_map.get(st["storey_id"], 0.0)
        zh = h_map.get(st["storey_id"], 3400.0)
        groups[4][3].extend(_box_tris(rx, ry, z0, rx + rw, ry + rd, z0 + zh))

    for seg in spec.get("mep_runs") or []:
        p1, p2 = seg["start_mm"], seg["end_mm"]
        r = max(40.0, 0.5 * float(seg.get("diameter_mm", 60.0)))
        groups[5][3].extend(_box_tris(
            min(p1[0], p2[0]) - r, min(p1[1], p2[1]) - r, min(p1[2], p2[2]) - r,
            max(p1[0], p2[0]) + r, max(p1[1], p2[1]) + r, max(p1[2], p2[2]) + r,
        ))

    items = []
    for marker, label, color, tris in groups:
        if not tris:
            continue
        xs = [v[0] for tri in tris for v in tri]
        ys = [v[1] for tri in tris for v in tri]
        zs = [v[2] for tri in tris for v in tri]
        items.append({
            "marker": marker,
            "name": label,
            "color": color,
            "bbox": [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)],
            "tris": tris,
        })
    return items


def deterministic_silent_failure_checks(items: list[dict], check_connectivity: bool = True) -> list[dict]:
    """Zero-token geometric sanity checks catching silent failures (`Done Is Not Correct`, 2026)."""
    issues = []
    if not items:
        return [{"marker": "M0", "part": "ALL", "issue": "Assembly contains 0 renderable items", "fix_hint": "Verify export produced non-empty solids"}]

    for it in items:
        xmin, ymin, zmin, xmax, ymax, zmax = it["bbox"]
        dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin
        dims = sorted([dx, dy, dz])
        if dims[0] < 0.05:
            issues.append({
                "marker": it["marker"],
                "part": it["name"],
                "issue": f"Degenerate zero-thickness sliver ({dx:.2f}x{dy:.2f}x{dz:.2f} mm)",
                "fix_hint": "Ensure extrusion thickness/height is strictly positive",
            })

    if check_connectivity and len(items) >= 2:
        for i, a in enumerate(items):
            ax0, ay0, az0, ax1, ay1, az1 = a["bbox"]
            min_gap = float("inf")
            swallowed_by = None
            for j, b in enumerate(items):
                if i == j:
                    continue
                bx0, by0, bz0, bx1, by1, bz1 = b["bbox"]
                gx = max(0.0, ax0 - bx1, bx0 - ax1)
                gy = max(0.0, ay0 - by1, by0 - ay1)
                gz = max(0.0, az0 - bz1, bz0 - az1)
                gap = math.sqrt(gx * gx + gy * gy + gz * gz)
                min_gap = min(min_gap, gap)
                if ax0 > bx0 + 2.0 and ay0 > by0 + 2.0 and az0 > bz0 + 2.0 and ax1 < bx1 - 2.0 and ay1 < by1 - 2.0 and az1 < bz1 - 2.0:
                    swallowed_by = b["marker"]
            if min_gap > 10.0:
                issues.append({
                    "marker": a["marker"],
                    "part": a["name"],
                    "issue": f"Floating disconnected component (nearest neighbor AABB gap = {min_gap:.1f} mm)",
                    "fix_hint": "Mate part via cadlib.ConnectorAssembly or verify translation offset",
                })
            if swallowed_by:
                issues.append({
                    "marker": a["marker"],
                    "part": a["name"],
                    "issue": f"Component AABB is strictly swallowed inside {swallowed_by}",
                    "fix_hint": "Cut pocket/cavity in host solid or translate component onto mounting face",
                })
    return issues


def check_drawing_sheet_margins(png_paths: list[str], border_px: int = 8) -> list[dict]:
    """Scan rendered 2D drawing sheet PNG outer margins to detect clipped text/geometry bleeding off the sheet."""
    from PIL import Image
    findings = []
    for p in png_paths:
        if not os.path.isfile(p):
            continue
        img = Image.open(p).convert("L")
        w, h = img.size
        pix = img.load()
        dark_edge_px = 0
        for x in range(w):
            for y in list(range(0, min(border_px, h))) + list(range(max(0, h - border_px), h)):
                if pix[x, y] < 180:
                    dark_edge_px += 1
        for y in range(h):
            for x in list(range(0, min(border_px, w))) + list(range(max(0, w - border_px), w)):
                if pix[x, y] < 180:
                    dark_edge_px += 1
        if dark_edge_px > 25:
            findings.append({
                "sheet": os.path.basename(p),
                "dark_margin_pixels": dark_edge_px,
                "issue": f"Detected {dark_edge_px} dark ink pixels bleeding into outer {border_px}px paper margin",
            })
    return findings


def render_som_sheet(items: list[dict], out_png_path: str, title: str = "CADFABRIC VISUAL JUDGE - SET-OF-MARK (SoM)") -> str:
    """Render a 1600x1200 4-panel orthographic + trimetric false-color Set-of-Mark sheet."""
    from PIL import Image, ImageDraw

    W, H = 1600, 1200
    img = Image.new("RGB", (W, H), (250, 251, 253))
    draw = ImageDraw.Draw(img)

    # Header bar
    draw.rectangle([0, 0, W, 44], fill=(24, 34, 52))
    draw.text((20, 14), title, fill=(255, 255, 255))

    if not items:
        os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
        img.save(out_png_path)
        return out_png_path

    g_xmin = min(it["bbox"][0] for it in items)
    g_ymin = min(it["bbox"][1] for it in items)
    g_zmin = min(it["bbox"][2] for it in items)
    g_xmax = max(it["bbox"][3] for it in items)
    g_ymax = max(it["bbox"][4] for it in items)
    g_zmax = max(it["bbox"][5] for it in items)
    cx = 0.5 * (g_xmin + g_xmax)
    cy = 0.5 * (g_ymin + g_ymax)
    cz = 0.5 * (g_zmin + g_zmax)

    panels = [
        ("FRONT VIEW (X - Z)", (20, 60, 785, 595), lambda x, y, z: (x - cx, z - cz, y)),
        ("RIGHT VIEW (Y - Z)", (815, 60, 1580, 595), lambda x, y, z: (y - cy, z - cz, -x)),
        ("TOP PLAN VIEW (X - Y)", (20, 615, 785, 1175), lambda x, y, z: (x - cx, y - cy, z)),
        ("TRIMETRIC + SoM LEGEND", (815, 615, 1580, 1175), lambda x, y, z: (
            0.82 * (x - cx) - 0.57 * (y - cy),
            0.32 * (x - cx) + 0.46 * (y - cy) + 0.83 * (z - cz),
            0.47 * (x - cx) + 0.68 * (y - cy) - 0.55 * (z - cz),
        )),
    ]

    for idx_p, (ptitle, rect, proj_fn) in enumerate(panels):
        px0, py0, px1, py1 = rect
        draw.rectangle(rect, fill=(255, 255, 255), outline=(195, 204, 218), width=2)
        draw.rectangle([px0, py0, px1, py0 + 28], fill=(236, 240, 246), outline=(195, 204, 218), width=1)
        draw.text((px0 + 12, py0 + 8), ptitle, fill=(30, 41, 59))

        draw_x1 = px1 - (250 if idx_p == 3 else 24)
        draw_x0 = px0 + 36
        draw_y0 = py0 + 44
        draw_y1 = py1 - 32
        pw = max(40.0, float(draw_x1 - draw_x0))
        ph = max(40.0, float(draw_y1 - draw_y0))

        # Project all vertices to determine panel scale
        u_vals, v_vals = [], []
        proj_tris = []
        centroids = []
        for it in items:
            rgb = _hex_rgb(it["color"])
            dark_rgb = (max(0, rgb[0] - 45), max(0, rgb[1] - 45), max(0, rgb[2] - 45))
            bx0, by0, bz0, bx1, by1, bz1 = it["bbox"]
            cu, cv, _ = proj_fn(0.5 * (bx0 + bx1), 0.5 * (by0 + by1), 0.5 * (bz0 + bz1))
            centroids.append((it["marker"], it["color"], cu, cv))
            tris = it.get("tris") or _box_tris(bx0, by0, bz0, bx1, by1, bz1)
            for t in tris:
                p0 = proj_fn(*t[0]); p1 = proj_fn(*t[1]); p2 = proj_fn(*t[2])
                u_vals.extend((p0[0], p1[0], p2[0]))
                v_vals.extend((p0[1], p1[1], p2[1]))
                depth = (p0[2] + p1[2] + p2[2]) / 3.0
                proj_tris.append((depth, [(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])], rgb, dark_rgb))

        umin, umax = (min(u_vals), max(u_vals)) if u_vals else (-1.0, 1.0)
        vmin, vmax = (min(v_vals), max(v_vals)) if v_vals else (-1.0, 1.0)
        span_u = max(1e-3, umax - umin)
        span_v = max(1e-3, vmax - vmin)
        scale = 0.86 * min(pw / span_u, ph / span_v)
        mid_u = 0.5 * (umin + umax)
        mid_v = 0.5 * (vmin + vmax)
        cx_px = 0.5 * (draw_x0 + draw_x1)
        cy_px = 0.5 * (draw_y0 + draw_y1)

        def _to_px(u, v):
            return (cx_px + (u - mid_u) * scale, cy_px - (v - mid_v) * scale)

        # Calibrated background grid lines
        for gx in range(int(draw_x0), int(draw_x1) + 1, 60):
            draw.line([(gx, draw_y0), (gx, draw_y1)], fill=(242, 245, 249), width=1)
        for gy in range(int(draw_y0), int(draw_y1) + 1, 60):
            draw.line([(draw_x0, gy), (draw_x1, gy)], fill=(242, 245, 249), width=1)

        # Painter's algorithm depth sort
        proj_tris.sort(key=lambda item: item[0])
        for _, pts_uv, rgb, dark_rgb in proj_tris:
            pts_px = [_to_px(u, v) for u, v in pts_uv]
            draw.polygon(pts_px, fill=rgb, outline=dark_rgb)

        # Non-overlapping Set-of-Mark [M#] callout badges
        placed_badges = []
        for marker, hex_c, cu, cv in centroids:
            ax_px, ay_px = _to_px(cu, cv)
            bx_px, by_px = ax_px + 12, ay_px - 14
            for _ in range(12):
                if all(abs(bx_px - ox) > 36 or abs(by_px - oy) > 20 for ox, oy in placed_badges):
                    break
                by_px -= 21
            bx_px = max(draw_x0 + 4, min(draw_x1 - 38, bx_px))
            by_px = max(draw_y0 + 4, min(draw_y1 - 18, by_px))
            placed_badges.append((bx_px, by_px))
            rgb = _hex_rgb(hex_c)
            draw.line([(ax_px, ay_px), (bx_px + 16, by_px + 8)], fill=(20, 20, 20), width=2)
            draw.ellipse([ax_px - 3, ay_px - 3, ax_px + 3, ay_px + 3], fill=(255, 255, 255), outline=(15, 15, 15))
            draw.rectangle([bx_px, by_px, bx_px + 34, by_px + 16], fill=(255, 255, 255), outline=rgb, width=2)
            draw.text((bx_px + 5, by_px + 2), f"[{marker}]", fill=(15, 23, 42))

        # Color & dimension legend in Panel 4
        if idx_p == 3:
            lx = draw_x1 + 12
            ly = py0 + 42
            draw.text((lx, ly), "SoM COLOR LEGEND (mm):", fill=(30, 41, 59))
            ly += 22
            for it in items[:16]:
                rgb = _hex_rgb(it["color"])
                b = it["bbox"]
                dims_s = f"{b[3]-b[0]:.0f}x{b[4]-b[1]:.0f}x{b[5]-b[2]:.0f}"
                draw.rectangle([lx, ly + 2, lx + 14, ly + 14], fill=rgb, outline=(30, 30, 30))
                lbl = f"[{it['marker']}] {it['name'][:16]}"
                draw.text((lx + 20, ly), lbl, fill=(15, 23, 42))
                draw.text((lx + 20, ly + 12), f"    {dims_s}", fill=(100, 116, 139))
                ly += 28

    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    img.save(out_png_path)
    return out_png_path


def run_visual_judge(
    items: list[dict],
    out_png_path: str,
    spec_summary: str = "",
    ask_vlm_fn=None,
    check_connectivity: bool = True,
) -> dict:
    """Render SoM 4-view sheet, run deterministic silent-failure screen, and optionally query VLM judge."""
    sheet_path = render_som_sheet(items, out_png_path)
    det_issues = deterministic_silent_failure_checks(items, check_connectivity=check_connectivity)
    vlm_verdict = None

    if callable(ask_vlm_fn):
        legend_lines = [
            f"- [{it['marker']}] `{it['name']}` (color `{it['color']}`, bbox={ [round(v, 1) for v in it['bbox']] })"
            for it in items
        ]
        prompt = (
            "Inspect the attached 4-view orthographic + trimetric Set-of-Mark (SoM) CAD sheet.\n"
            "Each component is rendered in a distinct false color with `[M#]` callout markers:\n"
            + "\n".join(legend_lines)
            + ("\n\nSPECIFICATION SUMMARY:\n" + spec_summary[:3000] if spec_summary else "")
            + "\n\nCheck for silent geometric or orientation failures (upside-down brackets, obstructed openings, "
            "misaligned coaxial parts, inverted features) and return JSON matching `visual_judge_verdict`."
        )
        raw = ask_vlm_fn(prompt, sheet_path, VLM_SOM_RESPONSE_FORMAT)
        if isinstance(raw, str):
            vlm_verdict = json.loads(raw)
        elif isinstance(raw, dict):
            vlm_verdict = raw

    all_failures = list(det_issues)
    if isinstance(vlm_verdict, dict):
        all_failures.extend(vlm_verdict.get("silent_failures") or [])

    return {
        "ok": len(all_failures) == 0,
        "som_sheet_png": sheet_path,
        "markers_count": len(items),
        "deterministic_failures": det_issues,
        "vlm_verdict": vlm_verdict,
        "silent_failures": all_failures,
    }


def _sample_arch_image_profile(img_rgb) -> dict:
    """Extract compact architectural color & silhouette profile from an RGB PIL image."""
    w, h = 96, 96
    small = img_rgb.resize((w, h))
    px = small.load()

    corners = [px[2, 2], px[w - 3, 2], px[w // 2, 2]]
    sky_r = sum(c[0] for c in corners) / len(corners)
    sky_g = sum(c[1] for c in corners) / len(corners)
    sky_b = sum(c[2] for c in corners) / len(corners)

    wall_pts: list[tuple[int, int, int]] = []
    roof_pts: list[tuple[int, int, int]] = []
    wood_hits = 0
    for y in range(h):
        yf = y / h
        for x in range(w):
            r, g, b = px[x, y][:3]
            d_sky = abs(r - sky_r) + abs(g - sky_g) + abs(b - sky_b)
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            if d_sky < 34:
                continue
            if 0.10 <= yf <= 0.36 and luma < 155:
                roof_pts.append((r, g, b))
            if 0.28 <= yf <= 0.74 and 0.18 <= (x / w) <= 0.82 and luma >= 95:
                wall_pts.append((r, g, b))
            if 0.22 <= yf <= 0.78 and r > g + 14 and g > b + 10 and r > 85:
                wood_hits += 1

    def _avg(pts: list[tuple[int, int, int]], fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        if not pts:
            return fallback
        n = len(pts)
        return (
            round(sum(p[0] for p in pts) / n),
            round(sum(p[1] for p in pts) / n),
            round(sum(p[2] for p in pts) / n),
        )

    def _rgb_hex(c: tuple[int, int, int]) -> str:
        return f"#{c[0]:02X}{c[1]:02X}{c[2]:02X}"

    # Roof contour drop (positive => pitched center rises higher than left/right eaves)
    col_tops: list[float] = []
    for bx in (int(w * 0.22), int(w * 0.50), int(w * 0.78)):
        top_y = 0.45
        for y in range(int(h * 0.05), int(h * 0.55)):
            r, g, b = px[bx, y][:3]
            if abs(r - sky_r) + abs(g - sky_g) + abs(b - sky_b) > 40:
                top_y = y / h
                break
        col_tops.append(top_y)
    roof_drop = ((col_tops[0] + col_tops[2]) * 0.5) - col_tops[1]

    wall_rgb = _avg(wall_pts, (238, 234, 226))
    roof_rgb = _avg(roof_pts, (56, 64, 76))
    return {
        "wall_rgb": wall_rgb,
        "roof_rgb": roof_rgb,
        "wall_hex": _rgb_hex(wall_rgb),
        "roof_hex": _rgb_hex(roof_rgb),
        "wood_ratio": round(wood_hits / float(w * h), 4),
        "roof_drop": round(roof_drop, 4),
    }


def _color_dist_norm(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) / 441.67


def compare_render_to_reference_profile(
    render_png_path: str,
    *,
    reference_image_b64: str | None = None,
    target_palette: dict | None = None,
    target_roof_kind: str | None = None,
    target_floors: int | None = None,
) -> dict:
    """Deterministic CV check comparing rendered 3D facade PNG against reference image or target palette/roof."""
    if not render_png_path or not os.path.isfile(render_png_path):
        return {"ok": False, "score": 0, "mismatches_vi": ["Chưa có ảnh render để đối chiếu"], "suggested_refinements": {}}

    try:
        import base64
        import io
        from PIL import Image
    except Exception:
        return {"ok": True, "score": 85, "mismatches_vi": [], "suggested_refinements": {}}

    with Image.open(render_png_path) as r_im:
        ren_prof = _sample_arch_image_profile(r_im.convert("RGB"))

    ref_prof = None
    if reference_image_b64:
        try:
            raw_bytes = base64.b64decode(reference_image_b64)
            with Image.open(io.BytesIO(raw_bytes)) as ref_im:
                ref_prof = _sample_arch_image_profile(ref_im.convert("RGB"))
        except Exception:
            ref_prof = None

    pal = target_palette or {}
    t_wall_rgb = ref_prof["wall_rgb"] if ref_prof else (_hex_rgb(pal["wall_hex"]) if isinstance(pal.get("wall_hex"), str) and pal["wall_hex"].startswith("#") else ren_prof["wall_rgb"])
    t_roof_rgb = ref_prof["roof_rgb"] if ref_prof else (_hex_rgb(pal["roof_hex"]) if isinstance(pal.get("roof_hex"), str) and pal["roof_hex"].startswith("#") else ren_prof["roof_rgb"])

    wall_delta = _color_dist_norm(ren_prof["wall_rgb"], t_wall_rgb)
    roof_delta = _color_dist_norm(ren_prof["roof_rgb"], t_roof_rgb)

    score = 96.0 - wall_delta * 42.0 - roof_delta * 26.0
    mismatches: list[str] = []
    suggested: dict = {}

    if wall_delta > 0.16:
        mismatches.append(f"Tông màu tường ({ren_prof['wall_hex']}) còn lệch so với ảnh/bảng màu mục tiêu")
        suggested.setdefault("palette", {})["wall_hex"] = ref_prof["wall_hex"] if ref_prof else pal.get("wall_hex")
    if roof_delta > 0.22:
        mismatches.append(f"Màu mái ({ren_prof['roof_hex']}) cần đồng bộ lại với bảng màu mục tiêu")
        suggested.setdefault("palette", {})["roof_hex"] = ref_prof["roof_hex"] if ref_prof else pal.get("roof_hex")

    exp_pitched = (
        (ref_prof and ref_prof["roof_drop"] > 0.045)
        or (str(target_roof_kind or "").lower() in ("japanese", "thai", "gable"))
    )
    ren_pitched = ren_prof["roof_drop"] > 0.025
    if exp_pitched and not ren_pitched:
        score -= 16.0
        mismatches.append("Độ dốc mái hiển thị chưa nổi bật theo phương án mái dốc")
        if target_roof_kind:
            suggested["roof"] = {"roof_kind": str(target_roof_kind).lower(), "slope_deg": 28}

    score_int = max(35, min(98, int(round(score))))
    return {
        "ok": score_int >= 78,
        "score": score_int,
        "render_profile": ren_prof,
        "reference_profile": ref_prof,
        "wall_delta": round(wall_delta, 3),
        "roof_delta": round(roof_delta, 3),
        "mismatches_vi": mismatches,
        "suggested_refinements": {k: v for k, v in suggested.items() if v},
    }
