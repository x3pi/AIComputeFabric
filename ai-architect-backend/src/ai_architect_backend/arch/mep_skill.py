"""Runtime MEP BIM Engineering Expert Skill prompt injected into AI Architect LLM roles."""

MEP_BIM_ENGINEERING_SKILL_PROMPT = (
    "MEP BIM ENGINEERING EXPERT RULES (OpenBIM IFC4 · TCVN 4513/4474 · BS EN 806/12056 · TCVN 9206/IEC 60364):\n"
    "1. ZERO-GAP CONTINUITY: Every plumbing pipe must connect at 0mm gap from Municipal Meter -> Underground Cistern -> Transfer Pump -> Roof Tank -> Booster Pump/Solar Heater -> CW_MAIN/HW_MAIN -> Per-floor Steiner manifolds -> exact cold/hot/drain ports on every Toilet, Lavabo, Rain Shower, Kitchen Sink, and WC Water Heater, and from drains -> separated SOIL_STACK D110 (Septic 3-chamber -> Manhole -> Sewer) vs GREY_STACK D90 (Manhole) + VENT_STACK D60.\n"
    "2. NO HARDCODING & NO DOUBLE-Z: Always compute rough-in heights from storey elevation (`z_floor + rough_in_z`), never `z_floor + pos_mm[2]`. Always size mains via Hunter WSFU/DFU (`v <= 2.0 m/s`, gravity slope `i >= 2.0%`).\n"
    "3. COMPLETE WET ROOMS: Every WC >= 2.6 m² must include Toilet + Lavabo + Rain Shower (`SAN-SHOWER-RAIN-900`) placed collision-free inside room bounds and clear of door swings.\n"
    "4. ELECTRICAL & ELV: Enforce granular per-load circuits with RCBO 30mA on wet/socket/pump loads, 3-phase balancing (imbalance <= 15%), TN-S earthing R <= 4 Ohm, SPD Type 2, and ELV (Rack 6U, Wi-Fi 6, CCTV PoE, Intercom).\n"
    "5. VERIFY BEFORE REPORTING: Always rely on `bim_design_mep_plumbing_network`, `bim_verify_mep_continuity_and_hydraulics`, `bim_design_mep_electrical_elv`, `bim_check_mep_clashes`, and `bim_fix_mep_clashes`.\n"
)
