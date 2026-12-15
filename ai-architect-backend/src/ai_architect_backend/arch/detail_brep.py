"""B-Rep Fabrication Details Generator (`build123d` -> `.step` + mass/bbox report) driven 100% dynamically by `DesignSpec`."""
import json
import os


def build_architectural_step_details(spec: dict, out_dir: str) -> list:
    """Compile architectural metal/timber/glass sub-assemblies present in `spec` into exact watertight B-Rep `.step` files."""
    try:
        from build123d import Align, Box, Compound, Pos, export_step
    except ImportError:
        return []

    os.makedirs(out_dir, exist_ok=True)
    W = float(spec["site"]["width_mm"])
    inner_w = max(1800.0, W - 600.0)
    generated = []

    def _save(label: str, solids: list, filename: str, material: str, density_g_cm3: float):
        comp = Compound(label=label, children=solids)
        fpath = os.path.join(out_dir, filename)
        export_step(comp, fpath)
        vol_mm3 = sum(abs(float(s.volume)) for s in solids)
        mass_kg = (vol_mm3 * 1e-3) * density_g_cm3 * 1e-3
        bb = comp.bounding_box()
        generated.append({
            "id": label,
            "file": fpath,
            "material": material,
            "parts_count": len(solids),
            "volume_cm3": round(vol_mm3 * 1e-3, 1),
            "estimated_mass_kg": round(mass_kg, 2),
            "bbox_mm": [round(float(bb.size.X), 1), round(float(bb.size.Y), 1), round(float(bb.size.Z), 1)],
        })

    for idx, fe in enumerate(spec.get("facade_elements") or [], start=1):
        kind = str(fe.get("kind") or "")
        mn = fe.get("bbox_min_mm") or [0, 0, 0]
        mx = fe.get("bbox_max_mm") or [W, 500, 1000]
        fw = max(600.0, float(mx[0] - mn[0]))
        fd = max(120.0, float(mx[1] - mn[1]))
        fh = max(120.0, float(mx[2] - mn[2]))
        sid = str(fe.get("storey_id") or f"F{idx}").lower()

        if kind in ("signage_planter", "signage_box", "planter_hedge"):
            sp_parts = [
                Pos(0, 0, 0) * Box(fw, fd, 60, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(0, 0, max(120.0, fh - 90.0)) * Box(fw, min(100.0, fd * 0.25), 60, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(0, fd - 25.0, 0) * Box(fw, 25, fh, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(-fw / 2.0 + 15.0, 0, 0) * Box(30, fd, fh, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(fw / 2.0 - 15.0, 0, 0) * Box(30, fd, fh, align=(Align.CENTER, Align.MIN, Align.MIN)),
            ]
            if fe.get("dentils", True):
                n_ribs = max(4, min(22, int(fw // 280)))
                for i in range(n_ribs):
                    xi = -fw / 2.0 + 120.0 + i * ((fw - 240.0) / max(1, n_ribs - 1))
                    sp_parts.append(Pos(xi, 0, -70) * Box(35, fd - 20.0, 70, align=(Align.CENTER, Align.MIN, Align.MIN)))
            if fe.get("has_planter", kind in ("signage_planter", "planter_hedge")) and fw > 500.0 and fd > 220.0:
                sp_parts.append(Pos(0, 60, fh * 0.55) * Box(fw - 220.0, fd - 120.0, fh * 0.38, align=(Align.CENTER, Align.MIN, Align.MIN)))
            _save(fe["id"], sp_parts, f"{sid}_{kind}.step", "galvanized_steel_and_cladding", 1.85)

        elif kind == "louver_screen":
            lv_parts = [
                Pos(0, 0, 0) * Box(fw, fd, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)),
                Pos(0, 0, max(100.0, fh - 50.0)) * Box(fw, fd, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            ]
            n_blades = max(4, int(fe.get("blades") or max(6, round(fw / 150.0))))
            for i in range(n_blades):
                xb = -fw / 2.0 + 50.0 + i * ((fw - 100.0) / max(1, n_blades - 1))
                lv_parts.append(Pos(xb, 0, 50) * Box(45, max(80.0, fd - 5.0), max(100.0, fh - 100.0), align=(Align.CENTER, Align.CENTER, Align.MIN)))
            _save(fe["id"], lv_parts, f"{sid}_louver_screen.step", "wpc_timber_over_steel_core", 1.65)

        elif kind == "pergola":
            pg_parts = [
                Pos(0, 0, 0) * Box(fw, 90, 150, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(0, max(200.0, fd - 90.0), 0) * Box(fw, 90, 150, align=(Align.CENTER, Align.MIN, Align.MIN)),
            ]
            n_raf = max(5, int(fe.get("rafters") or max(8, round(fw / 155.0))))
            for i in range(n_raf):
                xr = -fw / 2.0 + 45.0 + i * ((fw - 90.0) / max(1, n_raf - 1))
                pg_parts.append(Pos(xr, 30, 20) * Box(40, max(150.0, fd - 60.0), 110, align=(Align.CENTER, Align.MIN, Align.MIN)))
            _save(fe["id"], pg_parts, f"{sid}_pergola_canopy.step", "wpc_timber_over_steel_core", 1.65)

        elif kind == "pitched_roof":
            tr_parts = [
                Pos(0, 0, 0) * Box(fw, fd, 80, align=(Align.CENTER, Align.MIN, Align.MIN)),
                Pos(0, fd * 0.5, fh * 0.5) * Box(fw * 0.85, 120, max(120.0, fh * 0.8), align=(Align.CENTER, Align.CENTER, Align.CENTER)),
            ]
            _save(fe["id"], tr_parts, "roof_light_steel_truss.step", "light_gauge_galvanized_steel", 2.40)

    railings = spec.get("railings") or []
    if railings:
        rl0 = railings[0]
        rw = max(1200.0, float(rl0.get("length_mm") or inner_w))
        rh = max(900.0, float(rl0.get("height_mm") or 1100.0))
        rstyle = str(rl0.get("style") or "tempered_glass")
        if rstyle == "iron_baluster":
            ib_parts = [
                Pos(0, 0, 0) * Box(rw, 50, 40, align=(Align.CENTER, Align.CENTER, Align.MIN)),
                Pos(0, 0, rh - 45.0) * Box(rw, 55, 45, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            ]
            n_bars = max(8, int(rw // 125.0))
            for i in range(n_bars):
                xb = -rw / 2.0 + 40.0 + i * ((rw - 80.0) / max(1, n_bars - 1))
                ib_parts.append(Pos(xb, 0, 40) * Box(16, 16, rh - 85.0, align=(Align.CENTER, Align.CENTER, Align.MIN)))
            _save("BALUSTRADE_IRON_MODULE", ib_parts, "iron_balustrade_module.step", "powder_coated_steel", 7.85)
        else:
            gb_parts = [Pos(0, 0, 0) * Box(rw, 65, 95, align=(Align.CENTER, Align.CENTER, Align.MIN))]
            n_pan = max(2, int(round(rw / 1400.0)))
            panel_w = (rw - 15.0 * (n_pan - 1)) / n_pan
            for i in range(n_pan):
                xp = -rw / 2.0 + panel_w / 2.0 + i * (panel_w + 15.0)
                gb_parts.append(Pos(xp, 0, 40) * Box(panel_w, 12, rh - 40.0, align=(Align.CENTER, Align.CENTER, Align.MIN)))
            _save("BALUSTRADE_TEMPERED_GLASS_12MM", gb_parts, "glass_balustrade_module.step", "tempered_glass_and_ss304", 2.65)
    else:
        hr_parts = [
            Pos(0, 0, 900) * Box(2800, 50, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            Pos(-1200, 0, 0) * Box(40, 40, 900, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            Pos(0, 0, 0) * Box(40, 40, 900, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            Pos(1200, 0, 0) * Box(40, 40, 900, align=(Align.CENTER, Align.CENTER, Align.MIN)),
        ]
        _save("STAIR_HANDRAIL_MODULE", hr_parts, "stair_handrail_module.step", "oak_and_ss304", 1.95)

    manifest_path = os.path.join(out_dir, "step_details_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(generated, f, ensure_ascii=False, indent=2)
    return generated
