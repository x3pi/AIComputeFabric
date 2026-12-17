---
name: mep-bim-engineering
description: OpenBIM IFC4 MEP Engineering Expert methodology for water supply, hot water, separated soil/grey drainage, anti-siphon venting, electrical panelboards/3-phase balancing, ELV, and 0mm-gap port-to-port 3D pipe continuity (TCVN 4513/4474, BS EN 806/12056, TCVN 9206/IEC 60364). Always activate when designing, auditing, routing, or debugging plumbing, sanitary fixtures, tanks, pumps, septic systems, electrical circuits, or MEP-structure clashes via `ai-architect-mcp`.
---

# OpenBIM IFC4 MEP Engineering Expert Skill

## 1. Non-Negotiable Engineering Invariants (Zero Hardcoding)
1. **0mm Port-to-Port Continuity ("Nối liền mạch 100%")**:
   - Every pipe segment MUST physically meet its upstream and downstream equipment/fixture port at exact `(x, y, z)` coordinates (`gap <= 30mm`, target `0.0mm`).
   - **Never add `fx["pos_mm"][2]` to `storey["elevation_mm"]`** — `fx["pos_mm"][2]` already stores world Z. Always anchor rough-in ports strictly to `z_floor + rough_in_height_mm`:
     - Bồn cầu (`TOILET`): Cold `+250mm` (`DN20`, `-120mm` lateral), Soil Drain `0mm` (`D110`, rough-in 300mm).
     - Lavabo (`BASIN`): Cold/Hot `+520mm` (`DN20`, `±75mm`), Grey Drain `0mm` (`D60`).
     - Vòi sen tắm (`SHOWER`): Cold/Hot mixer `+1050mm` (`DN20`, `±75mm`), Floor Drain `0mm` (`D60`).
     - Bồn tắm (`BATHTUB`): Cold/Hot `+650mm` (`DN20`, `±75mm`), Drain `0mm` (`D60`).
     - Chậu rửa bếp (`KITCHEN`): Cold/Hot `+500mm` (`DN20`, `±75mm`), Grey Drain `0mm` (`D60`).
     - Bình nóng lạnh WC (`WH-*`): Cold/Hot `+2050mm` (`DN20`, `±75mm`), tied into floor CW & HW manifolds.
   - Always bridge rectilinear A* grid waypoints (`100mm` grid) back to exact float port coordinates orthogonally so grid rounding never leaves floating 30–50mm stubs.
   - Whenever `bim_fix_mep_clashes` shifts a horizontal pipe's Z elevation below a beam soffit, always re-snap every attached vertical riser/drop endpoint to the new Z so continuity remains `100%`.

2. **Complete Wet-Room Sanitary Trio (Collision-Free)**:
   - Every WC / bathroom space with area `>= 2.6 m²` and `min(W, D) >= 1350mm` MUST have a complete collision-free trio: **Bồn cầu (`SAN-TOILET-1PC-305`) + Lavabo (`SAN-BASIN-CABINET-600`) + Vòi sen tắm (`SAN-SHOWER-RAIN-900`)** placed via Shapely containment & door-swing checks (`bim_validate_spatial_layout` -> 0 errors).

3. **Full Water Supply & Drainage Chains (TCVN 4513:1988 / BS EN 806-3 & TCVN 4474:1987 / BS EN 12056-2)**:
   - **Cold Supply Loop**: Municipal Main (`y=0`) -> Water Meter -> Underground Cistern (`TANK-UG-01`) -> Suction + Check Valve -> Transfer Pump (`PUMP-TRF-01`) -> `PUMP_RISER` -> Roof Tank (`TANK-ROOF-01`) -> Inverter Booster Pump (`PUMP-BST-01`) -> `CW_MAIN` -> Per-floor 1-Steiner Manifold -> Exact drops to every sanitary/kitchen fixture & `WH-*`.
   - **Hot Supply Loop**: `TANK-ROOF-01` -> Solar Water Heater (`HEATER-SOLAR-01`) -> `HW_MAIN` (PPR PN20) -> Per-floor Hot Manifold -> Exact drops to `WH-*`, Basins, Showers, Bathtubs & Kitchen sinks.
   - **Separated Gravity Drainage & Venting (`i = 2.0%` monotonic slope)**:
     - **Black/Soil Water**: Toilets (`D110`) -> Slab Sleeve (`D150`) -> Sloped `SOIL_DRAIN` -> `SOIL_STACK` (`D110`) -> 3-Chamber Septic Tank (`SEPTIC-3C-01`: 50% Chứa / 25% Lắng / 25% Lọc) -> Inspection Manhole (`MANHOLE-01`) -> Municipal Sewer (`SEWER_OUT` `D140`).
     - **Grey Water**: Basins, Showers, Bathtubs, Kitchen (`D60/D90`) -> Sloped `GREY_DRAIN` -> `GREY_STACK` (`D90`) -> `MANHOLE-01` (strictly bypassing the septic tank!).
     - **Anti-Siphon Venting**: `SEPTIC-3C-01` top vent port + per-floor `VENT_BRANCH` (`SOIL_STACK <-> VENT_STACK`) -> `VENT_STACK` (`D60`) terminating `+700mm` above roof parapet.

4. **Hunter Fixture Units (`WSFU` / `DFU`) Hydraulic Sizing**:
   - Compute total `WSFU` and `DFU` directly from placed catalog fixtures (no fixed hardcoded pipe sizes).
   - Size supply mains via Hunter peak demand (`Q_peak = 0.20 * sqrt(WSFU)` L/s) keeping PPR water velocity `v <= 2.0 m/s` (target `<= 1.8 m/s`).
   - Size drainage stacks & branches by `DFU` (`D110/D140` soil, `D60/D90/D110` grey) at minimum slope `2.0%`.

5. **OpenBIM IFC4 Native Compliance**:
   - Group plumbing equipment, pipes, fittings under `IfcDistributionSystem` (`SYS_PLUMBING_WATER_AND_DRAIN`).
   - Attach typed `IfcDistributionPort` (`SOURCE` / `SINK`) to every sanitary fixture and equipment unit (`IfcTank`, `IfcPump`, `IfcBoiler`, `IfcInterceptor`), physically linked to adjacent `IfcPipeSegment` ports via `IfcRelConnectsPorts`.
   - Attach `Pset_CustomPlumbingDesign` (`FixtureUnits_WSFU`, `DischargeUnits_DFU`, `DesignFlowRate_Ls`, `PipeSizingStandard`).

6. **Electrical & ELV Standards (TCVN 9206 / IEC 60364)**:
   - Granular panelboards (`MSB`, `DB-F1..Fn`, `DB-PUMP/ROOF`) with dedicated RCBO 30mA protection on all wet/socket/water-heater circuits (`-WC`, `-S1`, `-K1`, `-WM`, `-RSV`, `RF-P1`, `RF-P2`, `RF-SL`).
   - Balance 3-phase loads across `L1 / L2 / L3` so phase imbalance `<= 15%`.
   - Include TN-S earthing (`R <= 4 Ohm`), SPD Type 2, and ELV (Rack 6U, Wi-Fi 6 APs, RJ45, CCTV PoE, Video Intercom).

## 2. Standard MCP Engineering Workflow
Execute tools in this exact closed loop whenever designing or auditing building MEP:

1. **Design / Reroute Full Water Network**: Call `bim_design_mep_plumbing_network` to complete missing WC showers, size pipes via Hunter WSFU/DFU, route 0mm-gap pipes & equipment, and rebuild IFC4/GLB/QTO.
2. **Design / Update Electrical & ELV**: Call `bim_design_mep_electrical_elv` to synthesize granular MCB/RCBO schedules, 3-phase balancing, `DB-PUMP/ROOF`, and ELV devices.
3. **Verify 3D Continuity & Hydraulics**: Call `bim_verify_mep_continuity_and_hydraulics` and confirm `continuous == true`, `disconnected_equipment == []`, `disconnected_fixtures == []`, `sky_pipes == []`, `velocity_ok == true`, and `slope_ok == true`.
4. **Clash Detection & Safe Resolution**: Call `bim_check_mep_clashes`; if `hard_count > 0`, call `bim_fix_mep_clashes` and re-run `bim_verify_mep_continuity_and_hydraulics` to confirm 0 clashes AND 100% preserved pipe continuity.
5. **Validate Spatial & QA Gates**: Call `bim_validate_spatial_layout` and `bim_run_qa_gates` to confirm 0 WC fixture overlaps and 100% OpenBIM QA compliance, then export deliverables via `bim_export_drawings_and_handover`.
