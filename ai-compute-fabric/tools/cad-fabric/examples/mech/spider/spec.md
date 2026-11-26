# Task: eight-legged spider robot, 24 servos, 3D-printed, extremely detailed (build123d, millimetres)

World frame: +X forward, +Y left, +Z up, ground = plane z=0 in the neutral standing pose. Legs L1..L4 (left, front to back) and R1..R4 (right). Each leg has three joints: coxa (yaw), femur (pitch), tibia (pitch).

## Purchased parts (already defined for you in module `hw`, all its names are available in your code; use them unchanged)
place(shape, origin, z, x) ; servo() ; horn() ; bearing() (693ZZ) ; screw(d, length) ; board(name) for pcb_ctrl, pcb_servo_1, pcb_servo_2, regulator ; ultrasonic() ; battery()
SERVO_HOLES, HORN_HOLES, BOARDS. Read their docstrings and dimensions in the source below the specification.

## Part names (each ONE valid solid)
body_bottom, body_top, shell_head, shell_abdomen, battery, sensor_ultrasonic, pcb_ctrl, pcb_servo_1, pcb_servo_2, regulator,
and for every leg X: coxa_X, femur_X, tibia_X, foot_X, servo_X_coxa, servo_X_femur, servo_X_tibia, horn_X_coxa, horn_X_femur, horn_X_tibia, bearing_X_coxa, bearing_X_femur, bearing_X_tibia.
Screws are parts too (any name starting screw_). Further printed parts (covers, caps, spacers, clips) are allowed with any other name.

## Required metadata (returned by assemble(), see the job description)
LINKS: {part name: link} for EVERY part. Links are "body" and "X.coxa", "X.femur", "X.tibia" (the rigid body moved by that joint).
JOINTS: 24 entries "X.coxa" | "X.femur" | "X.tibia": {"origin": [x,y,z], "axis": [x,y,z], "range": [min_deg, max_deg], "parent": link, "child": link}.
  Chain: body -> X.coxa -> X.femur -> X.tibia; the child link of joint J is named J. Rotation is right-handed about axis, from the neutral pose.
  Ranges at least: coxa -25..25 with a vertical axis; femur -30..40; tibia -35..35. A POSITIVE femur angle lifts the foot.
SERVOS: {joint: {"origin","x","z"}} the place() frame of that joint's servo; its horn uses the SAME frame.
BOARDS_AT: {name: {"origin","x","z"}} for pcb_ctrl, pcb_servo_1, pcb_servo_2, regulator, sensor_ultrasonic, battery.
SCREWS: {screw part name: {"d": 2|3, "L": length, "origin": [..], "dir": [..]}} the head underside point and the direction into the material.

## Rules the checker measures (all must pass)
1. Every required part exists and is one valid solid; purchased parts coincide exactly with the hw shapes placed by the metadata (bearing: hw bearing coaxial with its joint).
2. Neutral pose: no two parts share volume (tolerance 0.5 mm3).
3. Each joint: servo frame origin on the joint axis, frame z parallel to it. Servo and horn are on the two different links of that joint (parent/child).
4. Passive side: bearing_X_J is coaxial with the joint, on the far side of the servo (centre at local z <= -44 in the servo frame), on one of the two joint links, with that link's material around at least half of its outer surface;
   an M3 screw on the joint axis passes through its bore and engages a printed part of the OTHER link.
5. Screws: every ear hole of every servo has an M3 screw through it (an M2 head would fall through the 4.5 hole) (axis within 0.2) engaging a printed part of the servo's link; every horn has at least two screws through its holes engaging the horn's link;
   every hole of the four PCBs has an M2 screw engaging a body part. Engaging = at least 70 % of the ring d/2+0.05 .. d/2+0.8 around the last 3 mm of the shank (0.5 short of the tip) is material of that one printed part,
   so give pilot holes exactly the screw diameter (no overlap) and enough depth.
   Only printed parts count as engaged: a horn screw therefore enters from the servo side of the horn (head under the horn) into the printed part above it. Under every screw head at least 40 % of the ring outside the clearance hole is supported by some part.
6. Within each link the parts form one connected group (gap <= 0.3): nothing floats.
7. Motion: each joint alone at its range ends and halfway to them, and two walking poses (group A = L1,R2,L3,R4: coxa +20, femur +25; the others coxa -20; then swapped), cause no interference (1 mm3).
8. Standing: the lowest point of every foot is within 0.5 of z=0; no other part below z=10; body parts at least 40 above ground. femur +25 lifts that foot by at least 15.
   Left and right feet mirror each other (1.0).
9. Statics: with one group lifted (femur +25) the centre of mass lies inside the polygon of the other four feet with 15 margin.
   With the robot's weight shared by four legs, the static torque at each femur and tibia joint (weight/4 x horizontal distance from the joint axis to the foot contact) is at most 4.7 kgf*cm (half of stall).
   Masses: printed volume x 1.24 g/cm3 x 0.6; servo 55 g; battery 180 g; each board 20 g; sensor 10 g; bearing 1 g; screws at 7.8 g/cm3.
10. Printed parts fit 250 x 250 x 250 and have no dimension below 1.2. Footprint at most 600 x 600.
    battery, boards and sensor lie within the X/Y/Z extent of the body parts, and the battery touches a printed body part.

## Geometry consequences worth planning for (derived from the rules)
- The servo case ends at local z=-42. The pivot screw, the bearing (4 wide) and at least 4 mm of engaged boss must fit between the case and the far end, so a bearing centre near local z=-48 or beyond is needed; the tip of the pivot screw must not enter the case.
- A joint is typically a clevis: the child link has one plate on the horn (above z=2.5) and one plate beyond the passive side; the parent link holds the servo by its ears.
- Rule 9 limits the horizontal distance from a femur axis to its foot contact to roughly 75..85 mm depending on mass, while knee spacing must leave room for the servos: keep the legs compact and the tibia steep.
- A horn screw has its head under the horn (z=-2..-4 in the servo frame); the servo boss top is at z=-4.

## Detail expected beyond the rules (not machine checked, but required)
Real engineering shape, not blocks: ribbed or twin-plate leg links with lightening cutouts, cable channels or clip slots along femur and tibia, wire pass-through holes in the body plates, battery tray with walls and strap slots,
ventilation slots and a rounded spider-like abdomen shell, a head shell holding the ultrasonic "eyes", chamfers or fillets where they do not risk the geometry, replaceable rounded feet.
