# Task: single-stage spur gear reducer (assembly, millimetres)

Both shaft axes are parallel to +Z. Input axis at (x=0, y=0). Output axis at (x=60, y=0).
Deliver ten separate parts, each ONE valid solid, with exactly these labels:
pinion, gear, shaft_in, shaft_out, bearing_in_a, bearing_in_b, bearing_out_a, bearing_out_b, housing_base, housing_cover.

## Gears
1. Involute spur gears, module 2, pressure angle 20 deg, standard addendum. Tooth thickness at the pitch circle may be reduced for backlash by at most 0.35; meshing flanks are never more than 0.3 apart. pinion: 20 teeth on the input axis. gear: 40 teeth on the output axis.
2. Face width 15, from z=-7.5 to z=7.5.
3. Bore equals the shaft diameter: pinion bore 12, gear bore 15.
4. The two gears are phased so that they mesh without overlapping, and still do not overlap when the pinion turns by t and the gear by -t/2.

## Shafts (plain cylinders of constant diameter)
5. shaft_in: diameter 12. It passes completely through both input bearings and reaches z >= +46 (output through the cover).
6. shaft_out: diameter 15. It passes completely through both output bearings and reaches z <= -46 (output through the base).
7. A shaft never touches the housing: at least 0.25 clearance to housing_base and to housing_cover everywhere.

## Bearings (simplified: one plain ring solid each)
8. bearing_in_a / bearing_in_b: bore 12, outer diameter 28, width 8; a is at z from -19.5 to -11.5, b at z from 11.5 to 19.5.
9. bearing_out_a / bearing_out_b: bore 15, outer diameter 32, width 9; a is at z from -20.5 to -11.5, b at z from 11.5 to 20.5.

## Housing
10. Split at the plane z=0: housing_base lies in z<=0, housing_cover in z>=0, and they touch on that plane. Outer end faces at z=-26 (base) and z=+26 (cover).
11. Each bearing sits in its own half in a seat of exactly its outer diameter (zero gap), supported all round.
12. Each bearing is held axially on its outer side (the side away from the gears) by a shoulder in the housing that reaches at least 1.5 radially inward from the seat diameter and starts at the bearing face.
13. At least 2.0 clearance between each gear and both housing halves.
14. Six M5 bolt joints with axes parallel to Z, at the same six (x, y) positions in both halves: in the cover a through clearance hole diameter 5.5 starting at z=0; in the base a tapping hole diameter 4.2, depth at least 10 from z=0.
15. At least 1.5 of solid material around every bolt hole (holes must not break into the gear cavity, a seat or the outside).
16. No two parts may share volume.
