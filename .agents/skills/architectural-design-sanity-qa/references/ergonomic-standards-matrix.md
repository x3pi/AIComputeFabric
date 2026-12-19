# Ergonomic & Spatial Standards Matrix (mm)

Consolidated metric reference distilled from **NKBA** (National Kitchen & Bath Association), **Neufert *Architects' Data***, **ISO 21542 / ADA**, **Solibri (`SOL/176` & `SOL/208`)**, and **QCVN 04:2021 / QCVN 10:2014/BXD**. Use these numbers when configuring constraints, auditing `design_spec.json`, or resolving tight-lot trade-offs.

## 1. Kitchen & Dining (`NKBA` + Compact VN Residential)

| Metric | Standard / Recommended | Compact VN Floor (`S7` Hard Floor) | Source |
| :--- | :---: | :---: | :--- |
| Work aisle (1 cook: cabinet ↔ island) | `1067 mm` (42") | `>= 750 mm` (`900 mm` solver target) | NKBA |
| Work aisle (2+ cooks) | `1219 mm` (48") | `>= 900 mm` | NKBA |
| Non-work walkway past island | `914 mm` (36") | `>= 650 mm` | NKBA |
| Cooktop rear safety overhang (on island) | `>= 229 mm` (9") | `>= 229 mm` | NKBA |
| Knee space depth (bar stools) | `305–381 mm` | `>= 300 mm` | NKBA |
| Dining chair pull-out (no traffic behind) | `914 mm` (36") | `>= 650 mm` | NKBA / Neufert |
| Dining chair pass-through (walk behind seated) | `1118–1524 mm` | `>= 750 mm` | NKBA / Neufert |
| Table width per diner | `600 mm` | `>= 550 mm` | Neufert |

## 2. Bathroom / WC (`NKBA` + `IRC` + `QCVN 04/10`)

| Metric | Recommended | Hard Minimum | Source |
| :--- | :---: | :---: | :--- |
| Toilet centerline to side wall / vanity | `457 mm` (18") | `>= 380 mm` (`185 mm` side pad) | NKBA / TCVN |
| Clear space in front of toilet | `762 mm` (30") | `>= 520 mm` (`533 mm` IRC) | NKBA / IRC |
| Clear space in front of vanity/basin | `762 mm` | `>= 500 mm` | NKBA |
| Shower interior footprint | `914 × 914 mm` | `>= 850 × 850 mm` | NKBA |
| Clear approach outside shower door | `762 mm` (30") | `>= 520 mm` (`610 mm` pref.) | NKBA |
| WC minimum clear room width | `1500 mm` | `>= 1100 mm` | `S6` |
| WC ceiling clear height | `>= 2400 mm` | `>= 2300 mm` | QCVN 04:2021 |
| WC door clear width (accessible / standard) | `900 mm` | `>= 800 mm` (`QCVN 10`) / `750 mm` | QCVN 10:2014 |

## 3. Bedroom & Wardrobe (`Neufert` + `QCVN 04:2021`)

| Metric | Recommended | Hard Minimum | Source |
| :--- | :---: | :---: | :--- |
| Bedroom floor area | `>= 12.0 m²` | `>= 9.0 m²` (warn `< 9`, error `< 7`) | QCVN 04:2021 |
| Habitable ceiling clear height | `>= 2800 mm` | `>= 2600 mm` | QCVN 04:2021 |
| Natural daylight & ventilation | Direct exterior window | Mandatory on habitable bedrooms | QCVN 04:2021 |
| Bedside walkway | `750–900 mm` | `>= 550 mm` (`600 mm` Neufert) | Neufert |
| Wardrobe depth | `600 mm` | `580 mm` | Neufert |
| Wardrobe front clearance | `900–1050 mm` | `>= 550 mm` (`650 mm` solver target) | Neufert |
| Step-down hierarchy | `DOUBLE 1.8m` → `QUEEN 1.6m` → `SINGLE 1.2m` | Never clip nightstands outside room | `bim_families` |

## 4. Living Room & Ergonomic Sightlines (`Neufert`)

| Metric | Recommended | Hard Floor | Source |
| :--- | :---: | :---: | :--- |
| Sofa-to-coffee-table reach gap | `380–460 mm` | `>= 350 mm` (zero chaise self-clip!) | Neufert |
| TV viewing distance (`tv_console` ↔ `sofa`) | `1800–3000 mm` (30°–40° FOV) | `>= 1500 mm` (warn below) | Neufert |
| TV sightline obstruction | Clear `LineString` | `0` objects `h >= 1100 mm` intersecting | `S8` |
| Primary corridor / passage | `900–1200 mm` | `>= 850 mm` (two-person `1100–1200 mm`) | Neufert |

## 5. Doors, Swings & Universal Accessibility (`Solibri` + `ISO 21542` + `ADA`)

| Metric | Standard | Barrier-Free / `elderly_friendly=True` | Source |
| :--- | :---: | :---: | :--- |
| Door-to-TRUE-3D-furniture overlap | `<= 0.004 m²` (`0.0` solver goal) | `0.0 m²` | Solibri `SOL/208` / `S4` |
| Door-to-door 90° swept-arc overlap | `<= 0.012 m²` | `0.0 m²` | Solibri `SOL/176` / `S4` |
| Door-to-stair-well overlap | `<= 0.010 m²` | `0.0 m²` | `S4` |
| Sliding door inward clear band | `>= 550 mm` | `>= 550 mm` | `S4` |
| Multi-panel wide door (`> 1600 mm`) | Twin leaf sectors + `650 mm` band | Twin leaf sectors + `650 mm` band | `S4` |
| Latch-side clearance (tall `h >= 1600 mm`) | `>= 220 mm` × `450 mm` (warn) | `>= 450 mm` × `450 mm` (error) | Solibri `SOL/208` / ISO 21542 |
| Pull-side perpendicular depth | `900–1200 mm` | `1500–1525 mm` | ISO 21542 / ADA |
| Wheelchair 360° turning circle | Optional | **`Ø1500 mm`** clear on `F1` living/bed | ISO 21542 / QCVN 10 |
| Hinge orientation | Corner-hugging (toward closer perp. wall) | Corner-hugging + inward `swing_dir` | `optimize_door_swings` |

## 6. Multi-Storey Vertical Hygiene

- Stack wet rooms (`wc`) vertically above wet rooms / `utility` shafts — **NEVER** stack a `wc` above a ground-floor kitchen cooktop/cabinet or ancestral altar (`WC_STACKED_OVER_KITCHEN_OR_ALTAR`, overlap `> 0.20 m²`).
- Zero sealed unallocated dead voids (`>= 0.35 m²`, `min(dx, dy) >= 240 mm`) inside building envelopes (`S5`).
