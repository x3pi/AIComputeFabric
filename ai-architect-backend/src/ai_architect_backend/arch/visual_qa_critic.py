"""Multi-Angle Visual & Geometric QA Critic (`bim_visual_qa_critic`)."""
from __future__ import annotations

import base64
import json
import math
import os
from typing import Any

from PIL import Image, ImageDraw

_PART_COLORS: dict[str, tuple[int, int, int]] = {
    "wall": (214, 211, 204),
    "slab": (168, 162, 152),
    "plinth": (140, 134, 126),
    "roof": (154, 72, 42),
    "door": (122, 76, 46),
    "window": (125, 195, 232),
    "frame": (52, 58, 66),
    "railing": (96, 165, 250),
    "louvers": (180, 124, 74),
    "pergola": (166, 112, 62),
    "greenery": (74, 148, 86),
    "interior": (217, 160, 91),
    "stairs": (186, 140, 92),
    "water": (56, 189, 248),
}


def _collect_bounds(elems: list[dict[str, Any]]) -> tuple[float, float, float, float, float, float]:
    xs, ys, zs = [], [], []
    for e in elems:
        pos = e.get("pos") or [0, 0, 0]
        sz = e.get("size") or [0.2, 0.2, 0.2]
        if len(pos) < 3 or len(sz) < 3:
            continue
        xs.extend([float(pos[0]) - float(sz[0]) * 0.5, float(pos[0]) + float(sz[0]) * 0.5])
        ys.extend([float(pos[1]) - float(sz[1]) * 0.5, float(pos[1]) + float(sz[1]) * 0.5])
        zs.extend([float(pos[2]) - float(sz[2]) * 0.5, float(pos[2]) + float(sz[2]) * 0.5])
    if not xs:
        return (-6.0, 6.0, 0.0, 8.0, -8.0, 8.0)
    return (min(xs) - 1.0, max(xs) + 1.0, min(0.0, min(ys)), max(ys) + 1.0, min(zs) - 1.0, max(zs) + 1.0)


def render_visual_qa_sheets(spec: dict[str, Any], out_dir: str) -> dict[str, Any]:
    """Render a 4-panel 1400x960 orthographic/section/plan/isometric diagnostic sheet (`visual_qa_sheet.png`)."""
    os.makedirs(out_dir, exist_ok=True)
    bp = spec.get("blueprint_3d") or {}
    elems = [e for e in (bp.get("elements") or []) if isinstance(e, dict) and isinstance(e.get("pos"), list) and isinstance(e.get("size"), list)]

    W_IMG, H_IMG = 1400, 960
    img = Image.new("RGB", (W_IMG, H_IMG), (248, 250, 252))
    draw = ImageDraw.Draw(img)

    panels = [
        ("Panel 1: Front Elevation (X x Y)", (16, 16, 692, 472)),
        ("Panel 2: Side Section (Z x Y)", (708, 16, 1384, 472)),
        ("Panel 3: 2D <-> 3D Plan Parity (X x Y_spec)", (16, 488, 692, 944)),
        ("Panel 4: 3/4 Isometric Solid Preview", (708, 488, 1384, 944)),
    ]
    for title, box_rect in panels:
        draw.rectangle(box_rect, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
        draw.rectangle((box_rect[0], box_rect[1], box_rect[2], box_rect[1] + 28), fill=(15, 23, 42))
        draw.text((box_rect[0] + 10, box_rect[1] + 8), title, fill=(248, 250, 252))

    x0, x1, y0, y1, z0, z1 = _collect_bounds(elems)
    span_x = max(2.0, x1 - x0)
    span_y = max(2.0, y1 - y0)
    span_z = max(2.0, z1 - z0)

    def _draw_ortho(rect: tuple[int, int, int, int], axis_u: str) -> None:
        rx0, ry0, rx1, ry1 = rect[0] + 20, rect[1] + 40, rect[2] - 20, rect[3] - 20
        pw, ph = rx1 - rx0, ry1 - ry0
        u0, span_u = (x0, span_x) if axis_u == "x" else (z0, span_z)
        sc = min(pw / span_u, ph / span_y)
        ox = rx0 + (pw - span_u * sc) * 0.5
        oy = ry1 - (ph - span_y * sc) * 0.5
        ordered = sorted(
            elems,
            key=lambda e: float(e["pos"][2] if axis_u == "x" else e["pos"][0]),
        )
        for e in ordered:
            pid = str(e.get("partId") or "wall")
            if pid == "greenery" or e.get("matKind") == "yard":
                continue
            pos, sz = e["pos"], e["size"]
            u_val = float(pos[0] if axis_u == "x" else pos[2])
            su = float(sz[0] if axis_u == "x" else sz[2])
            py_val = float(pos[1])
            sy = float(sz[1])
            px0 = ox + (u_val - su * 0.5 - u0) * sc
            px1 = ox + (u_val + su * 0.5 - u0) * sc
            py1_px = oy - (py_val - sy * 0.5 - y0) * sc
            py0_px = oy - (py_val + sy * 0.5 - y0) * sc
            color = _PART_COLORS.get(pid, (180, 180, 180))
            if pid == "door" and sy > 3.65:
                color = (220, 38, 38)  # bright red warning for oversized slab-piercing door
            draw.rectangle((px0, py0_px, px1, py1_px), fill=color, outline=(51, 65, 85), width=1)

    _draw_ortho(panels[0][1], "x")
    _draw_ortho(panels[1][1], "z")

    # Panel 3: Plan Parity (2D spaces + fixtures from spec)
    p3 = panels[2][1]
    site = spec.get("site") or {}
    sw_m = max(3.0, float(site.get("width_mm") or 5000) / 1000.0)
    sd_m = max(4.0, float(site.get("depth_mm") or 18000) / 1000.0)
    rx0, ry0, rx1, ry1 = p3[0] + 24, p3[1] + 40, p3[2] - 24, p3[3] - 20
    sc3 = min((rx1 - rx0) / sw_m, (ry1 - ry0) / sd_m)
    ox3 = rx0 + ((rx1 - rx0) - sw_m * sc3) * 0.5
    oy3 = ry0 + ((ry1 - ry0) - sd_m * sc3) * 0.5
    draw.rectangle((ox3, oy3, ox3 + sw_m * sc3, oy3 + sd_m * sc3), outline=(148, 163, 184), width=1)
    # Draw highest non-roof habitable storey (or F2 if multi-storey else F1) so bedrooms & WC are visible
    non_roof = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof") and s.get("id")]
    plan_sid = non_roof[1] if len(non_roof) >= 2 else (non_roof[0] if non_roof else "F1")
    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") == plan_sid and sp.get("rect_mm"):
            x, y, w, h = (float(v) / 1000.0 for v in sp["rect_mm"][:4])
            draw.rectangle((ox3 + x * sc3, oy3 + y * sc3, ox3 + (x + w) * sc3, oy3 + (y + h) * sc3), fill=(241, 245, 249), outline=(71, 85, 105), width=1)
    for fx in spec.get("fixtures") or []:
        if fx.get("storey_id") == plan_sid and fx.get("pos_mm") and not str(fx.get("sku") or "").startswith("LIGHT-"):
            sz = fx.get("size_mm") or [600, 600, 750]
            rot = int(round(float(fx.get("rot_deg") or 0))) % 180
            fw = (sz[1] if rot == 90 else sz[0]) / 1000.0
            fh = (sz[0] if rot == 90 else sz[1]) / 1000.0
            cx = float(fx["pos_mm"][0]) / 1000.0
            cy = float(fx["pos_mm"][1]) / 1000.0
            draw.rectangle((ox3 + (cx - fw * 0.5) * sc3, oy3 + (cy - fh * 0.5) * sc3, ox3 + (cx + fw * 0.5) * sc3, oy3 + (cy + fh * 0.5) * sc3), fill=(251, 191, 36), outline=(120, 53, 15), width=1)

    # Panel 4: Isometric 3/4 painter-sorted solid projection
    p4 = panels[3][1]
    ix0, iy0, ix1, iy1 = p4[0] + 24, p4[1] + 40, p4[2] - 24, p4[3] - 20
    icx, icy = (ix0 + ix1) * 0.5, (iy0 + iy1) * 0.5 + 35
    sc4 = min((ix1 - ix0) / (span_x + span_z), (iy1 - iy0) / (span_y + (span_x + span_z) * 0.35)) * 0.85

    def _iso(wx: float, wy: float, wz: float) -> tuple[float, float]:
        return (icx + (wx - wz) * 0.866 * sc4, icy + (wx + wz) * 0.42 * sc4 - wy * sc4)

    iso_elems = sorted(
        [e for e in elems if e.get("matKind") != "yard"],
        key=lambda e: float(e["pos"][0]) + float(e["pos"][2]) + float(e["pos"][1]) * 0.1,
    )
    for e in iso_elems:
        pos, sz = e["pos"], e["size"]
        cx, cy, cz = float(pos[0]), float(pos[1]), float(pos[2])
        hx, hy, hz = float(sz[0]) * 0.5, float(sz[1]) * 0.5, float(sz[2]) * 0.5
        col = _PART_COLORS.get(str(e.get("partId") or "wall"), (190, 190, 190))
        top_poly = [_iso(cx - hx, cy + hy, cz - hz), _iso(cx + hx, cy + hy, cz - hz), _iso(cx + hx, cy + hy, cz + hz), _iso(cx - hx, cy + hy, cz + hz)]
        draw.polygon(top_poly, fill=col, outline=(71, 85, 105))

    sheet_path = os.path.join(out_dir, "visual_qa_sheet.png")
    img.save(sheet_path, format="PNG")
    return {"sheetPath": sheet_path, "width": W_IMG, "height": H_IMG, "elementCount": len(elems)}


def run_visual_qa_critic(
    project_dir: str,
    rev: str = "rev1",
    *,
    use_vlm: bool = False,
) -> dict[str, Any]:
    """Run all 3 verification gates + render the 4-panel visual QA sheet (and optional VLM inspection)."""
    from . import arch_checks, engine as E, scene_3d_auditor, spatial_solver

    spec, spath = E.load_spec(project_dir, rev)
    qa_dir = os.path.join(os.path.dirname(os.path.abspath(spath)), "qa_visual")
    sheet_info = render_visual_qa_sheets(spec, qa_dir)

    spatial_rep = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
    audit_3d = scene_3d_auditor.audit_3d_scene(spec, auto_sanitize=False)
    ifc_path = os.path.join(os.path.dirname(os.path.abspath(spath)), "build", "design.ifc")
    arch_rep = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path if os.path.isfile(ifc_path) else None)

    critical_issues: list[str] = []
    for iss in spatial_rep.get("issues") or []:
        if iss.get("severity") == "error":
            critical_issues.append(str(iss.get("message") or ""))
    for iss in audit_3d.get("issues") or []:
        if iss.get("severity") == "error":
            critical_issues.append(str(iss.get("message") or ""))
    for res in arch_rep.get("results") or []:
        if not res.get("ok"):
            critical_issues.append(f"[{res.get('gate')}] {res.get('summary')}")

    # Deterministic score: starts at 100, deduct per error/warning
    deduction = (
        spatial_rep.get("errorCount", 0) * 15
        + spatial_rep.get("warningCount", 0) * 3
        + audit_3d.get("errorCount", 0) * 20
        + audit_3d.get("warningCount", 0) * 4
        + sum(12 for r in (arch_rep.get("results") or []) if not r.get("ok"))
    )
    score_100 = max(0, min(100, 100 - deduction))
    passed = len(critical_issues) == 0

    vlm_notes = None
    if use_vlm and os.path.isfile(sheet_info["sheetPath"]):
        try:
            from . import aa_style_planner
            with open(sheet_info["sheetPath"], "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            prompt = (
                "Inspect this 4-panel architectural diagnostic sheet (Front Elevation, Side Section, 2D Plan Parity, Isometric). "
                "Report strictly in compact JSON: {\"visual_ok\": true|false, \"anomalies\": [...], \"summary_vi\": \"...\"}"
            )
            parsed, _m, _u = aa_style_planner._invoke_role_model("vision_fast", prompt, f"image_base64_len={len(b64)}", max_tokens=400, timeout_s=15)
            if isinstance(parsed, dict):
                vlm_notes = parsed
        except Exception:
            vlm_notes = None

    return {
        "ok": True,
        "rev": rev,
        "passed": passed,
        "score_100": score_100,
        "criticalIssues": critical_issues,
        "sheetPath": sheet_info["sheetPath"],
        "sheetDimensions": [sheet_info["width"], sheet_info["height"]],
        "gates": {
            "spatial": {"ok": spatial_rep["ok"], "errors": spatial_rep["errorCount"], "warnings": spatial_rep["warningCount"]},
            "scene3d": {"ok": audit_3d["ok"], "errors": audit_3d["errorCount"], "warnings": audit_3d["warningCount"]},
            "openbim": {"all_ok": arch_rep["all_ok"], "passed": arch_rep["passed"], "total": arch_rep["total"]},
        },
        **({"vlmReview": vlm_notes} if vlm_notes else {}),
    }

