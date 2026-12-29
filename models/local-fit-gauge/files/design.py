"""Fit gauge: one peg and two rows of holes with growing gaps, upright and sideways. Print once per filament."""
from build123d import *
from cadcheck import Design, move

d = Design("Fit gauge")
d.need("the same peg can be tried in every upright hole", "line:gauge")
d.need("the peg goes right through a hole and comes out again", "route:peg")
d.need("the holes can be told apart: 1 3 5 7 are marked, gap = number x 0.05 mm", "test print")
d.need("the results carry over to other sizes", "a later part of another size that fits")

PEG = d.dim("peg diameter", 6.0, "design choice: common pin size, big enough to measure well")
GAPS = d.dim("gap per side, hole 1 to 8", (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40), "design choice: from a press fit to a loose one")
PITCH = d.dim("hole spacing", 10.0, "design choice")
FLOOR = d.dim("floor thickness", 6.0, "design choice: enough depth to feel a fit")
WALL = d.dim("upright thickness", 8.0, "design choice")
HIGH = d.dim("upright height", 20.0, "design choice")
B = (Align.CENTER, Align.CENTER, Align.MIN)

L = PITCH * 8 + 4
xs = [PITCH * (i - 3.5) for i in range(8)]
gauge = Pos(0, -7, 0) * Box(L, 14, FLOOR, align=B) + Pos(0, WALL / 2 - 0.5, 0) * Box(L, WALL + 1, HIGH, align=B)
for x, g in zip(xs, GAPS):
    r = PEG / 2 + g
    gauge -= Pos(x, -7.5, -1) * Cylinder(r, FLOOR + 2, align=B)                         # upright hole
    gauge -= Pos(x, 4, 12) * Rot(90, 0, 0) * Cylinder(r, WALL + 10)                     # sideways hole
    n = round(g * 20)
    if n % 2:                                                                           # 4, 6 and 8 leave slivers too thin to print
        gauge -= Pos(x, WALL / 2, HIGH - 0.6) * extrude(Text(f"{n}", 7, font_style=FontStyle.BOLD), 1)
    gauge -= Pos(x, -7.5, -0.01) * Cone(r + 0.6, r, 0.6, align=B)                       # so a squashed first layer can't narrow the hole

shaft = PEG / 2
peg = Cylinder(5, 5, align=B) + Pos(0, 0, 4) * Cylinder(shaft, 15, align=B)
peg = chamfer(peg.edges().group_by(Axis.Z)[-1], 0.5)

d.part("gauge", gauge)
d.part("peg", Pos(xs[3], -7.5, 11) * Rot(180, 0, 0) * peg, up=(0, 0, -1))               # shown in the 0.20 hole, knob on top

HOLES = [3.95, 6.1, 3.85, 6.2, 3.75, 6.3, 3.65, 6.4, 3.55, 6.5, 3.45, 6.6, 3.35, 6.7, 3.25, 6.8, 3.6]
d.line("gauge", (-60, -7.5, 3), (1, 0, 0), HOLES)
d.line("gauge", (-60, 4, 12), (1, 0, 0), HOLES)
d.line("gauge", (-60, 4, 2), (1, 0, 0), [84])
d.size("gauge", (84, 22, 20))
d.size("peg", (10, 10, 19))
d.route("peg", [move(z=30)], gap=0.18)
d.skip("gauge", "lies on the table")
d.skip("peg", "meant to lift out")
d.section("y", 4)
d.section("y", -7.5)
