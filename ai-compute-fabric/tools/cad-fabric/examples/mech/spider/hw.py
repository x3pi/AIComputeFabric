"""Purchased parts of the spider robot, simplified NOMINAL dimensions (verify against the real parts before printing).
Each function returns the part in its local frame; place(shape, origin, z, x) puts local +Z / +X onto the given world directions."""
import build123d as bd


def place(shape, origin, z=(0, 0, 1), x=(1, 0, 0)):
    return bd.Plane(origin=tuple(origin), x_dir=tuple(x), z_dir=tuple(z)).location * shape


def hw_cyl(r, z0, z1, x=0.0, y=0.0):
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)


def hw_box(x0, x1, y0, y1, z0, z1):
    return bd.Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * bd.Box(x1 - x0, y1 - y0, z1 - z0)


SERVO_HOLES = [(-13.9, -5.0), (-13.9, 5.0), (34.2, -5.0), (34.2, 5.0)]   # ear holes dia 4.5, ear plate z -15 .. -12.5
HORN_HOLES = [(7.0, 0.0), (0.0, 7.0), (-7.0, 0.0), (0.0, -7.0)]          # dia 2.5
BOARDS = {"pcb_ctrl": (55.0, 28.0, 2.5), "pcb_servo_1": (62.5, 25.4, 3.0), "pcb_servo_2": (62.5, 25.4, 3.0), "regulator": (43.0, 21.0, 3.0)}  # length, width, hole inset


def servo():
    """Standard-size servo (MG996R class). Output axis = local +Z through the origin, spline top at z=0, case below, long side towards +X."""
    s = hw_box(-10.2, 30.5, -10, 10, -42, -5) + hw_box(-17.2, 37.5, -10, 10, -15, -12.5) + hw_cyl(6.5, -5, -4) + hw_cyl(3.0, -4, 0)
    for x, y in SERVO_HOLES:
        s = s - hw_cyl(2.25, -16, -11.5, x, y)
    return s.solids()[0]


def horn():
    """Round horn, dia 20, z -2 .. 2.5 in the servo frame; socket over the spline, centre hole, four dia 2.5 holes on a dia 14 circle."""
    s = hw_cyl(10, -2, 2.5) - hw_cyl(3.0, -3, 0) - hw_cyl(1.5, -0.5, 3)
    for x, y in HORN_HOLES:
        s = s - hw_cyl(1.25, -3, 3, x, y)
    return s.solids()[0]


def bearing():
    """693ZZ: bore 3, outer 8, width 4, centred on the local origin, axis +Z."""
    return (hw_cyl(4.0, -2, 2) - hw_cyl(1.5, -3, 3)).solids()[0]


def screw(d, length):
    """d = 2 or 3. Underside of the head at local z=0, head below it (z<0), shank towards +Z."""
    r, h = {2: (1.9, 2.0), 3: (2.75, 3.0)}[d]
    return (hw_cyl(r, -h, 0) + hw_cyl(d / 2, 0, length)).solids()[0]


def board(name):
    """PCB lying on its local XY plane (underside z=0), centred; plate 1.6 thick, component block above, four dia 2.2 holes."""
    L, W, inset = BOARDS[name]
    s = hw_box(-L / 2, L / 2, -W / 2, W / 2, 0, 1.6) + hw_box(-L / 2 + 5, L / 2 - 5, -W / 2 + 5, W / 2 - 5, 1.6, 11.6)
    for sx in (-1, 1):
        for sy in (-1, 1):
            s = s - hw_cyl(1.1, -1, 3, sx * (L / 2 - inset), sy * (W / 2 - inset))
    return s.solids()[0]


def ultrasonic():
    """HC-SR04: board 45 x 20 x 1.6 (underside z=0) with two dia 16 transducers along +Z, 26 apart: the robot's eyes."""
    return (hw_box(-22.5, 22.5, -10, 10, 0, 1.6) + hw_cyl(8, 1.6, 13.6, -13, 0) + hw_cyl(8, 1.6, 13.6, 13, 0)).solids()[0]


def battery():
    """2S LiPo pack 105 x 35 x 25, underside z=0, centred."""
    return hw_box(-52.5, 52.5, -17.5, 17.5, 0, 25)
