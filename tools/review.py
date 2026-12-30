"""Check a sliced G-code (or a .3mf with G-code inside) and render preview images.

Usage:
  python review.py FILE.gcode|FILE.3mf [--out DIR] [--layers 10,52] [--view [--turn DEG] [--cut MM]]

Writes PNGs and report.json to DIR (default: <file folder>/review/) and prints the report.
Images (0.5 mm per pixel, bed coordinates, Z up on the side views):
  side_xz.png / side_yz.png   whole print seen from the front / from the left
  layer_001.png               first layer
  layer_NNN.png               flagged layers (and --layers); the layer below shows dark
  issues.png                  top view: footprint in grey, problems in colour
  view.png                    only with --view: the print in 3D, line by line. PINK = nothing joins it to the bed yet when
                              it's printed. Support is blue, or YELLOW where the part shuts it in. --turn DEG walks round it.
                              --cut 0 cuts it open through the middle (5 = 5 mm nearer you) and shows the infill in
                              orange. Takes 10 s to 2 min; needs numpy
Colours: grey walls, light grey infill, white top/bottom skin, blue bridges,
orange overhang walls, red support, pink support interface, green brim,
MAGENTA = printed over air (nothing under it), YELLOW = support standing on the part.

Checks (judgement guidance lives in knowledge/slicing-review.md):
  floating      walls / bottom skin with nothing within 1 mm below (no part, no support)
  air_skin      'Bottom surface' above layer 1 with nothing below: underside printed over air
  support_on_part  support resting on the model (scars, hard removal, fuses print-in-place gaps)
  support.shut_in_pct  how much of the support has the part all round it: it can only come out through the ends
  steep_overhang  walls shifted >~0.5 mm past the layer below (steeper than ~70 deg), unsupported
  bridges       longest stretch of bridge line over air, and open_ended: bridge lines whose end
                lands on nothing (a cantilever, not a bridge; it will droop)
  first layer   contact area vs height (tip-over / adhesion), brim, bed bounds
"""
from __future__ import annotations

import argparse
import math
import os
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config  # noqa: E402
from slicer import gcode_config, gcode_info  # noqa: E402

BED = config.bed()          # x, y, z in mm
PX = 0.5          # mm per image pixel
CELL = 1.0        # mm per check cell
STEP = 0.4        # mm between points sampled along a move

CAT = {"Outer wall": 1, "Inner wall": 1, "Gap infill": 1, "Sparse infill": 2,
       "Internal solid infill": 2, "Top surface": 3, "Bottom surface": 3,
       "Bridge": 4, "Internal Bridge": 2, "Overhang wall": 5, "Support": 6,
       "Support interface": 7, "Support transition": 6, "Brim": 8, "Skirt": 8}
FLOAT, ON_PART = 9, 10
COLOR = {0: (24, 24, 28), 1: (150, 150, 150), 2: (95, 95, 95), 3: (235, 235, 235),
         4: (60, 130, 255), 5: (255, 150, 30), 6: (220, 40, 40), 7: (255, 130, 170),
         8: (40, 170, 70), FLOAT: (255, 0, 255), ON_PART: (255, 230, 0), 99: (55, 55, 62)}
PRIORITY = {0: 0, 2: 1, 8: 2, 1: 3, 3: 4, 5: 5, 4: 6, 7: 7, 6: 8, ON_PART: 9, FLOAT: 10}
PART = {1, 2, 3, 4, 5}


# Bambu printers' G-code marks layers and line types with other words than everyone else's
BAMBU = (("CHANGE_LAYER", ";LAYER_CHANGE"), ("Z_HEIGHT: ", ";Z:"), ("LAYER_HEIGHT: ", ";HEIGHT:"), ("LINE_WIDTH: ", ";WIDTH:"), ("FEATURE: ", ";TYPE:"))


def usual_markers(text: str) -> str:
    if "\n; CHANGE_LAYER" in text:
        for theirs, usual in BAMBU:
            text = text.replace(f"\n; {theirs}", f"\n{usual}")
    return text


def read_gcode(path: Path) -> str:
    if path.suffix.lower() == ".3mf":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.endswith(".gcode")]
            if not names:
                raise SystemExit("no G-code inside this .3mf (slice it first)")
            return usual_markers(z.read(names[0]).decode("utf-8", "replace").replace("\r\n", "\n"))
    return usual_markers(path.read_text(encoding="utf-8", errors="replace"))


def layers(text: str):
    """Yield (z, height, [(cat, x0, y0, x1, y1), ...]) per layer. Arcs are split into chords."""
    z = h = 0.0
    x = y = 0.0
    cat = None
    segs: list = []
    started = False
    num = re.compile(r"([XYIJE])(-?[\d.]+)")
    for line in text.splitlines():
        if line.startswith(";"):
            if line.startswith(";LAYER_CHANGE"):
                if started:
                    yield z, h, segs
                segs, started = [], True
            elif line.startswith(";Z:"):
                z = float(line[3:])
            elif line.startswith(";HEIGHT:"):
                h = float(line[8:])
            elif line.startswith(";TYPE:"):
                cat = CAT.get(line[6:].strip())
            continue
        if not line.startswith(("G1 ", "G0 ", "G2 ", "G3 ")):
            continue
        p = dict(num.findall(line.split(";")[0]))
        nx, ny = float(p.get("X", x)), float(p.get("Y", y))
        e = float(p.get("E", 0))
        if e > 0 and cat and started and (nx != x or ny != y):
            if line[1] in "23":
                cx, cy = x + float(p.get("I", 0)), y + float(p.get("J", 0))
                r = math.hypot(x - cx, y - cy)
                a0, a1 = math.atan2(y - cy, x - cx), math.atan2(ny - cy, nx - cx)
                if line[1] == "2":  # clockwise
                    a1 = a1 - 2 * math.pi if a1 >= a0 else a1
                else:
                    a1 = a1 + 2 * math.pi if a1 <= a0 else a1
                n = max(1, int(abs(a1 - a0) * r / 2))
                px_, py_ = x, y
                for i in range(1, n + 1):
                    a = a0 + (a1 - a0) * i / n
                    qx, qy = (cx + r * math.cos(a), cy + r * math.sin(a)) if i < n else (nx, ny)
                    segs.append((cat, px_, py_, qx, qy))
                    px_, py_ = qx, qy
            else:
                segs.append((cat, x, y, nx, ny))
        x, y = nx, ny
    if started:
        yield z, h, segs


def points(seg):
    _, x0, y0, x1, y1 = seg
    n = max(1, int(math.hypot(x1 - x0, y1 - y0) / STEP))
    for i in range(n + 1):
        t = i / n
        yield x0 + (x1 - x0) * t, y0 + (y1 - y0) * t


def png(path: Path, rows: list[bytes], w: int):
    path.write_bytes(png_bytes(rows, w))


def png_bytes(rows: list[bytes], w: int, alpha=False) -> bytes:
    raw = b"".join(b"\0" + r for r in rows)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, len(rows), 8, 6 if alpha else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def thumbnail(text: str, size=144) -> bytes | None:
    """The sliced part as a small transparent PNG, seen from the front left like the slicer app draws it (no supports or
    brim). Drawn from the toolpaths, so scale, plate and modifiers are right. slicer.py puts it in the G-code. None: no part."""
    import numpy as np
    W = 2 * size                                              # drawn double, then averaged down
    parts = usual_markers(text).split("\n;LAYER_CHANGE")
    skip = max(1, len(parts) // W)                            # layers closer together than a pixel add nothing
    body, kind = [], ""
    for i, p in enumerate(parts[1:]):
        if i % skip == 0 or ";TYPE:Top surface" in p or i == len(parts) - 2:
            body.append(f"\n;LAYER_CHANGE{p}".replace("\n;Z:", f"\n{kind}\n;Z:", 1))
        at = p.rfind(";TYPE:")
        kind = p[at:].split("\n", 1)[0] if at >= 0 else kind
    c, s = math.cos(math.radians(35)), math.sin(math.radians(35))    # camera 35 deg up, turned 45 deg
    q = math.sqrt(0.5)
    lines = [(cat, z, h, (x0 - y0) * q, (x0 + y0) * q, (x1 - y1) * q, (x1 + y1) * q)      # across, away
             for z, h, segs in layers("".join(body)) for cat, x0, y0, x1, y1 in segs if cat in (1, 3, 4, 5)]
    if not lines:
        return None
    cat, z, h, u0, a0, u1, a1 = np.array(lines, dtype=float).T
    us, vs = np.r_[u0, u1], np.r_[z * c + a0 * s, z * c + a1 * s, (z - h) * c + a0 * s, (z - h) * c + a1 * s]
    mm = max(np.ptp(us), np.ptp(vs), 1) / (W * 0.9)           # mm per pixel
    ox, oy = W / 2 - (us.max() + us.min()) / 2 / mm, W / 2 + (vs.max() + vs.min()) / 2 / mm
    ln = np.hypot(u1 - u0, a1 - a0)
    half = 0.25 / mm                                          # half a line's width, in pixels
    n = np.maximum(1, ln / mm / max(0.7, half)).astype(int) + 1        # points along each line
    of = np.repeat(np.arange(len(n)), n)
    k = (np.arange(len(of)) - np.repeat(np.cumsum(n) - n, n)) / np.maximum(n[of] - 1, 1)
    u, a, zz = u0[of] + (u1 - u0)[of] * k, a0[of] + (a1 - a0)[of] * k, z[of]
    x, y, depth = ox + u / mm, oy - (zz * c + a * s) / mm, a * c - zz * s
    near = np.full(W * W, np.inf)                             # distance to the nearest thing seen at each pixel

    def draw(up, down, slope, on):
        """Each point as a small block of pixels, `up` above it to `down` below, getting `slope` farther per pixel down."""
        for dy in np.unique(np.clip(range(-math.ceil(up), math.ceil(down) + 1), -up, down)):
            for dx in np.unique(np.clip(range(-math.ceil(half), math.ceil(half) + 1), -half, half)):
                px, py = (x[on] + dx).astype(int), (y[on] + dy).astype(int)     # the margin keeps these inside
                np.minimum.at(near, py * W + px, depth[on] + dy * slope)
    draw(half * s, half * s, -mm * c / s, np.ones(len(of), bool))               # tops of the lines
    draw(0, float(np.median(h)) * skip * c / mm, mm * s / c, cat[of] != 3)      # sides of the walls
    near = near.reshape(size, 2, size, 2).transpose(0, 2, 1, 3).reshape(size, size, 4)
    seen = np.isfinite(near)
    alpha = seen.mean(2)
    near = np.pad(np.where(alpha > 0, np.where(seen, near, 0).sum(2) / np.maximum(seen.sum(2), 1), np.nan), 2, constant_values=np.nan)

    def slope(axis):
        """How fast the surface falls away: the gentler of the two sides, so an edge in front of something isn't a cliff."""
        to = np.stack([(np.roll(near, -k, axis) - near) / (2 * mm * k) for k in (-2, -1, 1, 2)])
        to = np.where(np.isfinite(to), to, 1e3)
        return np.take_along_axis(to, np.abs(to).argmin(0)[None], 0)[0][2:-2, 2:-2]
    right, down = slope(1), slope(0)
    right, down = np.where(np.abs(right) > 99, 0, right), np.where(np.abs(down) > 99, 0, down)
    light = (-0.3 * right - 0.5 * down + 0.8) / np.sqrt(right ** 2 + down ** 2 + 1)        # from the upper left, behind the camera
    m = 0.4 + 0.6 * np.clip(light, 0, 1)
    rgba = np.dstack([60 * m, 185 * m, 245 * m, 255 * alpha]).astype(np.uint8)
    return png_bytes([r.tobytes() for r in rgba], size, alpha=True)


def open_air(part: set, near: list) -> set:
    """The cells round the part on one layer that aren't shut in by it. `near`: cells to stay around."""
    x0, x1 = min(c[0] for c in near) - 1, max(c[0] for c in near) + 1
    y0, y1 = min(c[1] for c in near) - 1, max(c[1] for c in near) + 1
    seen, todo = {(x0, y0)}, [(x0, y0)]
    while todo:
        x, y = todo.pop()
        for c in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if c not in seen and c not in part and x0 <= c[0] <= x1 and y0 <= c[1] <= y1:
                seen.add(c)
                todo.append(c)
    return seen


def mid_air(stack) -> tuple:
    """For each layer, a grid of the 1 mm cells that nothing joins to the bed yet: a part that starts in mid-air stays an
    island until it meets the rest. Support counts as ground. Then the same for support cells shut in by the part.
    Returns both lots of grids and the bed position of cell 0,0."""
    import numpy as np
    ends = np.array([s[1:] for _, _, segs in stack for s in segs]).reshape(-1, 2)
    lo = np.floor(ends.min(0)).astype(int) - 2
    shape = tuple(np.ceil(ends.max(0)).astype(int) + 3 - lo)

    def grow(m):
        """One cell bigger all round, corners included. The margin is empty, so rolling over the edge is harmless."""
        m = m | np.roll(m, 1, 0) | np.roll(m, -1, 0)
        return m | np.roll(m, 1, 1) | np.roll(m, -1, 1)
    below, out, shut = [], [], []
    air, outline = np.ones(shape, bool), np.zeros(shape, bool)
    for i, (_, _, segs) in enumerate(stack):
        part, support = np.zeros(shape, bool), np.zeros(shape, bool)
        for cats, grid in ((PART, part), ((6, 7), support)):
            at = [q for s in segs if s[0] in cats for q in points(s)]
            if at:
                cells = np.array(at).astype(int) - lo
                grid[cells[:, 0], cells[:, 1]] = True
        held = part & grow(np.any(below, 0)) if below else part
        while (more := part & grow(held)).sum() > held.sum():
            held = more
        if part.any() or support.any():
            below = (below + [held | support])[-4:]                  # support stops a few layers short of the part
        outline = part if part.any() else outline                    # support can have layers of its own in between
        if i % 5 == 0:                                               # and an outline changes slowly
            air = np.zeros(shape, bool)
            air[tuple(np.array(list(open_air(set(map(tuple, np.argwhere(outline).tolist())), [(1, 1), (shape[0] - 2, shape[1] - 2)]))).T)] = True
        out.append(grow(part & ~held) & ~held)
        shut.append(~air)
    return np.array(out), np.array(shut), lo


def view(text: str, dest: Path, turn=-50.0, cut: float | None = None, tilt=9.0, size=1200):
    """Draw every line of the print as a round bead, seen from `turn` degrees round and `tilt` up. `cut` takes away
    everything more than that many mm in front of the part's middle; the cut is seen 25 degrees from the side."""
    import numpy as np
    stack = list(layers(text))
    loose, shut_in, lo = mid_air(stack)
    rows = [(c, z, h, x0, y0, x1, y1, i) for i, (z, h, segs) in enumerate(stack) for c, x0, y0, x1, y1 in segs if c in PART or c in (6, 7)]
    if not rows:
        raise SystemExit("nothing to draw")
    cat, z, h, x0, y0, x1, y1, layer = np.array(rows, dtype=float).T
    a, e = math.radians(turn), math.radians(tilt)
    right = np.array([-math.sin(a), math.cos(a), 0])
    away = -np.array([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)])
    up = np.cross(right, away)
    is_part = np.isin(cat, list(PART))
    centre = [np.r_[p[is_part], q[is_part]] for p, q in ((x0, x1), (y0, y1))]
    front = np.array([math.cos(a - math.radians(25)), math.sin(a - math.radians(25))])          # which way the cut faces
    face_at = front @ [(c.max() + c.min()) / 2 for c in centre] + (cut or 0)

    corners = np.concatenate([np.c_[x, y, zz] for x, y in ((x0, y0), (x1, y1)) for zz in (z, z - h)])
    u, v = corners @ right, corners @ up
    W = 2 * size                                                      # drawn double, then averaged down
    mm = np.ptp(u) / (W * 0.92)                                       # mm per pixel
    H = 2 * int(np.ptp(v) / mm / 2 + W * 0.04)
    mid = (u.max() + u.min()) / 2, (v.max() + v.min()) / 2
    ln = np.hypot(x1 - x0, y1 - y0)
    n = np.maximum(1, ln / mm / 0.9).astype(int) + 1                  # points along each line
    dx, dy = (x1 - x0) / np.maximum(ln, 1e-9), (y1 - y0) / np.maximum(ln, 1e-9)
    side = np.c_[-dy, dx, np.zeros(len(dx))]                          # across each line
    HALF, ROUND = 0.225, 24 if mm < 0.06 else 16                      # half a line's width in mm; steps round a bead
    empty = np.iinfo(np.int64).max
    near = np.full(W * H, empty)                                      # per pixel: depth, then line, marked, step round the bead

    def normal(step, line):
        t = 2 * np.pi * np.asarray(step) / ROUND
        m = side[line] * (np.cos(t) / HALF)[..., None] + np.array([0, 0, 1]) * (np.sin(t) / 0.1)[..., None]
        return m / np.linalg.norm(m, axis=-1, keepdims=True)
    facing_us = [normal(np.full(len(side), step), np.arange(len(side))) @ away < 0.05 for step in range(ROUND)]

    def draw(lines):
        of = np.repeat(lines, n[lines])
        k = (np.arange(len(of)) - np.repeat(np.cumsum(n[lines]) - n[lines], n[lines])) / np.maximum(n[of] - 1, 1)
        at = np.c_[x0[of] + (x1 - x0)[of] * k, y0[of] + (y1 - y0)[of] * k, (z - h / 2)[of]]
        cells = at[:, :2].astype(int) - lo
        where = layer[of].astype(int), cells[:, 0], cells[:, 1]
        marked = np.where(cat[of] < 6, loose[where], shut_in[where]).astype(np.int64) << 5

        def put(which, p, step):
            px = ((p @ right - mid[0]) / mm + W / 2).astype(int)
            py = (H / 2 - (p @ up - mid[1]) / mm).astype(int)
            depth = ((p @ away + 1000) * 2000).astype(np.int64)
            np.minimum.at(near, py * W + px, depth << 34 | of[which] << 6 | marked[which] | step)
        for step in range(ROUND):
            t = 2 * math.pi * step / ROUND
            i = np.flatnonzero(facing_us[step][of])
            p = at[i] + side[of[i]] * (math.cos(t) * HALF)
            p[:, 2] += math.sin(t) * h[of[i]] / 2
            if cut is not None:
                shown = p[:, :2] @ front < face_at
                i, p = i[shown], p[shown]
            put(i, p, step)
        if cut is not None:                                           # close the ends of the lines that were cut
            close = np.flatnonzero(np.abs(at[:, :2] @ front - face_at) < HALF + 2 * mm)
            for off in np.arange(-HALF, HALF, mm * 0.8):
                p = at[close] + side[of[close]] * off
                on = np.abs(p[:, :2] @ front - face_at) < mm
                i, p = close[on], p[on]
                tall = h[of[i]] / 2 * math.sqrt(1 - (off / HALF) ** 2)
                for w in np.linspace(-1, 1, 9):
                    put(i, p + np.c_[np.zeros((len(i), 2)), tall * w], ROUND)
    lines = np.arange(len(n))
    if cut is not None:                                               # lines that were cut away
        lines = lines[np.minimum(np.c_[x0, y0] @ front, np.c_[x1, y1] @ front) < face_at + 1]
    for some in np.split(lines, np.unique(np.searchsorted(np.cumsum(n[lines]), np.arange(2e6, n[lines].sum(), 2e6)))):
        draw(some)                                                    # a few million points at a time, to spare the memory

    seen = near != empty
    code = np.where(seen, near & ((1 << 34) - 1), 0)
    step, line = code & 31, code >> 6
    facing = normal(step, line)
    facing[step == ROUND] = [*front, 0]
    depth = np.where(seen, (near >> 34) / 2000, np.nan).reshape(H, W)
    depth = np.where(np.isnan(depth), np.nanmax(depth) + 3, depth)

    def blur(m, r):
        for ax in (0, 1):
            m = np.pad(m, [(r + 1, r) if i == ax else (0, 0) for i in (0, 1)], mode="edge").cumsum(ax)
            m = (np.take(m, range(2 * r + 1, m.shape[ax]), ax) - np.take(m, range(m.shape[ax] - 2 * r - 1), ax)) / (2 * r + 1)
        return m
    down, across = np.gradient(blur(blur(depth, max(2, int(0.5 / mm))), max(2, int(0.5 / mm))), mm)
    shape = np.dstack([across, -down, np.ones_like(down)])            # the broad shape, without the lines
    shape /= np.linalg.norm(shape, axis=2, keepdims=True)
    bead = np.c_[facing @ right, facing @ up, -(facing @ away)].reshape(H, W, 3)
    light = np.array([-0.45, 0.65, 0.62]) / np.linalg.norm([-0.45, 0.65, 0.62])       # from the upper left, behind the camera
    shut = np.zeros((H, W))                                           # how much stands close in front: corners get darker
    for mm_away in (0.6, 1.6, 4):
        for b in range(8):
            shift = [int(mm_away / mm * f(b * math.pi / 4)) for f in (math.sin, math.cos)]
            diff = depth - np.roll(depth, shift, (0, 1))
            shut += np.clip(diff / mm_away, 0, 1) * (diff < mm_away * 4)
    bright = (0.32 + 0.45 * np.clip(shape @ light, 0, 1) + 0.4 * np.clip(bead @ light, 0, 1)) * (1 - shut / 32)
    shine = 28 * np.clip(bead @ np.array([-0.24, 0.35, 0.9]), 0, 1) ** 30
    colour = np.where((cat == 2) & (cut is not None), 1, np.where(cat >= 6, 2, 0)).astype(int)[line]      # uncut, infill only shows as specks
    colour[(code >> 5) & 1 == 1] += 3
    rgb = np.array([(238, 226, 205), (240, 150, 50), (95, 150, 190), (255, 60, 165), (255, 60, 165), (250, 205, 40)], float)[colour].reshape(H, W, 3)
    rgb = np.where(seen.reshape(H, W, 1), rgb * bright[..., None] + shine[..., None], np.array(COLOR[0], float))
    rgb = np.clip(rgb, 0, 255).reshape(H // 2, 2, W // 2, 2, 3).mean((1, 3)).astype(np.uint8)
    png(dest, [r.tobytes() for r in rgb], W // 2)


def render(path: Path, grid: dict, x0: int, x1: int, y0: int, y1: int, flip=True, scale=1):
    """grid: {(col,row): cat}. Rows go up when flip (image y grows downward)."""
    w = (x1 - x0 + 1) * scale
    rows = []
    rng = range(y1, y0 - 1, -1) if flip else range(y0, y1 + 1)
    for r in rng:
        row = bytearray()
        for c in range(x0, x1 + 1):
            row += bytes(COLOR[grid.get((c, r), 0)]) * scale
        rows += [bytes(row)] * scale
    png(path, rows, w)


REPORT_KEYS = ("floating", "air_skin", "support_on_part", "thin_gap", "on_support", "steep_overhang", "bridge_open")
WARM = 8   # layers re-scanned before each chunk so its checks see the layers below (they look back <= 4)


def _scan(job):
    """Scan one run of layers. job = (gcode text, number of its first counted layer, warm-up layers at
    its start, extra layers). Warm-up layers only rebuild the look-back history; they belong to the
    previous chunk. Runs in a worker process when the print is big enough to split."""
    text, li0, warm, extra_layers = job
    side_xz: dict = {}
    side_yz: dict = {}
    footprint: set = set()
    issue_px: dict = {}
    prev_cells: dict = {}
    prev_part05: set = set()
    prev_sup05: set = set()
    sup_hist: list = []
    part_hist: list = []
    keep_layers: dict = {}
    first = None
    first_part = None
    brim = False
    report = {k: [] for k in REPORT_KEYS}
    worst_span = (0.0, 0.0)   # longest stretch of bridge line with nothing under it (mm, z)
    bridge_lens: list = []
    support_mm = part_mm = 0.0
    support_cells = [0, 0]    # all, and those shut in by the part
    bounds = [1e9, -1e9, 1e9, -1e9]
    zs: list = []
    layer_px: dict = {}

    for i, (z, h, segs) in enumerate(layers(text)):
        li, rec = li0 + i - warm, i >= warm
        zrow = int(round(z / PX))
        cells: dict = {}       # 1 mm cells -> part category
        sup: set = set()       # 1 mm cells with support
        part05: set = set()    # 0.5 mm cells with part
        sup05: set = set()     # 0.5 mm cells with support
        img: dict = {}
        for s in segs:
            cat = s[0]
            if rec:
                ln = math.hypot(s[3] - s[1], s[4] - s[2])
                if cat in (6, 7):
                    support_mm += ln
                elif cat in PART:
                    part_mm += ln
                if cat == 4:
                    bridge_lens.append((ln, z))
                bounds[0] = min(bounds[0], s[1], s[3])
                bounds[1] = max(bounds[1], s[1], s[3])
                bounds[2] = min(bounds[2], s[2], s[4])
                bounds[3] = max(bounds[3], s[2], s[4])
            for px, py in points(s):
                c = (int(px // CELL), int(py // CELL))
                k = (int(px / PX), int(py / PX))
                if cat in (6, 7):
                    sup.add(c)
                    sup05.add(k)
                elif cat in PART:
                    part05.add(k)
                    if PRIORITY[cat] > PRIORITY[cells.get(c, 0)]:
                        cells[c] = cat
                if PRIORITY[cat] > PRIORITY[img.get(k, 0)]:
                    img[k] = cat
        # checks against what is below
        flags = {k: 0 for k in REPORT_KEYS}
        flagged: dict = {}  # 0.5 mm image cells -> flag colour
        if li > 1 and rec:
            # support tops sit a Z gap (1-2 layers) under the part, so look back 3 layers for support
            recent_sup = set().union(*sup_hist)
            for c, cat in cells.items():
                if cat == 2:
                    continue
                near = [(c[0] + dx, c[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
                if any(n in prev_cells for n in near):
                    continue
                if any(n in recent_sup for n in near):
                    flags["on_support"] += 1  # part surface resting on support: scarred, needs removal
                    continue
                if cat == 4:
                    continue  # bridges are meant to span air

                flags["air_skin" if cat == 3 else "floating"] += 1
                for dx in (0, 1):
                    for dy in (0, 1):
                        flagged[(c[0] * 2 + dx, c[1] * 2 + dy)] = FLOAT
            # walls shifted more than ~0.5 mm past the layer below (steeper than ~70 deg at 0.2 mm layers)
            floating05 = set(flagged)
            for k in part05:
                c = (k[0] // 2, k[1] // 2)
                if cells.get(c) not in (1, 5) or k in floating05:
                    continue
                if any(c in ph for ph in part_hist):
                    continue  # part a few layers down: a clearance gap (thin_gap), not an overhang
                if any((k[0] + dx, k[1] + dy) in prev_part05 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    continue
                if any((c[0] + dx, c[1] + dy) in recent_sup for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    continue
                flags["steep_overhang"] += PX * PX
                flagged.setdefault(k, 5)
            # bridge lines: how far each runs with nothing under it, and whether both ends land on something
            def held(px, py):
                k = (int(px / PX), int(py / PX))
                if any((k[0] + dx, k[1] + dy) in prev_part05 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    return True
                c = (int(px // CELL), int(py // CELL))
                return any((c[0] + dx, c[1] + dy) in recent_sup for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            for s_ in segs:
                if s_[0] != 4:
                    continue
                pts = [held(px, py) for px, py in points(s_)]
                step = math.hypot(s_[3] - s_[1], s_[4] - s_[2]) / max(len(pts) - 1, 1)
                run, start_open = 0, True
                for j, ok in enumerate(pts + [True]):
                    if not ok:
                        run += 1
                        continue
                    if run:
                        ln = run * step
                        if ln > worst_span[0]:
                            worst_span = (ln, z)
                        if (start_open or j == len(pts)) and ln >= 2:
                            flags["bridge_open"] += ln * 0.45   # line length x line width ~ mm2
                    run, start_open = 0, False
            # support that starts on top of the part (not on the bed, not on support below)
            for k in sup05:
                if k in prev_part05 and k not in part05 and not any(
                        (k[0] + dx, k[1] + dy) in prev_sup05 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    flags["support_on_part"] += 1
                    flagged[k] = ON_PART
            # part starting 1-2 layers above part with air between: print-in-place clearance
            if part_hist:
                for c, cat in cells.items():
                    if cat == 2 or c in sup or any(c in s for s in sup_hist):
                        continue
                    if not any(ph.get(c) in (1, 3) for ph in part_hist):
                        continue  # only a solid surface (wall/skin) a few layers down counts
                    if any((c[0] + dx, c[1] + dy) in prev_cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                        continue
                    flags["thin_gap"] += 1
        flags["support_on_part"] = flags["support_on_part"] * PX * PX / (CELL * CELL)  # to mm2 like the others
        if rec:
            zs.append(z)
            for k, n in flags.items():
                if n >= 3:  # ignore specks under 3 mm2
                    report[k].append((li, round(z, 2), round(n)))
            for k, v in flagged.items():
                if PRIORITY[v] > PRIORITY[issue_px.get(k, 0)]:
                    issue_px[k] = v
                img[k] = v
        # Support can use its own layer heights (interleaved Z), so "below" means the last
        # layer that had part / support, not simply the previous layer.
        if sup:
            sup_hist = (sup_hist + [sup])[-3:]
            prev_sup05 = sup05
        if part05:
            prev_part05 = part05
        if rec:
            if sup and li % 5 == 0:
                outline = set(cells or prev_cells)                    # support can have layers of its own in between
                own = sup - outline
                support_cells[0] += len(own)
                support_cells[1] += len(own - open_air(outline, [*outline, *sup]))
            if li == 1:
                first = dict(img)
                brim = any(v == 8 for v in img.values())
            if cells and first_part is None:
                first_part = (round(z, 2), len(cells))
            for (cx, cy), cat in img.items():
                footprint.add((cx, cy))
                for grid, col in ((side_xz, cx), (side_yz, cy)):
                    key = (col, zrow)
                    if PRIORITY[cat] > PRIORITY[grid.get(key, 0)]:
                        grid[key] = cat
            if (flags["floating"] + flags["air_skin"] + flags["support_on_part"] + flags["bridge_open"] >= 3
                    or flags["steep_overhang"] >= 10 or li in extra_layers):
                keep_layers[li] = (z, img, {k: 99 for k in layer_px})
        layer_px = img
        if cells:
            part_hist = (part_hist + [prev_cells])[-4:]  # part layers before the last: gaps up to ~0.8 mm
            prev_cells = cells
    return {"side_xz": side_xz, "side_yz": side_yz, "footprint": footprint, "issue_px": issue_px,
            "keep_layers": keep_layers, "first": first, "first_part": first_part, "brim": brim,
            "report": report, "worst_span": worst_span, "bridge_lens": bridge_lens,
            "support_mm": support_mm, "part_mm": part_mm, "support_cells": support_cells, "bounds": bounds, "zs": zs}


def _chunks(text: str, n: int):
    """Split G-code into about n runs of whole layers, each starting WARM layers early (see _scan)."""
    starts = [m.start() for m in re.finditer(r"^;LAYER_CHANGE", text, re.M)]
    if n <= 1 or len(text) < 8_000_000 or len(starts) < n * 20:   # small files: worker start-up costs more
        return [(text, 1, 0)]
    per = -(-len(starts) // n)
    jobs = []
    for a in range(0, len(starts), per):
        b = a + per
        w = min(WARM, a)
        lo = 0 if a == 0 else starts[a - w]
        hi = starts[b] if b < len(starts) else len(text)
        jobs.append((text[lo:hi], a + 1, w))
    return jobs


def _merge(parts: list) -> dict:
    m = parts[0]
    for p in parts[1:]:
        for g in ("side_xz", "side_yz", "issue_px"):
            for k, v in p[g].items():
                if PRIORITY[v] > PRIORITY[m[g].get(k, 0)]:
                    m[g][k] = v
        m["footprint"] |= p["footprint"]
        m["keep_layers"].update(p["keep_layers"])
        if m["first_part"] is None:
            m["first_part"] = p["first_part"]
        for k in REPORT_KEYS:
            m["report"][k] += p["report"][k]
        if p["worst_span"][0] > m["worst_span"][0]:
            m["worst_span"] = p["worst_span"]
        m["bridge_lens"] += p["bridge_lens"]
        m["support_mm"] += p["support_mm"]
        m["support_cells"] = [a + b for a, b in zip(m["support_cells"], p["support_cells"])]
        m["part_mm"] += p["part_mm"]
        b, q = m["bounds"], p["bounds"]
        m["bounds"] = [min(b[0], q[0]), max(b[1], q[1]), min(b[2], q[2]), max(b[3], q[3])]
        m["zs"] += p["zs"]
    return m


def review(path: Path, out: Path | None = None, extra_layers=()):
    text = read_gcode(path)
    cfg = gcode_config(text)
    info = gcode_info(path)
    out = out or path.parent / "review"
    out.mkdir(parents=True, exist_ok=True)

    # Big prints are scanned in parallel chunks of layers, one per CPU thread.
    jobs = [(t, li0, w, set(extra_layers)) for t, li0, w in _chunks(text, os.cpu_count() or 1)]
    if len(jobs) == 1:
        parts = [_scan(jobs[0])]
    else:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor() as ex:
            parts = list(ex.map(_scan, jobs))
    r = _merge(parts)
    side_xz, side_yz, footprint, issue_px = r["side_xz"], r["side_yz"], r["footprint"], r["issue_px"]
    keep_layers, first, first_part, brim, report = (r["keep_layers"], r["first"], r["first_part"],
                                                    r["brim"], r["report"])
    worst_span, bridge_lens, support_mm, part_mm = r["worst_span"], r["bridge_lens"], r["support_mm"], r["part_mm"]
    xs_min, xs_max, ys_min, ys_max = r["bounds"]
    zs = r["zs"]
    if not zs:
        raise SystemExit("no layers found")
    # images
    bx0, bx1 = int(xs_min / PX) - 10, int(xs_max / PX) + 10
    by0, by1 = int(ys_min / PX) - 10, int(ys_max / PX) + 10
    zmax = int(round(max(zs) / PX)) + 4
    span = max(bx1 - bx0, by1 - by0, zmax)
    scale = max(1, min(8, 800 // max(span, 1)))
    render(out / "side_xz.png", side_xz, bx0, bx1, 0, zmax, scale=scale)
    render(out / "side_yz.png", side_yz, by0, by1, 0, zmax, scale=scale)
    render(out / "layer_001.png", first, bx0, bx1, by0, by1, scale=scale)
    fp = {k: 99 for k in footprint}
    fp.update(issue_px)
    render(out / "issues.png", fp, bx0, bx1, by0, by1, scale=scale)
    # most-flagged layers, plus requested ones
    worst = sorted((sum(n for k in ("floating", "air_skin", "support_on_part", "bridge_open", "steep_overhang")
                        for (l, _, n) in report[k] if l == li), li) for li in keep_layers)
    picks = sorted({li for _, li in worst[-4:]} | set(extra_layers) & set(keep_layers))
    images = ["side_xz.png", "side_yz.png", "layer_001.png", "issues.png"]
    for li in picks:
        z, img, under = keep_layers[li]
        under.update(img)
        name = f"layer_{li:03d}.png"
        render(out / name, under, bx0, bx1, by0, by1, scale=scale)
        images.append(name)

    def summarize(rows):
        if not rows:
            return None
        return {"mm2": sum(n for *_, n in rows) * CELL * CELL, "layers": len(rows),
                "z_from": rows[0][1], "z_to": rows[-1][1],
                "worst": sorted(rows, key=lambda r: -r[2])[:3]}

    bridge_lens.sort(reverse=True)
    height = max(zs)
    area = first_part[1] * CELL * CELL if first_part else 0
    res = {
        "file": str(path), "out": str(out), "images": images,
        "slice": {k: info.get(k) for k in ("time", "filament_g", "layers", "max_z", "filament_type",
                                          "layer_height", "wall_loops", "sparse_infill_density")},
        "support": {"enabled": cfg.get("enable_support"), "type": cfg.get("support_type"),
                    "build_plate_only": cfg.get("support_on_build_plate_only"),
                    "threshold_deg": cfg.get("support_threshold_angle"),
                    "top_z_mm": cfg.get("support_top_z_distance"),
                    "interface_top_layers": cfg.get("support_interface_top_layers"),
                    "share_of_path_pct": round(100 * support_mm / max(support_mm + part_mm, 1), 1),
                    "shut_in_pct": round(100 * r["support_cells"][1] / max(r["support_cells"][0], 1))},
        "first_layer": {"part_starts_z": first_part and first_part[0], "contact_mm2": round(area),
                        "height_mm": round(height, 1),
                        "height_per_sqrt_area": round(height / math.sqrt(max(area, 1)), 2),
                        "brim": brim, "bed_temp": cfg.get("textured_plate_temp_initial_layer")
                        or cfg.get("bed_temperature_initial_layer")},
        "bounds_ok": xs_min >= 0 and ys_min >= 0 and xs_max <= BED[0] and ys_max <= BED[1],
        "floating": summarize(report["floating"]),
        "air_skin": summarize(report["air_skin"]),
        "support_on_part": summarize(report["support_on_part"]),
        "thin_gap": summarize(report["thin_gap"]),
        "on_support": summarize(report["on_support"]),
        "steep_overhang": summarize(report["steep_overhang"]),
        "bridges": {"longest_unsupported_span_mm": round(worst_span[0], 1), "at_z": worst_span[1],
                    "open_ended": summarize(report["bridge_open"]),
                    "longest_lines_mm": [(round(l, 1), z) for l, z in bridge_lens[:3]]},
        "material": {"type": cfg.get("filament_type"), "nozzle": cfg.get("nozzle_temperature"),
                     "fan_min": cfg.get("fan_min_speed"), "fan_max": cfg.get("fan_max_speed"),
                     "overhang_fan": cfg.get("overhang_fan_speed")},
    }
    return res


def main(argv=None):
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--out")
    ap.add_argument("--layers", default="", help="extra layer numbers to render, e.g. 10,52")
    ap.add_argument("--view", action="store_true", help="also draw the print in 3D (view.png)")
    ap.add_argument("--turn", type=float, default=-50, metavar="DEG", help="where --view looks from: -90 = front, 0 = right, 90 = back")
    ap.add_argument("--cut", type=float, metavar="MM", help="cut the view open this far in front of the middle (0 = through it)")
    a = ap.parse_args(argv)
    extra = {int(x) for x in a.layers.split(",") if x.strip()}
    res = review(Path(a.file), Path(a.out) if a.out else None, extra)
    if a.view or a.cut is not None:
        view(read_gcode(Path(a.file)), Path(res["out"], "view.png"), a.turn, a.cut)
        res["images"].append("view.png")
    Path(res["out"], "report.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
