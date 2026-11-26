# Task: design a TWO-STAGE spur gear reducer (assembly, millimetres)

## Duty
Input: P = 0.75 kW at n1 = 1400 rpm. Total reduction ratio i = n1/n3 = 10 (allowed error +-3 %). Required bearing life 20000 h.
You choose modules, tooth numbers, face widths, shaft diameters, bearings, keys, spacers, positions and the housing. All three shaft axes are parallel to +Z.

## Parts
Each ONE valid solid with exactly these labels:
shaft_in, shaft_mid, shaft_out, gear_1, gear_2, gear_3, gear_4, key_1, key_2, key_3, key_4,
bearing_in_a, bearing_in_b, bearing_mid_a, bearing_mid_b, bearing_out_a, bearing_out_b, housing_base, housing_cover,
plus any number of spacer rings labelled spacer_<name> (each coaxial with one shaft).
Stage 1: gear_1 (pinion, on shaft_in) drives gear_2 (wheel, on shaft_mid). Stage 2: gear_3 (pinion, on shaft_mid) drives gear_4 (wheel, on shaft_out). key_i belongs to gear_i.

## Declared design (module-level variable in your file, must match the geometry)
```python
PARAMS = {
  "stage1": {"module": 2.0, "z_pinion": 20, "z_wheel": 60, "face_width": 18.0, "z_center": 0.0},   # example values only
  "stage2": {"module": 2.0, "z_pinion": 20, "z_wheel": 60, "face_width": 18.0, "z_center": 25.0},
  "axes": {"in": [0.0, 0.0], "mid": [80.0, 0.0], "out": [160.0, 0.0]},
  "bearings": {"in_a": "6001", "in_b": "6001", "mid_a": "6003", "mid_b": "6003", "out_a": "6005", "out_b": "6005"},
  "split_z": 0.0,
}
```

## Gear rules (both stages)
1. Involute spur gears, pressure angle 20 deg, standard addendum (tip diameter m*(z+2), nothing further than 0.03 outside that radius; root diameter m*(z-2.5)). Module one of 1.5, 2, 2.5, 3. Every gear has at least 17 teeth. Face width between 8m and 12m, centred on z_center, equal for pinion and wheel.
2. Each stage ratio z_wheel/z_pinion between 2 and 5. Centre distance exactly m*(z_pinion+z_wheel)/2.
3. Backlash: tooth thickness at the pitch circle may be reduced by at most 0.35; meshing flanks are never more than 0.3 apart; the pair is phased so it does not overlap at rest nor while the pinion turns by t and the wheel by -t*z_pinion/z_wheel.
4. Bending check on each PINION: sigma = Ks*Ft/(b*m*Y) <= 60 MPa, with Ks = 1.5, Ft = 2*T/(m*z) [T in N*mm, T of the pinion's shaft], b = face width, Y = 0.484 - 2.87/z. T1 = 9550*P[kW]/n1 [N*m]; the torque of each next shaft is multiplied by the stage ratio (no losses).

## Shafts
5. Shaft diameter wherever it carries torque (between the two gears on shaft_mid; between the gear and the protruding end on shaft_in and shaft_out) >= (16*T/(pi*20 MPa))^(1/3).
6. shaft_in protrudes at least 25 beyond the housing outer face (either end, along Z); shaft_out at least 30; shaft_mid stays inside the housing. A shaft never touches the housing (clearance >= 0.25). Each shaft reaches through both its bearings.

## Bearings (one plain ring solid each), choose from this table only: designation: bore d, outer D, width B, dynamic rating C [kN]
6001: 12,28,8,5.40 | 6201: 12,32,10,7.28 | 6002: 15,32,9,5.85 | 6202: 15,35,11,8.06 | 6003: 17,35,10,6.37 | 6203: 17,40,12,9.95
6004: 20,42,12,9.95 | 6204: 20,47,14,13.5 | 6005: 25,47,12,11.9 | 6205: 25,52,15,14.8 | 6006: 30,55,13,13.8 | 6206: 30,62,16,20.3
7. d equals the shaft diameter there. Bearing "a" is at lower z than every gear of its shaft, bearing "b" higher.
8. Life: L10h = (C*1000/F)^3 * 1e6/(60*n) >= 20000 h. Gear force Fn = (2*T/d_pitch_of_pinion)/cos(20 deg) acts on both shafts of that stage at its z_center. For the bearing at z_this (centre of the bearing), with z_other the other bearing of the shaft:
   F = 1.5 * sum over the gears on that shaft of Fn * |z_other - z_gear| / |z_other - z_this|.

## Keys (every gear is keyed to its shaft; plain rectangular bar; rounded ends allowed)
9. By shaft diameter d at the gear: 10<d<=12: b x h = 4x4, shaft depth t1 = 2.5 | 12<d<=17: 5x5, 3.0 | 17<d<=22: 6x6, 3.5 | 22<d<=30: 8x7, 4.0 | 30<d<=38: 10x8, 5.0.
   Key length between 0.8*face width and the face width, inside the gear's axial range; width b tangential, height h radial, inner face at radius d/2 - t1.
10. Matching keyway in the shaft and groove in the gear hub: side gap at most 0.1 each side, no overlap, so that neither part can turn relative to the key. Top clearance of the hub groove 0 to 0.5.
    Between the hub groove and the tooth root circle remains at least 1.5*m of material.
11. Each gear bore equals the shaft diameter.

## Axial location and assembly
12. Each gear is located on BOTH faces, and each bearing inner ring on its face towards the gears: touching it (gap <= 0.1) there is a shaft shoulder, a spacer, a bearing ring or a neighbouring gear of the same shaft that covers at least a quarter of the annulus from bore radius + 0.1 to bore radius + 1.0.
13. Every gear, bearing and spacer can be slid onto its shaft from one end: no shaft section on that path is larger than its bore.

## Housing
14. Two parts split at the plane z = split_z: housing_base below, housing_cover above, touching on that plane. Overall size: the longer of X/Y <= 320, the shorter <= 220, Z <= 120.
15. Each bearing sits in a seat of exactly its outer diameter (zero gap), supported all round, and is held on its outer side (away from the gears) by a housing shoulder reaching at least 1.5 radially inward from D/2 and starting at the bearing face.
16. Clearance between every gear and the housing >= 3.
17. At least 5 of housing material between each gear and the outside: in every radial direction in the gear's mid-plane (all four gears); additionally, for the two wheels gear_2 and gear_4, on both axial sides behind at least 70 % of the circle at 0.8 x tip radius.
18. At least six M6 bolt joints with axes parallel to Z at equal (x, y) in both halves: in the cover a through hole diameter 6.6 from the split plane to the outer face (nothing above it); in the base a hole diameter 5.0, depth at least 12 from the split plane. At least 3 of material around every bolt hole.
19. No two parts may share volume.

## Extra requirement for this job: make the design REUSABLE
A small local model will later adapt your file to OTHER duties of this family (other power, input speed and total ratio, roughly 0.3-1.5 kW, 900-2900 rpm, ratio 8-16). Turn the passing starting point into a parametric file:
- one block at the top, marked `# === EDIT THESE ===`, holding every value that has to be chosen for a duty (P_KW, N1, RATIO, PARAMS entries that are real choices, shaft diameters); nothing else should need editing;
- everything else (key sizes, axis positions, z layout, bearing positions, spacers, cavity, wall, flanges, bolt positions, shaft ends) is computed from those values, including layouts where the axes cannot lie on one line within the size limit;
- every assert message says which value to change and in which direction, with the numbers.
Verify the file on the duty above.
