"""B-Rep Fabrication Details Generator (`build123d` -> `.step` + mass/bbox report) for Architectural Metal/Timber Elements."""
import json
import os


def build_architectural_step_details(spec: dict, out_dir: str) -> list:
    """Compile custom architectural fabrication sub-assemblies into exact watertight B-Rep `.step` files:
      1. `F1_signage_planter_box.step` — Cantilevered steel frame + timber cladding + waterproof planter trough
      2. `F4_vertical_louver_screen.step` — Galvanized RHS frame + vertical timber-composite sun-shading louvers
      3. `F4_pergola_canopy.step` — Rooftop terrace pergola rafters + main beams
      4. `glass_balustrade_module.step` — 12mm tempered glass balustrade + stainless U-channel base shoe
    """
    from build123d import Align, Box, Compound, Pos, export_step

    os.makedirs(out_dir, exist_ok=True)
    W = float(spec["site"]["width_mm"])
    inner_w = max(2000.0, W - 600.0)
    generated = []

    def _save(label: str, solids: list, filename: str, material: str, density_g_cm3: float):
        comp = Compound(label=label, children=solids)
        fpath = os.path.join(out_dir, filename)
        export_step(comp, fpath)
        vol_mm3 = sum(abs(float(s.volume)) for s in solids)
        mass_kg = (vol_mm3 * 1e-3) * density_g_cm3 * 1e-3
        bb = comp.bounding_box()
        info = {
            "id": label,
            "file": fpath,
            "material": material,
            "parts_count": len(solids),
            "volume_cm3": round(vol_mm3 * 1e-3, 1),
            "estimated_mass_kg": round(mass_kg, 2),
            "bbox_mm": [round(float(bb.size.X), 1), round(float(bb.size.Y), 1), round(float(bb.size.Z), 1)],
        }
        generated.append(info)

    # 1. Signage + Planter Box (Ground/F2 band: full width 5000mm x 550mm projection x 1050mm height)
    sp_parts = []
    # Rear & front RHS steel frame rails
    sp_parts.append(Pos(0, 0, 0) * Box(W, 520, 60, align=(Align.CENTER, Align.MIN, Align.MIN)))
    sp_parts.append(Pos(0, 0, 960) * Box(W, 80, 60, align=(Align.CENTER, Align.MIN, Align.MIN)))
    # Bottom corbel ribs (18 ribs visible under signage box in reference photo!)
    for i in range(18):
        xi = -W / 2.0 + 140.0 + i * ((W - 280.0) / 17.0)
        sp_parts.append(Pos(xi, 0, -70) * Box(35, 500, 70, align=(Align.CENTER, Align.MIN, Align.MIN)))
    # Front timber fascia cladding + side returns + recessed border frame
    sp_parts.append(Pos(0, 500, 0) * Box(W, 25, 1020, align=(Align.CENTER, Align.MIN, Align.MIN)))
    sp_parts.append(Pos(-W / 2.0 + 15, 0, 0) * Box(30, 525, 1020, align=(Align.CENTER, Align.MIN, Align.MIN)))
    sp_parts.append(Pos(W / 2.0 - 15, 0, 0) * Box(30, 525, 1020, align=(Align.CENTER, Align.MIN, Align.MIN)))
    # Waterproof FRP planter trough inside top half
    sp_parts.append(Pos(0, 80, 620) * Box(W - 240, 380, 360, align=(Align.CENTER, Align.MIN, Align.MIN)))
    _save("FACADE_SIGNAGE_PLANTER", sp_parts, "F1_signage_planter_box.step", "galvanized_steel_and_wpc_timber", 1.85)

    # 2. Floor 4 Right Vertical Timber Louver Screen (~2450mm wide x 3350mm tall, 16 vertical blades 55x130mm)
    lv_w = W * 0.50
    lv_parts = [
        Pos(0, 0, 0) * Box(lv_w, 130, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)),
        Pos(0, 0, 3300) * Box(lv_w, 130, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)),
    ]
    n_blades = 16
    for i in range(n_blades):
        xb = -lv_w / 2.0 + 60.0 + i * ((lv_w - 120.0) / (n_blades - 1))
        lv_parts.append(Pos(xb, 0, 50) * Box(48, 125, 3250, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    _save("FACADE_F4_VERTICAL_LOUVERS", lv_parts, "F4_vertical_louver_screen.step", "wpc_timber_over_steel_core", 1.65)

    # 3. Floor 4 Left Terrace Timber Pergola Canopy (~2350mm wide x 1650mm projection)
    pg_w = W * 0.46
    pg_parts = [
        Pos(0, 0, 0) * Box(pg_w, 90, 150, align=(Align.CENTER, Align.MIN, Align.MIN)),
        Pos(0, 1560, 0) * Box(pg_w, 90, 150, align=(Align.CENTER, Align.MIN, Align.MIN)),
    ]
    n_rafters = 15
    for i in range(n_rafters):
        xr = -pg_w / 2.0 + 50.0 + i * ((pg_w - 100.0) / (n_rafters - 1))
        pg_parts.append(Pos(xr, 40, 20) * Box(42, 1570, 110, align=(Align.CENTER, Align.MIN, Align.MIN)))
    _save("FACADE_F4_PERGOLA_CANOPY", pg_parts, "F4_pergola_canopy.step", "wpc_timber_over_steel_core", 1.65)

    # 4. Frameless Tempered Glass Balustrade Assembly (3 panels + stainless steel base shoe)
    gb_parts = [Pos(0, 0, 0) * Box(inner_w, 65, 95, align=(Align.CENTER, Align.CENTER, Align.MIN))]
    panel_w = (inner_w - 30.0) / 3.0
    for i in range(3):
        xp = -inner_w / 2.0 + panel_w / 2.0 + i * (panel_w + 15.0)
        gb_parts.append(Pos(xp, 0, 40) * Box(panel_w, 12, 1060, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    _save("BALUSTRADE_TEMPERED_GLASS_12MM", gb_parts, "glass_balustrade_module.step", "tempered_glass_and_ss304", 2.65)

    manifest_path = os.path.join(out_dir, "step_details_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(generated, f, ensure_ascii=False, indent=2)
    return generated

