"""Planted faults for cadcheck.py. Run with: python tools/cad.py selftest

Each case builds a small design and says which check must fail (or warn); None means nothing may fail. A fault only counts
as caught if the named check catches it. The run also fails if any check in cadcheck.CHECKS has no planted fault.
When a real print shows a fault the checks missed, add it here first, then make the check catch it.
"""
from __future__ import annotations

import tempfile
import time
import traceback
from pathlib import Path

import numpy as np
from build123d import Align, Axis, Box, Compound, Cone, Cylinder, Helix, Plane, Polygon, Pos, Rot, Solid, Sphere, fillet, sweep

import cadcheck as cc
from cadcheck import Design, move

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)
CASES = []


def case(check, level="fail", **kw):
    def deco(fn):
        CASES.append((fn.__name__, check, level, fn, kw))
        return fn
    return deco


# ---------- good designs: nothing may fail ----------

@case(None)
def good_filleted_bracket(d):
    b = Box(40, 20, 4, align=BOTTOM) + Pos(-18, 0, 0) * Box(4, 20, 30, align=BOTTOM)
    b = fillet(b.edges().filter_by(Axis.Y).group_by(Axis.Z)[-1], 1.5)
    b -= Pos(8, 0, 0) * Cylinder(2.2, 20)
    d.part("bracket", b, up=(0, 1, 0))
    d.size("bracket", (40, 20, 30))
    d.line("bracket", (-50, 0, 2), (1, 0, 0), [25.8, 4.4, 9.8])
    d.line("bracket", (-50, 5, 20), (1, 0, 0), [4])


@case(None)
def good_curved_shell(d):
    s = Sphere(30) - Sphere(27.6) - Pos(0, 0, 25) * Cylinder(8, 20)
    d.part("shell", s, up=(0, 0, -1))
    d.line("shell", (-40, 0, 0), (1, 0, 0), [2.4, 55.2, 2.4])


@case(None)
def good_pin_in_hole(d):
    d.part("block", Box(20, 20, 30) - Cylinder(2.8, 30))
    d.part("pin", Cylinder(2.5, 40), up=(1, 0, 0))
    d.clearance("pin", "block", 0.25, 0.35)
    d.route("pin", [move(z=40)], gap=0.2)
    d.held("pin", (1, 0, 0), within=0.4, bite=1)


def beam(long, thick, tall):
    """An arm along +x from x = 0, thickness in y, on a block."""
    return Pos(-3, 0, 0) * Box(6, 30, tall, align=BOTTOM) + Pos(long / 2 - 0.5, 0, 0) * Box(long + 1, thick, tall, align=BOTTOM)


def fluted(r):
    return cc.mesh_of(Sphere(r)).warp(lambda p: p * np.c_[(k := 1 + 0.06 * np.cos(12 * np.arctan2(p[:, 1], p[:, 0]))), k, np.ones(len(p))])


@case(None, slicer=True)
def good_sculpted_shell_with_an_exact_seat(d):
    """Warped and blended meshes mixed with exact cuts, through export and the fit checks."""
    import math
    loop = cc.sculpt(lambda x, y, z: cc.soft(3, 2 - math.hypot(math.hypot(x, z - 34) - 5, y), 4 - math.dist((x, y, z), (0, 0, 27))),
                     (-9, -7, 20), (9, 7, 43), 0.6)
    shell = fluted(28) - fluted(25.6) - Pos(0, 0, -60) * Box(99, 99, 80) + Pos(0, 0, -20) * Cylinder(20, 4, align=BOTTOM) + (loop - Sphere(26))
    shell = shell - Pos(0, 0, -20) * Cylinder(15.3, 20)
    d.part("shell", shell)
    d.standin("light", Pos(0, 0, -20) * Cylinder(15, 5, align=BOTTOM))
    d.line("shell", (-50, 0, -18), (1, 0, 0), [7.43, 30.6, 7.43])
    d.clearance("light", "shell", 0.25, 0.35)
    d.route("light", [move(z=-20)], gap=0.2)


@case("wall")
def fault_sculpted_shell_too_thin(d):
    """The deepest flutes eat into the wall when the inside isn't shaped with the outside."""
    d.part("shell", fluted(28) - Sphere(26) - Pos(0, 0, -60) * Box(99, 99, 80))


def snap_box(lip=0.5):
    box = Box(40, 30, 20, align=BOTTOM) - Pos(0, 0, 2) * Box(36, 26, 20, align=BOTTOM)
    lid = Pos(0, 0, 20.1) * Box(40, 30, 2, align=BOTTOM) + Pos(0, 0, 15.1) * (Box(35.6, 25.6, 5.5, align=BOTTOM) - Box(32, 22, 5.5, align=BOTTOM))
    for s in (1, -1):
        box -= Pos(18 * s, 0, 16.5) * Box(1.6, 10.4, 1.4)
        lid += Pos((17.8 - 0.5 + lip / 2) * s, 0, 16.5) * Box(1 + lip, 10, 1)
    return box, lid


@case(None)
def good_snap_lid(d):
    box, lid = snap_box()
    d.part("box", box)
    d.part("lid", lid, up=(0, 0, -1))
    d.route("lid", [move(z=15)], flex=0.4)
    d.held("lid", (0, 0, 1), within=0.3, bite=0.25)


@case(None)
def good_bayonet_turns_then_lifts(d):
    """Needs a turn before it lifts: exercises rotation in routes."""
    ring = Cylinder(15, 10, align=BOTTOM) - Cylinder(11, 10, align=BOTTOM)
    roof = Pos(0, 0, 8) * (Cylinder(12, 2, align=BOTTOM) - Cylinder(9, 2, align=BOTTOM)) - Box(30, 7, 40)
    plug = Cylinder(8.5, 14, align=BOTTOM) + Rot(0, 0, 90) * (Pos(0, 0, 5) * Box(20.6, 5, 2, align=BOTTOM))
    d.part("ring", ring + roof)
    d.part("plug", plug)
    d.route("plug", [move(turn=90), move(z=20)], gap=0.1)
    d.held("plug", (0, 0, 1), within=1.1, bite=0.8)


@case(None)
def good_overlapping_shells(d):
    """Boxes pushed into each other: how many downloads, and our first models, are built."""
    d.part("m", stl(d.tmp, np.concatenate([cc.shape_triangles(Pos(x, 0, 0) * Box(10, 10, 10), 0.01) for x in (0, 9.9, 15)])))


@case(None)
def good_screw_thread(d):
    """A nut six turns down a coarse bolt: unscrews freely, can't be pulled straight off."""
    def rod(r, h, z0):
        path = Pos(0, 0, z0 + 4) * Helix(4, h - 8, r - 0.3)
        tooth = Plane((r - 0.3, 0, z0 + 4), x_dir=(1, 0, 0), z_dir=path % 0) * Polygon((0, -1.4), (1.8, -0.4), (1.8, 0.4), (0, 1.4), align=None)
        return Pos(0, 0, z0) * Cylinder(r, h, align=BOTTOM) + sweep(tooth, path=path, is_frenet=True)
    d.part("bolt", rod(15, 20, 0))
    lead = Cone(17.3, 15.3, 2, align=BOTTOM)               # lead-in at both ends; without it the thread runs out in a feather edge
    d.part("nut", Cylinder(22, 10, align=BOTTOM) - rod(15.3, 44, -12) - lead - Pos(0, 0, 10) * Rot(180, 0, 0) * lead)
    d.route("nut", [move(z=24, turn=360 * 6)])
    d.held("nut", (0, 0, 1), within=0.6, bite=0.8)


@case(None)
def good_download_made_deeper(d):
    """Cut and add to a mesh we don't have CAD for."""
    body = cc.load_mesh(stl(d.tmp, cc.shape_triangles(Cylinder(20, 10, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(17, 10, align=BOTTOM), 0.01)))
    body = body + Pos(0, 0, 10) * (Cylinder(20, 5, align=BOTTOM) - Cylinder(17, 5, align=BOTTOM)) - Pos(0, 0, 8) * Box(6, 60, 6)
    d.part("cup", body.moved(move(z=3)))
    d.size("cup", (40, 40, 15))
    d.line("cup", (0, 0, -5), (0, 0, 1), [2])
    d.line("cup", (-50, 0, 8), (1, 0, 0), [3, 34, 3])
    d.line("cup", (0, -50, 11), (0, 1, 0), [])


@case(None, slicer=True)
def good_boxes_sharing_a_corner_cut_cleanly(d):
    """Our first models were stacks of boxes sharing exact corners; taken for one body, their overlap never merged."""
    boxes = [Box(10, 10, 10, align=Align.MIN), Box(30, 4, 4, align=Align.MIN), Box(4, 30, 4, align=Align.MIN)]
    body = cc.load_mesh(stl(d.tmp, np.concatenate([cc.shape_triangles(b, 0.01) for b in boxes])))
    d.part("m", body & Box(80, 80, 12))
    d.expect("volume", body.man.volume(), 10 * 10 * 10 + 2 * 20 * 4 * 4, 0.1)


@case(None)
def good_needs_and_arms(d):
    d.material = "PETG"
    d.part("block", Box(20, 20, 30) - Cylinder(2.8, 30))
    d.part("pin", Cylinder(2.5, 40))
    d.held("pin", (1, 0, 0), within=0.4, bite=1)
    d.part("latch", Pos(50, 0, 0) * beam(14, 1.6, 6))
    d.arm("latch", "latch", (50, 0, 3), (1, 0, 0), (0, 1, 0), bend=0.7, often=True)
    d.part("hook", Pos(0, 60, 0) * beam(30, 8, 12), up=(1, 0, 0))
    d.arm("hook", "hook", (0, 60, 6), (1, 0, 0), (0, 1, 0), load=10)
    d.need("the pin can't shift sideways", "held:pin")


# ---------- geometry faults ----------

@case("bodies", "warn")
def fault_loose_shell_in_a_download(d):
    d.part("m", stl(d.tmp, np.concatenate([cc.shape_triangles(Pos(x, 0, 0) * Box(10, 10, 10), 0.01) for x in (0, 9, 30)])))


@case("boolean")
def fault_boolean_drops_a_body(d):
    """What OCCT did to a thread in ModelRift's test: the union returns one operand and calls it valid."""
    from build123d.topology import Shape
    audited = Shape._bool_op
    audit = d.audit
    real = audit._orig
    audit._orig = lambda shape, args, tools, op: args[0]
    try:
        body = Cylinder(10, 20) + Pos(0, 0, 10) * Cylinder(6, 20)
    finally:
        audit._orig = real
    assert Shape._bool_op is audited
    d.part("body", body)


@case("boolean")
def fault_small_boss_dropped(d):
    audit = d.audit
    real = audit._orig
    audit._orig = lambda shape, args, tools, op: args[0]
    try:
        body = Box(60, 60, 10) + Pos(20, 20, 6) * Box(2, 2, 2)
    finally:
        audit._orig = real
    d.part("body", body)


@case("boolean")
def fault_boss_dropped_from_a_big_ball(d):
    """Round surfaces get a volume allowance big enough to hide this one; the position check doesn't."""
    audit = d.audit
    real = audit._orig
    audit._orig = lambda shape, args, tools, op: args[0]
    try:
        body = Sphere(40) + Pos(0, 0, 41) * Box(6, 6, 6)
    finally:
        audit._orig = real
    d.part("body", body)


@case("valid")
def fault_open_kernel_solid(d):
    from build123d import Shell
    b = Box(10, 10, 10)
    d.part("box", Solid(Shell(b.faces()[:-1])))


@case("bodies")
def fault_floating_piece(d):
    d.part("body", Compound([Box(20, 20, 5), Pos(0, 0, 10) * Box(5, 5, 2)]))


def stl(tmp, tris):
    p = tmp / f"m{len(list(tmp.iterdir()))}.stl"
    cc.meshtool.write_stl([tuple(t) for t in np.asarray(tris).reshape(-1, 9)], p)
    return p


@case("closed")
def fault_hole_in_mesh(d):
    d.part("m", stl(d.tmp, cc.shape_triangles(Box(20, 20, 20), 0.01)[:-1]))


@case("closed")
def fault_one_facet_flipped(d):
    t = cc.shape_triangles(Box(20, 20, 20), 0.01)
    t[3] = t[3][::-1]
    d.part("m", stl(d.tmp, t))


@case("export-volume")
def fault_inside_out(d):
    d.part("m", stl(d.tmp, cc.shape_triangles(Box(20, 20, 20), 0.01)[:, ::-1]))


def tampered(change):
    """Corrupt the file between export and read-back."""
    real = cc.read_triangles
    cc.read_triangles = lambda p: change(real(p))
    return lambda: setattr(cc, "read_triangles", real)


@case("export-size")
def fault_export_scaled(d):
    d.undo = tampered(lambda t: t * 1.01)
    d.part("box", Box(20, 20, 20))


@case("export-accuracy")
def fault_coarse_curves(d):
    """A round hole meshed coarsely comes out undersized; looks fine, prints tight."""
    real = cc.face_meshes
    cc.face_meshes = lambda shape, tol: real(shape, 0.15)
    d.undo = lambda: setattr(cc, "face_meshes", real)
    d.part("ring", Cylinder(34, 10) - Cylinder(30, 10))


@case("slicer", slicer=True)
def fault_slicer_rejects(d):
    d.part("m", stl(d.tmp, cc.shape_triangles(Box(20, 20, 20), 0.01)[:-2]))


@case("bed")
def fault_too_big(d):
    d.part("bar", Box(300, 20, 20))


@case("void")
def fault_shell_never_opened(d):
    """Meant as an open tray. The usual AI shell mistake: one valid, closed, right-sized solid with a lid on."""
    d.part("tray", Box(80, 50, 30) - Box(76, 46, 26))
    d.size("tray", (80, 50, 30))


@case("void")
def fault_sculpted_shell_never_opened(d):
    d.part("ball", cc.mesh_of(Sphere(20), edge=3) - cc.mesh_of(Sphere(17), edge=3))


@case("void", "warn")
def fault_sealed_hollow_in_a_download(d):
    cc.meshtool.write_stl([tuple(t) for t in cc.shape_triangles(Box(30, 30, 30) - Box(20, 20, 20), 0.01).reshape(-1, 9)], d.tmp / "cube.stl")
    d.part("cube", d.tmp / "cube.stl")


@case(None)
def good_hollow_on_purpose(d):
    d.part("float", Box(30, 30, 30) - Box(20, 20, 20), voids=1)
    d.part("ball", Pos(60, 0, 0) * Sphere(12) - Pos(60, 0, 0) * Sphere(9), voids=1)
    d.part("tray", Pos(0, 60, 0) * (Box(80, 50, 30) - Pos(0, 0, 2) * Box(76, 46, 30)))


@case("wall")
def fault_paper_thin_wall(d):
    d.part("cup", Cylinder(20, 30, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(19.7, 30, align=BOTTOM))


@case("wall")
def fault_thin_skin_over_pocket(d):
    """A pocket that stops 0.1 mm short of the face: nothing shows from outside."""
    d.part("plate", Box(60, 60, 10, align=BOTTOM) - Pos(10, 5, 0.1) * Cylinder(3, 5, align=BOTTOM))


@case(None)
def good_two_layer_floor(d):
    """Floors are laid as layers: two are enough, though the same 0.4 mm standing up is under one line."""
    d.part("tray", Box(40, 40, 10, align=BOTTOM) - Pos(0, 0, 0.4) * Box(36, 36, 20, align=BOTTOM))


@case("wall", "warn")
def fault_one_layer_floor(d):
    d.part("tray", Box(40, 40, 10, align=BOTTOM) - Pos(0, 0, 0.25) * Box(36, 36, 20, align=BOTTOM))


@case("wall")
def fault_thin_floor_stood_on_edge(d):
    """The tray that passes above, printed on its side: the floor is now a wall."""
    d.part("tray", Box(40, 40, 10, align=BOTTOM) - Pos(0, 0, 0.4) * Box(36, 36, 20, align=BOTTOM), up=(1, 0, 0))


@case("gap", "warn")
def fault_slot_that_will_fuse(d):
    d.part("block", Box(30, 30, 10) - Pos(5, 0, 0) * Box(0.1, 20, 20))


@case("support", "warn")
def fault_printed_the_wrong_way_up(d):
    d.part("table", Box(5, 5, 30, align=BOTTOM) + Pos(0, 0, 30) * Box(60, 60, 3, align=BOTTOM))


# ---------- dimension faults ----------

@case("size")
def fault_wrong_length(d):
    d.part("bar", Box(50, 20, 10))
    d.size("bar", (50.2, 20, 10))


@case("line")
def fault_hole_missing(d):
    d.part("bar", Box(50, 20, 10))
    d.line("bar", (-50, 0, 0), (1, 0, 0), [22.5, 5, 22.5])


@case("line")
def fault_hole_is_radius_not_diameter(d):
    d.part("bar", Box(50, 20, 10) - Cylinder(5, 10))
    d.line("bar", (-50, 0, 0), (1, 0, 0), [22.5, 5, 22.5])


@case("line")
def fault_seat_off_by_a_quarter_mm(d):
    """A round seat read 0.25 mm small was a real mistake of ours."""
    seat = Cylinder(34, 10) - Cylinder(30, 10)
    d.part("ring", seat)
    d.line("ring", (-50, 0, 0), (1, 0, 0), [4, 59.75, 4])


@case("expect")
def fault_expected_number(d):
    b = Box(10, 10, 10)
    d.part("b", b)
    d.expect("volume", b.volume, 1001)


# ---------- fit faults ----------

@case("overlap")
def fault_parts_collide_unnoticed(d):
    d.part("a", Box(20, 20, 20))
    d.part("b", Pos(19.5, 0, 0) * Box(20, 20, 20))


@case("clearance")
def fault_gap_too_tight(d):
    d.part("block", Box(20, 20, 30) - Cylinder(2.6, 30))
    d.part("pin", Cylinder(2.5, 40))
    d.clearance("pin", "block", 0.3)


@case("clearance")
def fault_gap_too_loose(d):
    d.part("block", Box(20, 20, 30) - Cylinder(3.5, 30))
    d.part("pin", Cylinder(2.5, 40))
    d.clearance("pin", "block", 0.2, 0.4)


@case("press")
def fault_press_fit_has_no_grip(d):
    d.part("block", Box(20, 20, 30) - Cylinder(2.5, 30))
    d.part("pin", Cylinder(2.5, 40))
    d.press("pin", "block", 0.05, 0.15)


@case("route")
def fault_sealed_inside(d):
    """Fits perfectly in place; can never be put in."""
    d.part("case", Box(30, 30, 30) - Box(20, 20, 20))
    d.standin("cell", Box(18, 18, 18))
    d.route("cell", [move(z=60)])


@case("route")
def fault_route_stops_before_its_out(d):
    """5 mm of headroom in a sealed box isn't a way out."""
    d.part("case", Box(30, 30, 30) - Box(20, 20, 24))
    d.standin("cell", Pos(0, 0, -3) * Box(18, 18, 18))
    d.route("cell", [move(z=5)])


@case("route")
def fault_thin_bar_across_the_way(d):
    """Clear at the start and at the end; a 0.5 mm bar crosses the path between."""
    d.part("tube", Box(30, 30, 80, align=BOTTOM) - Box(20, 20, 80, align=BOTTOM) + Pos(0, 0, 60) * Box(30, 2, 0.5))
    d.standin("cell", Pos(0, 0, 1) * Box(18, 18, 18, align=BOTTOM))
    d.route("cell", [move(z=120)])


@case("route")
def fault_tight_spot_on_the_way(d):
    tube = Box(30, 30, 80, align=BOTTOM) - Box(20, 20, 80, align=BOTTOM)
    tube += Pos(0, 0, 60) * (Box(20, 20, 4) - Box(18.2, 18.2, 4))
    d.part("tube", tube)
    d.standin("cell", Pos(0, 0, 1) * Box(18, 18, 18, align=BOTTOM))
    d.route("cell", [move(z=100)], gap=0.3)


@case("route")
def fault_blocked_while_turning(d):
    """Clear before and after a half turn, not during it."""
    d.part("post", Pos(0, 12, 0) * Cylinder(3, 10) + Pos(0, 0, -6) * Box(40, 40, 2))
    d.part("arm", Pos(0, 0, 0) * Box(30, 4, 8))
    d.route("arm", [move(turn=180), move(z=30)])


@case("route")
def fault_snap_bends_too_far(d):
    box, lid = snap_box(lip=0.9)
    d.part("box", box)
    d.part("lid", lid)
    d.route("lid", [move(z=15)], flex=0.4)


@case("held")
def fault_nothing_retains_it(d):
    """Sits nicely in an open seat and falls out when turned over."""
    d.part("cup", Cylinder(20, 10, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(15.2, 10, align=BOTTOM))
    d.standin("puck", Pos(0, 0, 2) * Cylinder(15, 6, align=BOTTOM))
    d.held("puck", (0, 0, 1))


@case("held")
def fault_rattles(d):
    """Held, but only after 1 mm of free play."""
    case_ = Box(30, 30, 30) - Box(20, 20, 20)
    d.part("case", case_)
    d.standin("cell", Box(18, 18, 18))
    d.held("cell", (0, 0, 1), within=0.95)


@case("held")
def fault_tiny_bead_in_front_of_a_wall(d):
    """The bead touches first and holds nothing; the ceiling 1.5 mm on must not count as its grip."""
    cup = Cylinder(20, 12, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(15.2, 7.5, align=BOTTOM)
    cup += Pos(0, 0, 8.2) * (Cylinder(15.5, 0.5, align=BOTTOM) - Cylinder(14.95, 0.5, align=BOTTOM))
    d.part("cup", cup)
    d.standin("puck", Pos(0, 0, 2) * Cylinder(15, 6, align=BOTTOM))
    d.held("puck", (0, 0, 1), within=0.5, bite=0.4)


@case("held", "unchecked")
def fault_held_only_the_easy_way(d):
    """Proving it can't fall through the floor must not hide that the top is open."""
    d.part("cup", Cylinder(20, 10, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(15.2, 10, align=BOTTOM))
    d.standin("puck", Pos(0, 0, 2) * Cylinder(15, 6, align=BOTTOM))
    d.held("puck", (0, 0, -1))


def puck_in_cup(d, key):
    """A round puck with a foot 14 mm off centre, pinched at the sides; the key is the block beside the foot."""
    cup = Cylinder(20, 10, align=BOTTOM) - Pos(0, 0, 3) * Cylinder(15.2, 10, align=BOTTOM) - Pos(0, 0, 1.5) * Cylinder(15.2, 5, align=BOTTOM)
    cup += [Pos(s * 15.4, 0, 3) * Box(1, 4, 6, align=BOTTOM) for s in (-1, 1)]
    if key:
        cup += [Pos(12, s * 2.2, 1) * Box(4, 1.6, 1.8, align=BOTTOM) for s in (-1, 1)]
    d.part("cup", cup)
    d.standin("puck", Pos(0, 0, 3) * Cylinder(15, 6, align=BOTTOM) + Pos(12, 0, 2) * Cylinder(1, 2, align=BOTTOM))
    d.press("puck", "cup", 0.02, 0.2)
    d.wont_turn("puck", (0, 0, 1), within=8, bite=0.4)


@case("held")
def fault_round_thing_spins(d):
    """Held every way it can slide, but free to spin: pushing a switch on it would just turn it."""
    puck_in_cup(d, key=False)


@case("held")
def fault_pinch_mistaken_for_a_stop(d):
    """Pinched at the sides, open at the top: the pinch is already there at rest and stops nothing."""
    puck_in_cup(d, key=True)
    d.held("puck", (0, 0, 1), within=0.5, bite=0.05, pinched=True)


@case(None)
def good_round_thing_keyed_by_its_foot(d):
    puck_in_cup(d, key=True)


@case("arm")
def fault_snap_too_short(d):
    d.material = "PLA"
    d.part("b", beam(6, 1.6, 6))
    d.arm("latch", "b", (0, 0, 3), (1, 0, 0), (0, 1, 0), bend=0.7)


@case("arm")
def fault_hook_printed_standing_up(d):
    """Strong enough lying down, not with the layers pulled apart."""
    d.material = "PLA"
    d.part("b", beam(40, 6, 10), up=(1, 0, 0))
    d.arm("hook", "b", (0, 0, 5), (1, 0, 0), (0, 1, 0), load=20)


@case("arm")
def fault_arm_thinned_halfway(d):
    """Thick enough where it starts; a notch further out is what breaks."""
    d.material = "PLA"
    d.part("b", beam(40, 8, 10) - Pos(15, 5, 0) * Box(4, 8, 40))
    d.arm("hook", "b", (0, 0, 5), (1, 0, 0), (0, 1, 0), load=30)      # 11 MPa without the notch, 19 with it, limit 17


@case("arm")
def fault_snap_bends_further_than_thought(d):
    """The bend comes from the route, so nobody can type a kinder number."""
    d.material = "PLA"
    d.part("latch", beam(14, 3.5, 6) + Pos(13, 2.1, 0) * Box(2, 1.2, 6, align=BOTTOM))
    d.standin("post", Pos(10, 5, 0) * Box(3, 6.2, 6, align=BOTTOM))
    d.route("latch", [move(x=-60)], flex=1)
    d.arm("latch", "latch", (0, 0, 3), (1, 0, 0), (0, 1, 0), bend="route:latch")


@case("arm", "warn")
def fault_passes_with_nothing_to_spare(d):
    d.material = "PLA"
    d.part("b", beam(9.5, 1.6, 6))
    d.arm("latch", "b", (0, 0, 3), (1, 0, 0), (0, 1, 0), bend=0.7)


@case("need")
def fault_need_without_its_check(d):
    d.part("b", Box(10, 10, 10))
    d.need("the lid stays shut", "held:lid")


@case("need")
def fault_need_not_met(d):
    d.part("b", Box(10, 10, 10))
    d.size("b", (10, 10, 12))
    d.need("fits the slot", "size:b")


@case("held")
def fault_lip_too_small_to_hold(d):
    cup = Cylinder(20, 12, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(15.2, 10, align=BOTTOM)
    cup += Pos(0, 0, 8.3) * (Cylinder(16, 1, align=BOTTOM) - Cylinder(14.9, 1, align=BOTTOM))
    d.part("cup", cup)
    d.standin("puck", Pos(0, 0, 2) * Cylinder(15, 6, align=BOTTOM))
    d.held("puck", (0, 0, 1), within=0.5, bite=0.4)


# ---------- what a pass doesn't cover must be said ----------

@case("held", "unchecked")
def silence_about_retention(d):
    d.part("cup", Cylinder(20, 10, align=BOTTOM) - Pos(0, 0, 2) * Cylinder(15.2, 10, align=BOTTOM))
    d.standin("puck", Pos(0, 0, 2.1) * Cylinder(15, 6, align=BOTTOM))
    d.route("puck", [move(z=20)])
    d.skip("cup", "base part")


@case("size", "unchecked")
def silence_about_size(d):
    d.part("b", Box(10, 10, 10))


def measurements() -> list[str]:
    """The measuring tools against shapes whose answers are known."""
    import cad
    wrong = []
    cyl = Cylinder(30, 10)                       # a coarse mesh left on a shape must not leak into a fine one
    cc.shape_triangles(cyl, 0.5)
    short = 60 - cc.alternating(cc.ray_spans(cc.shape_triangles(cyl, 0.01), (-50, 1.234, 0), (1, 0, 0)))[0] - 2 * (30 - (900 - 1.234 ** 2) ** 0.5)
    if not 0 <= short <= 0.021:
        wrong.append(f"curve meshed {short:.3f} mm undersize across the diameter, limit 0.02")
    disc = cc.shape_triangles(Cylinder(30, 10) - Cylinder(5, 10) + Pos(50, 0, 0) * Box(10, 10, 10), cc.EXPORT_TOL)
    with tempfile.TemporaryDirectory() as t:
        got = cad.section({"disc": disc}, "z", 0.0, Path(t) / "a.png", [("v", 0.0)])["disc"]
    if sorted(c["diameter"] for c in got["circles"]) != [10.0, 60.0]:
        wrong.append(f"section circles {got['circles']}, should be 60 and 10")
    spans = got["scans"]["v=0.00"]["solid_gap_solid"]
    if not np.allclose(spans, [25, 10, 25, 15, 10], atol=0.021):
        wrong.append(f"section scan {spans}, should be 25/10/25/15/10")
    two = np.concatenate([cc.shape_triangles(Pos(x, 0, 0) * Box(10, 10, 10), 0.01) for x in (0, 6)])
    if not np.allclose(cc.alternating(cc.ray_spans(two, (-20, 0, 0), (1, 0, 0))), [16]):
        wrong.append("overlapping shells should measure as one solid")
    # fits with a known answer: a tab 0.70 mm into a wall, a lip with 1.00 mm of bite and only 0.4 mm thick
    box, lid = (cc.manifold_of(cc.shape_triangles(s, 0.01)) for s in snap_box(lip=0.9))
    got = cc.Runner.in_the_way(lid.translate((0, 0, 2)), box, (0, 0, 1))
    if abs(got - 0.70) > 0.02:
        wrong.append(f"snap flex {got:.3f}, should be 0.70")
    lip = cc.manifold_of(cc.shape_triangles(Cylinder(20, 0.4) - Cylinder(14, 0.4), 0.004))
    puck = cc.manifold_of(cc.shape_triangles(Cylinder(15, 6), 0.004))
    got = cc.Runner.in_the_way(puck, lip, (0, 0, 1))
    if abs(got - 1.0) > 0.02:
        wrong.append(f"lip bite {got:.3f}, should be 1.00")
    # a picture must show the inside when cut, and the parts in new places when taken apart
    from PIL import Image
    can = {"can": cc.shape_triangles(Box(20, 20, 20) - Box(16, 16, 16), 0.01), "ball": cc.shape_triangles(Sphere(5), 0.05)}
    red = {}
    with tempfile.TemporaryDirectory() as t:
        for label, kw in {"closed": {}, "cut": {"cut": ("x", 0.0)}, "apart": {"apart": {"ball": cc.Runner.pose([move(z=30)], 1)}}}.items():
            cad.picture(can, Path(t) / "a.png", [(1, 0.001, 0.001)], size=200, **kw)
            with Image.open(Path(t) / "a.png") as im:
                px = np.asarray(im).astype(int)
            red[label] = float(((px[..., 0] > px[..., 2] + 20)).mean())
    if red["closed"] > 0 or abs(red["cut"] - np.pi * 25 / 21 ** 2) > 0.02 or red["apart"] < 0.01:
        wrong.append(f"pictures: share showing the hidden ball {red}")
    # bending stiffness against the textbook: a solid 10 mm rod, and a 20 x 10 bar with 2 walls and no infill
    for shape, walls, infill, want in ((Cylinder(5, 50), 1, 100, np.pi * 10 ** 4 / 64),
                                       (Box(10, 20, 50), 2, 0, (20 * 10 ** 3 - 18.32 * 8.32 ** 3) / 12)):
        d = Design("t", material="PLA", walls=walls, infill=infill)
        run = cc.Runner(d, Path("."))
        run.man["p"] = cc.manifold_of(cc.shape_triangles(shape, 0.01))
        got = run.section_at("p", np.zeros(3), np.array([0, 0, 1.0]), np.array([1.0, 0, 0]), 5)[0]
        if abs(got / want - 1) > 0.01:
            wrong.append(f"second moment {got:.1f} mm4, should be {want:.1f}")
    return wrong


def around_the_checks() -> tuple[set, list[str]]:
    """Faults in the script and the hand-over to the slicer rather than in a shape."""
    import json
    from types import SimpleNamespace as NS
    from slicer import design_problem
    caught, wrong = set(), []
    said = cc.unsourced("d = Design('t')\nWANT = [1, 2]\nd.size('x', WANT)\nA = 8.0\nB = d.dim('b', 2, 'measured')\nC = B + 1\nD = (1, 2)\nNAME = 'x'\n")
    if [s.split(" =")[0] for s in said] == ["A", "D"]:
        caught.add("source")
    d = Design("t")
    d.part("b", Box(1, 1, 1))
    d.size("b", (1, 1, 1))
    if cc.dropped(d, {"declared": [["size", "b"], ["held", "b"]]}) == ["held b"]:
        caught.add("dropped")
    for bad, why in ((lambda: d.part("B", Box(1, 1, 1)), "names that differ only in case"),
                     (lambda: d.route("b", [move(z=1)], gap=0.3, flex=0.1), "gap and flex together")):
        try:
            bad()
            wrong.append(f"{why} should be refused")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "design.py").write_text('d.standin("cell", "cell.step")')
        (t / "cell.step").write_text("one")
        (t / "b.stl").write_text("solid")
        run = NS(results=[{"level": "ok"}], files={"b": t / "b.stl"})

        def gate(label, want):
            got = design_problem(t / "b.stl")
            if (want is None) != (got is None) or want and want not in got:
                wrong.append(f"slicing gate, {label}: said {got!r}")
        gate("never checked", "never checked")
        cc.write_report(t / "checks", t / "design.py", d, run, [])
        gate("passing and current", None)
        (t / "cell.step").write_text("two")
        gate("stand-in file changed", "cell.step changed")
        (t / "cell.step").write_text("one")
        (t / "b.stl").write_text("other")
        gate("other STL", "not the one")
        (t / "b.stl").write_text("solid")
        run.results[0]["level"] = "fail"
        cc.write_report(t / "checks", t / "design.py", d, run, [])
        gate("failing", "fail")
        (t / "design.py").write_text("changed")
        gate("design edited", "design.py changed")
    shipped = cc.FITS
    with tempfile.TemporaryDirectory() as t:            # a table with one user's measured gaps on top of the shipped rows
        cc.FITS = Path(t) / "fits.md"
        measured = "".join(f"| PETG | {kind} | upright | printed | 6 round | {gap} | tried-once | test |\n" for kind, gap in (("press", 0.1), ("slide", 0.15)))
        text = shipped.read_text(encoding="utf-8")
        cc.FITS.write_text(text.replace("| any | press |", measured + "| any | press |", 1), encoding="utf-8")
        rows = cc.fit_table()
        d = Design("t", material="PETG")
        d.fit("slide", size=6)
        d.fit("slide", size=60)
        d.fit("slide", size=6, shape="flat")
        d.fit("slide")
        if [x["assumed"] for x in d.dims] != [False, True, True, True]:
            wrong.append("a fit tested on a 6 mm round pin should be ASSUMED for other sizes and shapes")
    cc.FITS = shipped
    for (mat, kind, hole, brand), want in {("PETG", "slide", "upright", ""): "PETG", ("ABS", "slide", "upright", ""): "any",
                                           ("PLA", "print-in-place", "sideways", ""): "any", ("PETG", "press", "upright", "real"): "any"}.items():
        got = cc.lookup_fit(rows, mat, kind, hole, "", brand or "printed")
        if not got or got["material"] != want:
            wrong.append(f"fits.md lookup {mat} {kind} {hole}: got {got and got['material']}, wanted the {want} row")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "design.py").write_text("x")
        (t / "b.stl").write_text("solid")
        d = Design("t", material="PETG")
        d.fit("slide", size=6)
        if not d.dims[0]["assumed"]:
            wrong.append("a gap from the general rows should be ASSUMED")
        d.part("b", beam(10, 3, 6))
        d.arm("a", "b", (0, 0, 3), (1, 0, 0), (0, 1, 0), load=1)
        cc.write_report(t / "checks", t / "design.py", d, NS(results=[{"level": "ok"}], files={"b": t / "b.stl"}), [])
        if "designed and checked for PETG" not in (design_problem(t / "b.stl", "Elegoo PLA @ECC") or ""):
            wrong.append("slicing gate let a PETG design through on PLA")
        for walls, infill, fine in ((3, "15%", True), (4, "20%", True), (2, "15%", False), (3, "10%", False)):
            got = design_problem(t / "b.stl", "PETG", {"wall_loops": walls, "sparse_infill_density": infill})
            if (got is None) != fine:
                wrong.append(f"slicing gate, {walls} walls and {infill} infill: said {got!r}")
        rep = json.loads((t / "checks" / "report.json").read_text())
        rep["thin_floor"] = 0.4
        (t / "checks" / "report.json").write_text(json.dumps(rep))
        for layer, fine in (("0.2", True), ("0.28", False)):
            got = design_problem(t / "b.stl", "PETG", {"wall_loops": 3, "sparse_infill_density": "15%", "layer_height": layer})
            if (got is None) != fine:
                wrong.append(f"slicing gate, 0.4 mm floor at {layer} layers: said {got!r}")
        rep["fits"][0]["gap"] += 0.1
        (t / "checks" / "report.json").write_text(json.dumps(rep))
        if "fits.md now gives" not in (design_problem(t / "b.stl", "PETG") or ""):
            wrong.append("slicing gate missed a changed gap in fits.md")
    return caught, wrong


def run_case(i: int) -> tuple[bool, str]:
    name, check, level, fn, kw = CASES[i]
    audit, t1 = cc.BooleanAudit(), time.time()
    audit.install()
    d = Design(name)
    d.audit, d.undo = audit, lambda: None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d.tmp = Path(tmp) / "in"
        d.tmp.mkdir()
        try:
            fn(d)
            audit.remove()
            res = cc.Runner(d, Path(tmp) / "out", audit, slicer=kw.get("slicer", check is None)).run()
            fails = [f"{r['check']} {r['what']}: {r['text']}" for r in res if r["level"] == "fail"]
            if check is None:
                ok, said = not fails, "; ".join(fails) or "nothing failed"
            else:
                hits = [r["text"] for r in res if r["check"] == check and r["level"] == level]
                ok, said = bool(hits), hits[0] if hits else f"NOT CAUGHT by {check}" + (f" (failed instead: {'; '.join(fails)})" if fails else "")
        except Exception:
            ok, said = False, "crashed: " + traceback.format_exc(limit=-3)
        finally:
            d.undo()
            audit.remove()
    took = time.time() - t1
    return ok, said + (f"  [{took:.0f} s]" if took > 5 else "")


def main() -> int:
    from concurrent.futures import ProcessPoolExecutor
    failed, caught, t0 = [], set(), time.time()
    with ProcessPoolExecutor(4) as pool:                       # separate processes: the boolean audit patches the library
        known, script = pool.submit(measurements), pool.submit(around_the_checks)
        for (name, check, *_), (ok, said) in zip(CASES, pool.map(run_case, range(len(CASES)))):
            if ok and check:
                caught.add(check)
            if not ok:
                failed.append(name)
            print(f"{'ok  ' if ok else 'BAD '} {name}: {said}", flush=True)
        more, wrong = script.result()
        wrong = known.result() + wrong
    caught |= more
    for w in wrong:
        failed.append("measurements")
        print("BAD  measurement:", w)
    for c in cc.CHECKS:
        if c not in caught:
            failed.append(c)
            print(f"BAD  check '{c}' has no planted fault that it catches")
    print(f"\n{'ALL GOOD' if not failed else 'BROKEN: ' + ', '.join(failed)}: {len(CASES)} cases, "
          f"{len(cc.CHECKS)} checks, {time.time() - t0:.0f} s")
    return 1 if failed else 0
