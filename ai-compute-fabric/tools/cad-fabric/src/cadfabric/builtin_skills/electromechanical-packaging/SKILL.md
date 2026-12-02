---
name: electromechanical-packaging
description: Packaging guidelines for PCB enclosures, electronics assemblies, sensors, motors, thermal vents, and connectors — standoff heights, keep-out zones, connector clearance windows, and NEMA/servo mounting patterns.
license: MIT
metadata:
  audience: both
---

# Electromechanical Packaging & PCB Enclosures

Use this skill when designing electronics cases, robotics sensor/controller pods, power supplies, motor mounts, or mechatronic assemblies containing PCBs and wiring.

## 1. PCB Standoffs & Keep-Out Zones

- **Mounting holes**: Use `M2.5` (`Ø2.7 mm` PCB hole, `5.5 mm` pad ring) or `M3` (`Ø3.2 mm` PCB hole, `6.5 mm` pad ring).
- **Clearances**:
  - Underside lead/SMD clearance beneath PCB (`standoff height`): `>= 3.0 mm` (`>= 5.0 mm` for through-hole solder tails).
  - Radial edge clearance from PCB outline to inner housing wall / ribs: `>= 1.5–2.5 mm`.
  - Top height clearance above tallest component (electrolytic caps, inductors, headers): `>= 2.0–4.0 mm`.
- Support PCB standoffs flush against enclosure bosses (`dist <= 0.05 mm`) and anchor PCB + fasteners via `rigid_bolted` or `rigid_flush`.

## 2. Connectors, Cables & Service Access

Leave dedicated tool/plug boot clearance on exterior walls around connectors:

| Interface | Panel Cutout Width × Height (mm) | External Boot Keep-Out (mm) | Internal Bend Radius (mm) |
|---|---|---|---|
| `USB-C` | `9.5 × 3.8` (recessed bezel `13 × 7.5`) | `>= 14 × 8` | `>= 18` |
| `Micro-USB` | `8.2 × 3.4` | `>= 12 × 7.5` | `>= 15` |
| `DC Barrel 5.5/2.1` | `Ø8.2` or `Ø11.2` panel nut | `>= Ø13` | `>= 20` |
| `JST-XH / PH` (internal) | — | `+4 mm` latch release above header | `>= 12–15` |
| `RJ45 Ethernet` | `16.2 × 13.8` | `>= 19 × 16` | `>= 25` |

## 3. Motors, Servos & Thermal Airflow

- **NEMA 17 stepper mount**: Face `42.3 × 42.3 mm`, pilot bore `Ø22.2 mm` (`+0.2 mm` clearance), 4× `M3` (`Ø3.4 mm`) on `31.0 × 31.0 mm` square (`43.84 mm` BCD).
- **NEMA 23 stepper mount**: Face `57.2 × 57.2 mm`, pilot bore `Ø38.3 mm`, 4× `M5` (`Ø5.5 mm`) on `47.14 × 47.14 mm` square.
- **Thermal & cooling**: Keep heatsink fin channels open parallel to airflow (`>= 10 mm` plenum clearance in front of cooling fans; vent slot width `2.5–3.5 mm` for finger-safe IP2X protection).
- Tag bought electronics (`PCB_*`, `MOTOR_*`, `FAN_*`, `CONNECTOR_*`, `BOLT_*`) in `meta["PURCHASED"]` and realistic materials (`PCB`/FR4, `aluminum`, `copper`, `abs`) in `meta["MATERIALS"]`.

