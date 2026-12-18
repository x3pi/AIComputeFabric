"""Layered 1:1 Millimeter AutoCAD R2010 DXF Exporter for MEP (`Ban_Ve_MEP_AutoCAD.dxf`).

Draws 4 clean horizontal rows in modelspace (spaced by `D + 5500` mm, storeys spaced by `W + 3500` mm):
- Row 0: Electrical (`E-LIGHT`, `E-SWITCH-ARC`, `E-POWER`, `E-PANEL`, `E-ELV`, `E-GROUND`, `E-LIGHTNING`)
- Row 1: HVAC (`M-HVAC-ID`, `M-HVAC-OD`, `M-COPPER`, `M-CONDENSATE`, `M-EXHAUST-DUCT`, `M-GRILLE`)
- Row 2: Plumbing Drainage (`P-SOIL`, `P-WASTE`, `P-VENT`, `P-SLEEVE`, `P-EQUIP`)
- Row 3: Plumbing Supply (`P-CW`, `P-HW`, `P-EQUIP`)
"""
from __future__ import annotations

import copy
import math
import os
from typing import Any, Callable

import ezdxf

from ..hvac_router import route_building_hvac


_MEP_DXF_LAYERS: list[tuple[str, int]] = [
    ("A-SITE", 8),
    ("A-GRID", 9),
    ("A-WALL", 8),
    ("A-ROOM", 7),
    ("A-TITL", 7),
    ("E-LIGHT", 40),
    ("E-SWITCH-ARC", 6),
    ("E-POWER", 1),
    ("E-PANEL", 3),
    ("E-ELV", 6),
    ("E-GROUND", 3),
    ("E-LIGHTNING", 1),
    ("M-HVAC-ID", 5),
    ("M-HVAC-OD", 5),
    ("M-COPPER", 30),
    ("M-CONDENSATE", 4),
    ("M-EXHAUST-DUCT", 3),
    ("M-GRILLE", 2),
    ("P-SOIL", 6),
    ("P-WASTE", 5),
    ("P-VENT", 4),
    ("P-CW", 3),
    ("P-HW", 1),
    ("P-EQUIP", 5),
    ("P-SLEEVE", 1),
]


def _ensure_layers(doc: Any) -> None:
    for lname, lcol in _MEP_DXF_LAYERS:
        if lname not in doc.layers:
            doc.layers.add(name=lname, color=int(lcol))


def _draw_storey_base(
    msp: Any,
    spec: dict[str, Any],
    sid: str,
    ox: float,
    oy: float,
    title: str,
    W: float,
    D: float,
    site_poly: list[list[float]],
    grids: dict[str, Any],
) -> None:
    msp.add_lwpolyline([(ox + pt[0], oy + pt[1]) for pt in site_poly], close=True, dxfattribs={"layer": "A-SITE"})
    msp.add_text(title, dxfattribs={"layer": "A-TITL", "height": 240}).set_placement((ox + 150.0, oy - 900.0))

    for gx in grids.get("x_axes") or []:
        x = ox + float(gx["coord_mm"])
        msp.add_line((x, oy - 400.0), (x, oy + D + 400.0), dxfattribs={"layer": "A-GRID"})
        msp.add_circle((x, oy - 620.0), 190.0, dxfattribs={"layer": "A-GRID"})
        msp.add_text(str(gx.get("label") or ""), dxfattribs={"layer": "A-GRID", "height": 150}).set_placement((x - 50.0, oy - 690.0))

    for gy in grids.get("y_axes") or []:
        y = oy + float(gy["coord_mm"])
        msp.add_line((ox - 400.0, y), (ox + W + 400.0, y), dxfattribs={"layer": "A-GRID"})
        msp.add_circle((ox - 620.0, y), 190.0, dxfattribs={"layer": "A-GRID"})
        msp.add_text(str(gy.get("label") or ""), dxfattribs={"layer": "A-GRID", "height": 150}).set_placement((ox - 690.0, y - 60.0))

    for w in spec.get("walls") or []:
        if w.get("storey_id") != sid:
            continue
        x1, y1 = float(w["start_mm"][0]), float(w["start_mm"][1])
        x2, y2 = float(w["end_mm"][0]), float(w["end_mm"][1])
        t = float(w.get("thickness_mm") or 100.0)
        yaw = math.atan2(y2 - y1, x2 - x1)
        nx, ny = -math.sin(yaw) * (t * 0.5), math.cos(yaw) * (t * 0.5)
        pts = [
            (ox + x1 + nx, oy + y1 + ny),
            (ox + x2 + nx, oy + y2 + ny),
            (ox + x2 - nx, oy + y2 - ny),
            (ox + x1 - nx, oy + y1 - ny),
        ]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "A-WALL"})

    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or not sp.get("rect_mm"):
            continue
        if sp.get("kind") == "void":
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
        if rw < 600.0 or rd < 600.0:
            continue
        nm = str(sp.get("name") or sp.get("kind") or "")[:22]
        msp.add_text(nm, dxfattribs={"layer": "A-ROOM", "height": 130}).set_placement((ox + rx + rw * 0.15, oy + ry + rd * 0.5))


def generate_mep_cad_dxf(
    spec: dict[str, Any],
    out_dir: str,
    init_doc_fn: Callable[[], Any] | None = None,
) -> str:
    """Export unified layered 1:1 mm AutoCAD R2010 `.dxf` (`Ban_Ve_MEP_AutoCAD.dxf`) covering E / M / P."""
    os.makedirs(out_dir, exist_ok=True)
    work_spec = copy.deepcopy(spec)
    if not work_spec.get("hvac_system"):
        work_spec = route_building_hvac(work_spec)

    if callable(init_doc_fn):
        doc = init_doc_fn()
    else:
        doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    _ensure_layers(doc)
    msp = doc.modelspace()

    site = work_spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    site_poly = site.get("polygon_mm") or [[0.0, 0.0], [W, 0.0], [W, D], [0.0, D]]
    grids = work_spec.get("grids") or {}
    storeys = [s for s in (work_spec.get("storeys") or []) if not s.get("is_roof")]
    if not storeys:
        storeys = list(work_spec.get("storeys") or [{"id": "F1", "name": "Tầng 1"}])

    x_step = W + 3500.0
    y_step = D + 5500.0

    # -------- Row 0: Electrical (Lighting, Switch Arcs, Power, Panels, ELV, Earthing & Lightning) --------
    oy_e = 0.0
    msp.add_text("PHAN DIEN & ELV (E101-E114)", dxfattribs={"layer": "A-TITL", "height": 340}).set_placement((-2600.0, oy_e + D * 0.5))
    elv_doc = work_spec.get("elec_elv") or {}
    sub_devs = work_spec.get("subsystem_devices") or []
    sub_runs = work_spec.get("subsystem_runs") or []

    for s_idx, st in enumerate(storeys):
        sid = str(st["id"])
        ox = s_idx * x_step
        _draw_storey_base(msp, work_spec, sid, ox, oy_e, f"DIEN & ELV - {sid}", W, D, site_poly, grids)

        for pnl in work_spec.get("elec_panels") or []:
            if pnl.get("storey_id") != sid:
                continue
            px, py = float(pnl["pos_mm"][0]), float(pnl["pos_mm"][1])
            msp.add_lwpolyline(
                [(ox + px - 220.0, oy_e + py - 120.0), (ox + px + 220.0, oy_e + py - 120.0),
                 (ox + px + 220.0, oy_e + py + 120.0), (ox + px - 220.0, oy_e + py + 120.0)],
                close=True,
                dxfattribs={"layer": "E-PANEL"},
            )
            msp.add_text(str(pnl.get("id") or "DB"), dxfattribs={"layer": "E-PANEL", "height": 130}).set_placement((ox + px + 240.0, oy_e + py - 40.0))

        st_devs = [d for d in (work_spec.get("elec_devices") or []) if d.get("storey_id") == sid]
        lights_by_group: dict[int, list[dict[str, Any]]] = {}
        switches: list[dict[str, Any]] = []
        for dv in st_devs:
            dx, dy = float(dv["pos_mm"][0]), float(dv["pos_mm"][1])
            kind = str(dv.get("kind") or "")
            if kind in ("LED_DOWNLIGHT", "SWITCH"):
                msp.add_circle((ox + dx, oy_e + dy), 110.0, dxfattribs={"layer": "E-LIGHT"})
                if kind == "LED_DOWNLIGHT" and isinstance(dv.get("switch_group"), int):
                    lights_by_group.setdefault(int(dv["switch_group"]), []).append(dv)
                elif kind == "SWITCH":
                    switches.append(dv)
            else:
                msp.add_lwpolyline(
                    [(ox + dx - 110.0, oy_e + dy - 80.0), (ox + dx + 110.0, oy_e + dy - 80.0),
                     (ox + dx + 110.0, oy_e + dy + 80.0), (ox + dx - 110.0, oy_e + dy + 80.0)],
                    close=True,
                    dxfattribs={"layer": "E-POWER"},
                )
                mh = int(dv.get("mounting_height_mm") or 400)
                msp.add_text(f"H=+{mh}", dxfattribs={"layer": "E-POWER", "height": 85}).set_placement((ox + dx + 130.0, oy_e + dy - 30.0))

        # Switch-to-light curved arc wiring (`E-SWITCH-ARC`)
        for sw in switches:
            sx, sy = float(sw["pos_mm"][0]), float(sw["pos_mm"][1])
            for grp_id in sw.get("controls_groups") or []:
                grp_lights = lights_by_group.get(int(grp_id)) or []
                if not grp_lights:
                    continue
                # Chain switch -> first light -> remaining lights with subtle 0.22 bulge curve
                chain = [(ox + sx, oy_e + sy)] + [(ox + float(ld["pos_mm"][0]), oy_e + float(ld["pos_mm"][1])) for ld in grp_lights]
                for idx_c in range(len(chain) - 1):
                    p_a, p_b = chain[idx_c], chain[idx_c + 1]
                    msp.add_lwpolyline(
                        [(p_a[0], p_a[1], 0.0, 0.0, 0.22), (p_b[0], p_b[1], 0.0, 0.0, 0.0)],
                        format="xyseb",
                        dxfattribs={"layer": "E-SWITCH-ARC"},
                    )

        for er in work_spec.get("elec_runs") or []:
            if er.get("storey_id") != sid:
                continue
            lyr = "E-LIGHT" if er.get("circuit_type") == "LIGHT" else "E-POWER"
            msp.add_line(
                (ox + float(er["start_mm"][0]), oy_e + float(er["start_mm"][1])),
                (ox + float(er["end_mm"][0]), oy_e + float(er["end_mm"][1])),
                dxfattribs={"layer": lyr},
            )

        for edv in elv_doc.get("devices") or []:
            if edv.get("storey_id") != sid:
                continue
            ex_d, ey_d = float(edv["pos_mm"][0]), float(edv["pos_mm"][1])
            msp.add_circle((ox + ex_d, oy_e + ey_d), 95.0, dxfattribs={"layer": "E-ELV"})
            msp.add_text(str(edv.get("kind") or "ELV")[:8], dxfattribs={"layer": "E-ELV", "height": 85}).set_placement((ox + ex_d + 115.0, oy_e + ey_d))

        for sdv in sub_devs:
            if sdv.get("storey_id") != sid:
                continue
            sub_id = str(sdv.get("subsystem_id") or "").lower()
            if "light" in sub_id or "earth" in sub_id:
                lyr_s = "E-LIGHTNING" if "light" in sub_id else "E-GROUND"
            elif "elv" in sub_id or "fire" in sub_id:
                lyr_s = "E-ELV"
            else:
                continue
            sx_d, sy_d = float(sdv["pos_mm"][0]), float(sdv["pos_mm"][1])
            msp.add_circle((ox + sx_d, oy_e + sy_d), 100.0, dxfattribs={"layer": lyr_s})

        for srn in sub_runs:
            if srn.get("storey_id") != sid:
                continue
            sub_id = str(srn.get("subsystem_id") or "").lower()
            lyr_r = "E-LIGHTNING" if "light" in sub_id else ("E-GROUND" if "earth" in sub_id else ("E-ELV" if ("elv" in sub_id or "fire" in sub_id) else None))
            if lyr_r:
                msp.add_line(
                    (ox + float(srn["start_mm"][0]), oy_e + float(srn["start_mm"][1])),
                    (ox + float(srn["end_mm"][0]), oy_e + float(srn["end_mm"][1])),
                    dxfattribs={"layer": lyr_r},
                )

    # Earthing & Lightning Bay to the right of Electrical row
    el_bay_ox = len(storeys) * x_step
    msp.add_text("TIEP DIA TN-S R<=4 OHM (E109) & CHONG SET MAI (E110)", dxfattribs={"layer": "E-GROUND", "height": 180}).set_placement((el_bay_ox, oy_e + D * 0.5 + 400.0))
    msp.add_line((el_bay_ox, oy_e + D * 0.5), (el_bay_ox + 3200.0, oy_e + D * 0.5), dxfattribs={"layer": "E-GROUND"})
    msp.add_text("KIM THU SET D42 L=3000 + CAP DONG M50", dxfattribs={"layer": "E-LIGHTNING", "height": 160}).set_placement((el_bay_ox, oy_e + D * 0.5 - 450.0))

    # -------- Row 1: HVAC (ID/OD, Copper Refrigerant, Condensate, Exhaust Ducts & Grilles) --------
    oy_m = y_step
    hv = work_spec.get("hvac_system") or {}
    msp.add_text("PHAN DIEU HOA THONG GIO (M101-M104)", dxfattribs={"layer": "A-TITL", "height": 340}).set_placement((-2600.0, oy_m + D * 0.5))
    for s_idx, st in enumerate(storeys):
        sid = str(st["id"])
        ox = s_idx * x_step
        _draw_storey_base(msp, work_spec, sid, ox, oy_m, f"DIEU HOA & THONG GIO - {sid}", W, D, site_poly, grids)

        for iu in hv.get("indoor_units") or []:
            if iu.get("storey_id") != sid:
                continue
            ix, iy = float(iu["pos_mm"][0]), float(iu["pos_mm"][1])
            msp.add_lwpolyline(
                [(ox + ix - 420.0, oy_m + iy - 130.0), (ox + ix + 420.0, oy_m + iy - 130.0),
                 (ox + ix + 420.0, oy_m + iy + 130.0), (ox + ix - 420.0, oy_m + iy + 130.0)],
                close=True,
                dxfattribs={"layer": "M-HVAC-ID"},
            )
            msp.add_text(f"{iu.get('tag', 'ID')} ({iu.get('btu_h', 9000)}BTU)", dxfattribs={"layer": "M-HVAC-ID", "height": 95}).set_placement((ox + ix - 400.0, oy_m + iy + 170.0))

        for ou in hv.get("outdoor_units") or []:
            if ou.get("storey_id") != sid:
                continue
            ux, uy = float(ou["pos_mm"][0]), float(ou["pos_mm"][1])
            msp.add_lwpolyline(
                [(ox + ux - 390.0, oy_m + uy - 160.0), (ox + ux + 390.0, oy_m + uy - 160.0),
                 (ox + ux + 390.0, oy_m + uy + 160.0), (ox + ux - 390.0, oy_m + uy + 160.0)],
                close=True,
                dxfattribs={"layer": "M-HVAC-OD"},
            )
            msp.add_text(str(ou.get("tag") or "OD"), dxfattribs={"layer": "M-HVAC-OD", "height": 95}).set_placement((ox + ux - 360.0, oy_m + uy - 280.0))

        for bucket_k, lyr_m in (
            ("copper_runs", "M-COPPER"),
            ("condensate_runs", "M-CONDENSATE"),
            ("exhaust_ducts", "M-EXHAUST-DUCT"),
        ):
            for r in hv.get(bucket_k) or []:
                if r.get("storey_id") != sid:
                    continue
                msp.add_line(
                    (ox + float(r["start_mm"][0]), oy_m + float(r["start_mm"][1])),
                    (ox + float(r["end_mm"][0]), oy_m + float(r["end_mm"][1])),
                    dxfattribs={"layer": lyr_m},
                )

        for g in hv.get("grilles") or []:
            if g.get("storey_id") != sid:
                continue
            gx, gy = float(g["pos_mm"][0]), float(g["pos_mm"][1])
            msp.add_lwpolyline(
                [(ox + gx - 125.0, oy_m + gy - 125.0), (ox + gx + 125.0, oy_m + gy - 125.0),
                 (ox + gx + 125.0, oy_m + gy + 125.0), (ox + gx - 125.0, oy_m + gy + 125.0)],
                close=True,
                dxfattribs={"layer": "M-GRILLE"},
            )
            msp.add_line((ox + gx - 125.0, oy_m + gy - 125.0), (ox + gx + 125.0, oy_m + gy + 125.0), dxfattribs={"layer": "M-GRILLE"})

    # -------- Row 2: Plumbing Drainage & Row 3: Plumbing Supply --------
    oy_pd = 2.0 * y_step
    oy_ps = 3.0 * y_step
    msp.add_text("PHAN THOAT NUOC (P102-P105)", dxfattribs={"layer": "A-TITL", "height": 340}).set_placement((-2600.0, oy_pd + D * 0.5))
    msp.add_text("PHAN CAP NUOC (P107-P110)", dxfattribs={"layer": "A-TITL", "height": 340}).set_placement((-2600.0, oy_ps + D * 0.5))

    for s_idx, st in enumerate(storeys):
        sid = str(st["id"])
        ox = s_idx * x_step
        _draw_storey_base(msp, work_spec, sid, ox, oy_pd, f"THOAT NUOC - {sid}", W, D, site_poly, grids)
        _draw_storey_base(msp, work_spec, sid, ox, oy_ps, f"CAP NUOC - {sid}", W, D, site_poly, grids)

        for run in work_spec.get("mep_runs") or []:
            if run.get("storey_id") != sid:
                continue
            sys_u = str(run.get("system") or "").upper()
            p1, p2 = run.get("start_mm") or [0, 0, 0], run.get("end_mm") or [0, 0, 0]
            if any(k in sys_u for k in ("CW", "HW", "WATER", "PUMP", "MUNICIPAL")):
                lyr_p = "P-HW" if "HW" in sys_u else "P-CW"
                msp.add_line((ox + float(p1[0]), oy_ps + float(p1[1])), (ox + float(p2[0]), oy_ps + float(p2[1])), dxfattribs={"layer": lyr_p})
            else:
                lyr_p = "P-VENT" if "VENT" in sys_u else ("P-SOIL" if "SOIL" in sys_u else "P-WASTE")
                msp.add_line((ox + float(p1[0]), oy_pd + float(p1[1])), (ox + float(p2[0]), oy_pd + float(p2[1])), dxfattribs={"layer": lyr_p})

        for slv in work_spec.get("mep_sleeves") or []:
            if slv.get("storey_id") != sid:
                continue
            sx, sy = float(slv["pos_mm"][0]), float(slv["pos_mm"][1])
            r_s = max(90.0, float(slv.get("sleeve_dn_mm") or 120.0) * 0.8)
            msp.add_circle((ox + sx, oy_pd + sy), r_s, dxfattribs={"layer": "P-SLEEVE"})

        for eq in work_spec.get("mep_equipment") or []:
            if eq.get("storey_id") != sid:
                continue
            ep = eq.get("pos_mm") or [0, 0, 0]
            es = eq.get("size_mm") or [500, 500, 500]
            ek = str(eq.get("kind") or "").upper()
            oy_eq = oy_pd if ek in ("SEPTIC_TANK", "MANHOLE", "GREASE_TRAP") else oy_ps
            x0_e, y0_e = ox + float(ep[0]) - float(es[0]) * 0.5, oy_eq + float(ep[1]) - float(es[1]) * 0.5
            msp.add_lwpolyline(
                [(x0_e, y0_e), (x0_e + float(es[0]), y0_e), (x0_e + float(es[0]), y0_e + float(es[1])), (x0_e, y0_e + float(es[1]))],
                close=True,
                dxfattribs={"layer": "P-EQUIP"},
            )
            msp.add_text(str(eq.get("id") or "EQ"), dxfattribs={"layer": "P-EQUIP", "height": 100}).set_placement((x0_e, y0_e - 150.0))

    dxf_path = os.path.join(out_dir, "Ban_Ve_MEP_AutoCAD.dxf")
    doc.saveas(dxf_path)
    return dxf_path


__all__ = ["generate_mep_cad_dxf"]
