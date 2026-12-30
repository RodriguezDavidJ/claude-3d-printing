"""Dust cyclone: sits on a bucket between the hose and the vacuum, and drops the dust before it reaches the filter."""
import math

from build123d import *
from cadcheck import Design

d = Design("Dust cyclone", walls=2)
d.need("the air can't go straight from inlet to outlet: the tube reaches below the inlet", "line:cyclone")
d.need("both hoses push in and wedge", "line:cyclone")
d.need("it prints without supports, standing on its lid", "slice check: nothing in mid-air")
d.need("it separates dust well", "test with a vacuum")

HOSE = d.dim("hose end", 32.0, "ASSUMED: a common vacuum size, measure yours")
D = d.dim("inside width", 100.0, "design choice: the inlet just fits between the wall and the tube")
WALL = d.dim("wall", 1.6, "design choice: four lines")
LID = d.dim("lid", 3.0, "design choice")
BARREL = d.dim("straight part", 60.0, "design choice: shorter than the textbook, to fit the printer")
CONE = d.dim("cone", 100.0, "design choice: 19 degrees from vertical, so dust slides down")
COLLAR = d.dim("collar and foot", 18.0, "design choice: goes through a hole in the bucket's lid")
TUBE = d.dim("tube, below the lid", 48.0, "design choice: past the bottom of the inlet")
WEDGE = d.dim("sockets widen by, over 30 mm", 1.0, "design choice: wedges the hose")
B = (Align.CENTER, Align.CENTER, Align.MIN)

big, bore = D / 2, (HOSE - WEDGE) / 2
skin = bore + WEDGE / 2 + WALL                                              # outside of both sockets
under = COLLAR + CONE + BARREL                                              # underside of the lid
top = under + LID


def turned(*points):
    """A solid of revolution from (radius, height) points."""
    return revolve(make_face(Plane.XZ * Polyline(*points, close=True)), Axis.Z)


def tunnel(r, length, widen=0.0):
    """Round, with a pointed 45 degree roof on the side that is printed last, so it needs no support."""
    s = r * 0.7071
    return extrude(Circle(r) + make_face(Polyline((-s, -s), (0, -2 * s), (s, -s), close=True)), length,
                   taper=-math.degrees(math.atan(widen / length)))


REACH = d.dim("inlet, from the middle", 88.0, "design choice: clears the body by a hand's width")
side = Plane(origin=(0, big - bore, under - bore), x_dir=(0, 1, 0), z_dir=(1, 0, 0))      # along the wall, just under the lid
socket = Cone(bore, bore + WEDGE / 2, 30, align=B)

shell = turned((0, 0), (16 + WALL, 0), (16 + WALL, COLLAR), (big + WALL, COLLAR + CONE), (big + WALL, top), (0, top))
shell += turned((0, 12), (25, 12), (25, 14), (16, 25), (0, 25))                           # foot, resting on the bucket's lid
shell += side * tunnel(skin, REACH) + Pos(REACH / 2, big - bore, (top + under - bore) / 2) * Box(REACH, 2 * skin, LID + bore)
shell -= turned((0, -1), (16, -1), (16, COLLAR), (big, COLLAR + CONE), (big, under), (0, under))
shell -= side * tunnel(bore, REACH - 30) + side * Pos(0, 0, REACH - 30) * tunnel(bore, 30, WEDGE / 2)
shell += Pos(0, 0, under - TUBE) * Cylinder(skin, TUBE + LID, align=B)
shell -= Pos(0, 0, under - TUBE - 1) * Cylinder(bore, TUBE + LID + 2, align=B) + Pos(0, 0, top - 30) * socket

d.part("cyclone", shell, up=(0, 0, -1))                                                   # printed upside down

d.line("cyclone", (-17, 0, 300), (0, 0, -1), [51, 109.06, 20.94])                         # the tube ends 51 below the top
d.line("cyclone", (87.9, 34.5, 300), (0, 0, -1), [2.5, 38.63, 2.26])                      # the inlet 41 below it, at the point of its roof
d.line("cyclone", (0, 0, 300), (0, 0, -1), [])                                            # clear all the way down
d.line("cyclone", (-60, 0, 40), (1, 0, 0), [1.6, 46.96, 1.6])                             # the cone's wall, low down
d.section("y", 0)
