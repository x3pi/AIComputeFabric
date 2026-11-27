# Build plan (review, then approve)

Advisor cost so far: 0.00 USD

## 1. body_bottom
Write `def task_body_bottom():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(local z=0 is world z=55.0, +X forward, +Y left, +Z up). Do NOT use fillet or chamfer.
1. Base plate & interfaces:
   `part = prism_xy(BODY_CORE_PTS, 0.0, 4.0) + body_bottom_iface_add()`
2. Stiffening side rails & battery tray walls (battery sits at x=-52.5..52.5, y=-17.5..17.5, z=4.0..29.0):
   - Add longitudinal exoskeleton stiffening ribs: `hw_box(-52.0, 52.0, 44.0, 48.0, 4.0, 8.5)` and `hw_box(-52.0, 52.0, -48.0, -44.0, 4.0, 8.5)`.
   - Add battery side walls: `hw_box(-48.0, 48.0, 18.0, 21.0, 4.0, 17.0)` and `hw_box(-48.0, 48.0, -21.0, -18.0, 4.0, 17.0)`.
   - Add battery end stops: `hw_box(53.0, 56.0, -15.0, 15.0, 4.0, 15.0)` and `hw_box(-56.0, -53.0, -15.0, 15.0, 4.0, 15.0)`.
3. Cuts (pilots, strap slots, cooling slots, wire pass-throughs):
   - Subtract `body_bottom_iface_cut()`.
   - Subtract 2 Velcro strap floor channels & wall slots (leaving z=0..2.0 solid floor):
     for `sx` in `(-25.0, 25.0)`: subtract `hw_box(sx - 7.0, sx + 7.0, -22.0, 22.0, 2.0, 4.0)` and `hw_box(sx - 7.0, sx + 7.0, -22.0, 22.0, 7.0, 10.5)`.
   - Subtract 4 ventral battery cooling slots: for `sy` in `(-10.5, -3.5, 3.5, 10.5)`: subtract `hw_box(-12.0, 12.0, sy - 1.5, sy + 1.5, -0.5, 4.5)`.
   - Subtract 4 wire routing grommet holes: for `wx` in `(-36.0, 36.0)` and `wy` in `(-31.0, 31.0)`: subtract `hw_cyl(4.8, -0.5, 4.5, wx, wy)`.
4. `return as_solid(part)`.

## 2. body_top
Write `def task_body_top():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(local main deck z=30.0..34.0, +X forward, +Y left, +Z up). Do NOT use fillet or chamfer.
1. Upper deck & servo/PCB interfaces:
   `part = prism_xy(BODY_CORE_PTS, 30.0, 34.0) + body_top_iface_add()`
2. Underside stiffening ribs (clear of battery y=-17.5..17.5 and servos):
   - Add `hw_box(-50.0, 50.0, 23.0, 26.5, 27.5, 30.0)` and `hw_box(-50.0, 50.0, -26.5, -23.0, 27.5, 30.0)`.
3. Cuts (servo windows, ear/PCB pilots, wire pass-through slots & grommets):
   - Subtract `body_top_iface_cut()`.
   - Subtract 3 central servo-bus wire pass-through slots along Y=0:
     for `wx` in `(-45.0, -27.0, -9.0)`: subtract `hw_box(wx - 4.5, wx + 4.5, -2.2, 2.2, 29.0, 35.0)`.
   - Subtract 4 lateral wire routing holes:
     for `wx` in `(-15.0, 15.0)` and `wy` in `(-33.5, 33.5)`: subtract `hw_cyl(4.0, 29.0, 35.0, wx, wy)`.
   - Subtract 2 front sensor wire holes: `hw_cyl(3.8, 29.0, 35.0, 74.0, 11.0)` and `hw_cyl(3.8, 29.0, 35.0, 74.0, -11.0)`.
4. `return as_solid(part)`.

## 3. shell_head
Write `def task_shell_head():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(cephalothorax carapace spanning x=7.5..110.0, holding ultrasonic eyes at x=92..105.6). Do NOT use fillet or chamfer.
1. Rear carapace dome (x=7.5..63.5) via `dome_3view`:
   - `xy1 = [(7.5, 32.0), (42.0, 32.0), (63.5, 25.0), (63.5, -25.0), (42.0, -32.0), (7.5, -32.0)]`
   - `xz1 = [(7.5, 34.0), (63.5, 34.0), (63.5, 60.0), (38.0, 63.0), (7.5, 61.0)]`
   - `yz1 = [(-32.0, 34.0), (32.0, 34.0), (32.0, 52.0), (18.0, 63.0), (-18.0, 63.0), (-32.0, 52.0)]`
   - `rear_dome = dome_3view(xy1, 34.0, 63.5, xz1, -33.0, 33.0, yz1, 7.0, 64.0)`
2. Front snout & brow visor (x=61.0..108.0, above z=45.0 with front faceplate down to z=37.0):
   - `xy2 = [(61.0, 25.0), (92.0, 25.0), (108.0, 22.0), (108.0, -22.0), (92.0, -25.0), (61.0, -25.0)]`
   - `xz2 = [(61.0, 45.0), (89.5, 45.0), (89.5, 37.0), (108.0, 37.0), (108.0, 57.0), (92.0, 60.5), (61.0, 60.5)]`
   - `yz2 = [(-25.0, 37.0), (25.0, 37.0), (25.0, 54.0), (14.0, 60.5), (-14.0, 60.5), (-25.0, 54.0)]`
   - `snout = dome_3view(xy2, 37.0, 61.0, xz2, -26.0, 26.0, yz2, 60.5, 108.5)`
3. Add dorsal crest, chelicerae cheek accents, and exact interfaces:
   - `crest = hw_box(10.0, 96.0, -2.5, 2.5, 58.0, 64.0)`
   - `fangs = hw_box(95.0, 108.5, 16.5, 21.5, 35.5, 41.0) + hw_box(95.0, 108.5, -21.5, -16.5, 35.5, 41.0)`
   - `part = rear_dome + snout + crest + fangs + shell_head_iface_add()`
4. Hollow brow & add dorsal cooling vents + interface cuts:
   - Subtract brow hollow `hw_box(60.0, 89.5, -21.0, -5.2, 44.5, 56.5) + hw_box(60.0, 89.5, 5.2, 21.0, 44.5, 56.5)`.
   - Subtract 2 pairs of dorsal vent slots: for `vx` in `(20.0, 34.0)` and `sy` in `(-1.0, 1.0)`:
     subtract `hw_box(vx, vx + 8.0, sy * 8.0 - 1.5, sy * 8.0 + 1.5, 56.0, 65.0)`.
   - Subtract `shell_head_iface_cut()`.
5. `return as_solid(part)`.

## 4. shell_abdomen
Write `def task_shell_abdomen():` returning one Solid via `as_solid(part)` in `BODY_FRAME`
(rounded spider opisthosoma & rear carapace spanning x=-122.0..6.0, z=34.0..82.0). Do NOT use fillet or chamfer.
1. Forward thorax saddle (x=-63.5..6.0) via `dome_3view`:
   - `xy1 = [(6.0, 32.5), (-44.0, 32.5), (-63.5, 25.0), (-63.5, -25.0), (-44.0, -32.5), (6.0, -32.5)]`
   - `xz1 = [(-63.5, 34.0), (6.0, 34.0), (6.0, 61.0), (-32.0, 64.0), (-63.5, 62.0)]`
   - `yz1 = [(-32.5, 34.0), (32.5, 34.0), (32.5, 52.0), (18.0, 64.0), (-18.0, 64.0), (-32.5, 52.0)]`
   - `saddle = dome_3view(xy1, 34.0, 64.5, xz1, -33.0, 33.0, yz1, -64.0, 6.5)`
2. Rounded spider abdomen bulb (x=-122.0..-46.0, elevated belly z>=56.5 clearing rear legs) via `dome_3view`:
   - `xy2 = [(-46.0, 25.0), (-68.0, 40.0), (-92.0, 43.0), (-112.0, 30.0), (-122.0, 13.0), (-122.0, -13.0), (-112.0, -30.0), (-92.0, -43.0), (-68.0, -40.0), (-46.0, -25.0)]`
   - `xz2 = [(-122.0, 62.0), (-106.0, 57.0), (-46.0, 57.0), (-46.0, 66.0), (-76.0, 82.0), (-104.0, 79.0), (-122.0, 68.0)]`
   - `yz2 = [(-43.0, 61.0), (-28.0, 57.0), (28.0, 57.0), (43.0, 61.0), (36.0, 74.0), (16.0, 82.0), (-16.0, 82.0), (-36.0, 74.0)]`
   - `bulb = dome_3view(xy2, 56.5, 82.5, xz2, -44.0, 44.0, yz2, -122.5, -45.5)`
   - Bridge waist `waist = hw_box(-66.0, -44.0, -22.0, 22.0, 56.5, 65.0)` and dorsal ridge `ridge = hw_box(-114.0, 4.0, -2.5, 2.5, 60.0, 83.0) & prism_xz([(-114.0, 60.0), (4.0, 60.0), (4.0, 62.5), (-32.0, 65.5), (-76.0, 83.0), (-104.0, 80.0), (-114.0, 70.0)], -2.5, 2.5)`.
   - `part = saddle + bulb + waist + ridge + shell_abdomen_iface_add()`
3. Hollow abdomen interior (keeping >=3.5 mm shell walls), cut 5 pairs of dorsal ventilation slots, and apply interface cuts:
   - Inner bulb hollow `cav = dome_3view([(-52.0, 19.0), (-70.0, 34.0), (-92.0, 37.0), (-108.0, 24.0), (-116.0, 9.0), (-116.0, -9.0), (-108.0, -24.0), (-92.0, -37.0), (-70.0, -34.0), (-52.0, -19.0)], 60.5, 77.5, [(-116.0, 64.0), (-104.0, 60.5), (-52.0, 60.5), (-52.0, 63.0), (-76.0, 77.5), (-102.0, 74.5), (-116.0, 67.0)], -38.0, 38.0, [(-37.0, 63.0), (-24.0, 60.5), (24.0, 60.5), (37.0, 63.0), (31.0, 71.0), (13.0, 77.5), (-13.0, 77.5), (-31.0, 71.0)], -117.0, -51.0)`.
   - Subtract `cav`.
   - For `vx` in `(-58.0, -70.0, -82.0, -94.0, -105.0)` and `sy` in `(-1.0, 1.0)`:
     subtract vent slot `hw_box(vx - 1.5, vx + 1.5, sy * 7.0, sy * 19.0, 70.0, 85.0)` (order y0 < y1: use `min(sy*7.0, sy*19.0)` and `max(sy*7.0, sy*19.0)`).
   - Subtract `shell_abdomen_iface_cut()`.
4. `return as_solid(part)`.

## 5. coxa
Write `def task_coxa():` returning one Solid via `as_solid(part)` in the coxa local frame
(origin at coxa yaw axis at z=H_FEMUR, +X outward to femur at x=35.0, +Z up, leg midplane at y=0). Do NOT use fillet or chamfer.
1. Joint interfaces:
   `part = clevis_arms_add(COXA_JOINT_LOCAL, r_outer=11.5) + servo_cradle_add(FEMUR_IN_COXA, rail_side="neg_y")`
2. Structural gussets & bulkhead (staying at x >= 21.8 in z=-33.5..18.5 to clear the body):
   - Top horn gusset (z=18.5..22.5): `capsule_xy(0.0, 0.0, 11.2, 23.2, 0.0, 13.0, 18.5, 22.5)`
   - Bottom bearing gusset (z=-37.5..-33.5): `capsule_xy(0.0, 0.0, 11.2, 23.2, 0.0, 13.0, -37.5, -33.5)`
   - Vertical ribbed bulkhead at x=21.8..24.7:
     `hw_box(21.8, 24.7, -13.2, 13.2, -37.5, 22.5)`
     plus passive cheek bridge `hw_box(21.8, 26.0, 10.0, 25.5, -9.0, 9.0)` (uniting bulkhead with passive pivot boss at y=19.5..25.5)
     plus exterior stiffening ribs `hw_box(12.0, 22.5, -2.0, 2.0, 18.5, 24.0)` and `hw_box(12.0, 22.5, -2.0, 2.0, -39.0, -33.5)`.
3. Lightening cutouts & exact interface cuts:
   - Subtract 2 bulkhead lightening windows: `cyl_x(5.5, 20.0, 26.0, 0.0, 8.0)` and `cyl_x(5.5, 20.0, 26.0, 0.0, -21.0)`.
   - Subtract `clevis_arms_cut(COXA_JOINT_LOCAL) + servo_cradle_cut(FEMUR_IN_COXA)`.
4. `return as_solid(part)`.

## 6. femur
Write `def task_femur():` returning one Solid via `as_solid(part)` in the femur local frame
(origin at femur axis (0,0,0), knee at (55.0, 0.0, 6.0), +X outward, +Z up, twin clevis plates at y=-30..-26 and y=26..30). Do NOT use fillet or chamfer.
1. Proximal & distal clevis interfaces:
   `part = clevis_arms_add(FEMUR_PROX_LOCAL, r_outer=11.5) + clevis_arms_add(FEMUR_DIST_LOCAL, r_outer=11.5)`
2. Twin arched spider femur side-plates & exterior perimeter ribs:
   - Define arched profile `pts_arch = [(0.0, -9.5), (55.0, -3.5), (55.0, 15.5), (27.5, 20.0), (0.0, 11.5)]`.
   - Add horn-side plate `prism_xz(pts_arch, -30.0, -26.0)` and bearing-side plate `prism_xz(pts_arch, 26.0, 30.0)`.
   - Add top arched stiffening flanges (1.5 mm proud on outer faces):
     `rib_pts = [(8.0, 9.0), (27.5, 16.5), (47.0, 12.0), (47.0, 15.5), (27.5, 20.0), (8.0, 12.5)]`
     add `prism_xz(rib_pts, -31.5, -30.0) + prism_xz(rib_pts, 30.0, 31.5)`.
3. Mid-span cross-bridge with integrated servo cable channel (x=22.8..32.8, >22.5 mm clear of both joints):
   - Add main cross-beam `hw_box(22.8, 32.8, -26.5, 26.5, 3.0, 17.5)`.
   - Subtract cable channel trough `hw_box(24.8, 30.8, -22.0, 22.0, 13.5, 18.0)` and add two cable retainer lips `hw_box(24.8, 26.3, -8.0, 8.0, 16.2, 17.5)` + `hw_box(29.3, 30.8, -8.0, 8.0, 16.2, 17.5)`.
4. Truss lightening cutouts & exact interface cuts:
   - Subtract 2 truss windows through both side plates (`y=-33..33`) outside the cross-bridge:
     `cyl_y(4.5, -33.0, 33.0, 14.5, 3.5)` and `cyl_y(4.5, -33.0, 33.0, 41.0, 6.5)`.
   - Subtract central cross-beam weight-relief hole `cyl_x(3.5, 22.0, 34.0, 0.0, 8.5)`.
   - Subtract `clevis_arms_cut(FEMUR_PROX_LOCAL) + clevis_arms_cut(FEMUR_DIST_LOCAL)`.
5. `return as_solid(part)`.

## 7. tibia
Write `def task_tibia():` returning one Solid via `as_solid(part)` in the tibia local frame
(origin at knee (0,0,0), distal foot shoulder at (8.0, 0.0, -74.0), +X outward, +Z up). Do NOT use fillet or chamfer.
1. Upper knee servo cradle & distal foot socket interfaces:
   `part = servo_cradle_add(TIBIA_PROX_LOCAL, rail_side="pos_y") + tibia_foot_socket_add()`
2. Tapered spider shin & dorsal spine connecting cradle (z=-49..17.5) to foot collar (x=8.0, y=0, z=-74.0..-64.0):
   - Dorsal spine web along outward side:
     `spine_pts = [(10.3, -20.0), (14.5, -20.0), (15.5, -44.0), (13.5, -68.0), (4.0, -68.0), (4.0, -43.5), (10.3, -38.0)]`
     add `prism_xz(spine_pts, -9.0, 9.0)`.
   - Bridge cradle rail (`x=10.3..13.8, y=10.3..13.8`) and passive boss (`y=19.5..25.5`) smoothly into the dorsal spine:
     add `hw_box(4.0, 14.2, -9.0, 22.0, -49.0, -43.0)` and `capsule_xz(12.0, -34.0, 4.0, 8.0, -67.0, 7.2, -7.5, 7.5)`.
   - Add lateral shin stiffening ribs: `capsule_xz(11.0, -42.0, 2.2, 8.0, -66.0, 2.2, -9.2, -7.2)` and `capsule_xz(11.0, -42.0, 2.2, 8.0, -66.0, 2.2, 7.2, 9.2)`.
3. Cable channel, lightening slots & exact interface cuts:
   - Subtract dorsal cable routing groove along outer spine: `hw_box(12.5, 16.5, -2.2, 2.2, -62.0, -24.0)`, then add cable clip bridge `hw_box(13.0, 15.0, -3.5, 3.5, -46.0, -43.0)`.
   - Subtract shin lightening slot: `cyl_y(3.0, -11.0, 11.0, 9.5, -55.0)`.
   - Subtract `servo_cradle_cut(TIBIA_PROX_LOCAL) + tibia_foot_socket_cut()`.
4. `return as_solid(part)`.

## 8. foot
Write `def task_foot():` returning one Solid via `as_solid(part)` in the foot local frame
(origin at ground contact (0,0,0), shoulder at z=20.0, plug tenon z=20.0..25.0, 100% Y-symmetric). Do NOT use fillet or chamfer.
1. Rounded hemispherical tip & tapered tarsus body:
   - Tip sphere `tip = sphere_at(6.0, 0.0, 0.0, 6.0)` (lowest point at exact z=0.0).
   - Tapered shaft `shaft = cone_z(6.0, 7.8, 6.0, 17.0) + hw_cyl(7.8, 17.0, 20.0, 0.0, 0.0)`.
   - Plug-in tenon `part = tip + shaft + foot_tenon_add()`.
2. Sculpted longitudinal grip flutes (preserving Y-symmetry and >= 1.5 mm walls):
   - For `ang_deg` in `(0.0, 60.0, 120.0, 180.0, 240.0, 300.0)`:
     compute `gx = 7.9 * math.cos(math.radians(ang_deg))`, `gy = 7.9 * math.sin(math.radians(ang_deg))`
     and subtract flute `hw_cyl(1.4, 8.5, 19.0, gx, gy)`.
3. `return as_solid(part)`.

