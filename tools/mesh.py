"""Look at a model before slicing: renders, overhang/support estimates, orientation ranking.

Usage:
  python mesh.py info FILE                 size, facets, manifold (slicer CLI), current-orientation stats
  python mesh.py render FILE [--up X,Y,Z]  4 shaded views in one PNG, overhangs coloured
  python mesh.py orient FILE [--top 3]     rank orientations by estimated support; renders the best
  python mesh.py rotate FILE --up X,Y,Z OUT.stl   write the model in that orientation, ready to slice
Common options: --threshold DEG (default 45; overhang = surface flatter than this from horizontal),
                --out DIR (default: <file folder>/mesh/),
                --scale F (uniform scale, e.g. 1.475; with rotate it writes a resized STL to slice)

FILE is an STL or a 3MF (plain, or an ElegooSlicer/Orca/Bambu project: modifiers skipped;
--item N picks one build item). Slicing a Bambu/MakerWorld 3MF still needs bambu3mf.py.
--up is the model direction that ends up pointing up (+Z), the same convention as the slicer's
auto-orient log. "0,0,1" keeps the file's orientation.

render.png layout (2x2): front-left from above | back-right from above
                         low side view         | from below (undersides)
Colours: blue-grey surface, RED = overhang that needs support at --threshold,
ORANGE = within 10 deg of the threshold (prints, may droop), GREEN = on the bed.

Support estimate: each overhang point drops a column to the first upward surface below it
(the model) or to the bed. volume_cm3 ~ normal-support volume (tree support uses less);
on_model_mm2 = area where support would stand on the part (scars it; impossible with
'build plate only', which leaves those overhangs unsupported instead). Gaps under 1 mm over the
part are reported as clearance_gap_mm2 (print-in-place clearance: support must stay out).
Ranking (a starting point, not a verdict): fits bed, then least support, support on the part
weighted extra, tall-on-small-footprint penalised. Strength direction, surface finish and
print-in-place design intent are judgement calls the numbers don't see.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config  # noqa: E402
from review import png  # noqa: E402

BED = config.bed()          # x, y, z in mm
SLICER = config.slicer()["exe"]
ON_BED = 0.15   # mm: faces this close to the bed rest on it


# ---------- loading / writing ----------

def load(path: Path, item: int | None = None) -> list[tuple]:
    """Triangles as 9-float tuples."""
    if path.suffix.lower() == ".3mf":
        return load_3mf(path, item)
    d = path.read_bytes()
    if len(d) >= 84 and len(d) == 84 + 50 * struct.unpack("<I", d[80:84])[0]:
        return [t[3:12] for t in struct.iter_unpack("<12f2x", d[84:])]
    v = [tuple(map(float, m)) for m in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", d)]
    return [v[i] + v[i + 1] + v[i + 2] for i in range(0, len(v) - 2, 3)]


def load_3mf(path: Path, item: int | None = None) -> list[tuple]:
    """Plain 3MFs and slicer projects (ElegooSlicer/Orca/Bambu). Modifier parts are skipped.
    Projects can hold several build items (plates); pass item (1-based) to take one."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    modifiers = set()
    if "Metadata/model_settings.config" in names:
        ms = z.read("Metadata/model_settings.config").decode("utf-8", "replace")
        modifiers = set(re.findall(r'<part id="(\d+)" subtype="(?!normal_part)', ms))
    files = {"/" + n: z.read(n).decode("utf-8", "replace") for n in names if n.endswith(".model")}
    objs = {}
    for fname, t in files.items():
        for oid, body in re.findall(r'<object id="(\d+)"[^>]*>(.*?)</object>', t, re.S):
            objs[(fname, oid)] = body

    def mat(s):
        a = list(map(float, s.split())) if s else [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
        return [a[0:3], a[3:6], a[6:9], a[9:12]]

    def mul(a, b):
        r = [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        return r + [[sum(a[3][k] * b[k][j] for k in range(3)) + b[3][j] for j in range(3)]]

    def tris_of(fname, oid, M):
        body = objs[(fname, oid)]
        out = []
        if "<mesh" in body:
            v = [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
            v = [tuple(sum(p[k] * M[k][j] for k in range(3)) + M[3][j] for j in range(3)) for p in v]
            for a, b, c in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body):
                out.append(v[int(a)] + v[int(b)] + v[int(c)])
        for m in re.finditer(r'<component([^>]*)/>', body):
            attrs = dict(re.findall(r'([\w:]+)="([^"]*)"', m.group(1)))
            if attrs.get("p:path") and attrs["objectid"] in modifiers:
                continue
            out += tris_of(attrs.get("p:path", fname), attrs["objectid"], mul(mat(attrs.get("transform")), M))
        return out

    root = "/3D/3dmodel.model"
    items = [dict(re.findall(r'([\w:]+)="([^"]*)"', m.group(1)))
             for m in re.finditer(r'<item([^>]*)/>', files[root])]
    if item is not None:
        items = [items[item - 1]]
    elif len(items) > 1:
        print(f"note: {len(items)} build items combined; use --item N for one", file=sys.stderr)
    tris = []
    for attrs in items:
        tris += tris_of(root, attrs["objectid"], mat(attrs.get("transform")))
    return tris


def write_stl(tris, dest: Path):
    with open(dest, "wb") as fh:
        fh.write(b"mesh.py binary".ljust(80, b" ") + struct.pack("<I", len(tris)))
        for t in tris:
            fh.write(struct.pack("<12f2x", 0, 0, 0, *t))


# ---------- geometry ----------

def rotation_to_up(u):
    """3x3 matrix taking unit vector u to +Z."""
    ux, uy, uz = u
    n = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / n, uy / n, uz / n
    if uz > 0.999999:
        return [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    if uz < -0.999999:
        return [[1, 0, 0], [0, -1, 0], [0, 0, -1]]
    ax, ay = uy, -ux                      # axis = u x Z (z component 0)
    s = math.hypot(ax, ay)
    ax, ay = ax / s, ay / s
    c = uz
    sn = s                                # sin(angle) = |u x Z|
    C = 1 - c
    return [[c + ax * ax * C, ax * ay * C, ay * sn],
            [ay * ax * C, c + ay * ay * C, -ax * sn],
            [-ay * sn, ax * sn, c]]


def transform(tris, up):
    """Rotate so `up` points up, centre in XY on the bed, sit on z=0."""
    R = rotation_to_up(up)
    r0, r1, r2 = R
    out = []
    for t in tris:
        q = []
        for i in (0, 3, 6):
            x, y, z = t[i], t[i + 1], t[i + 2]
            q += (r0[0] * x + r0[1] * y + r0[2] * z, r1[0] * x + r1[1] * y + r1[2] * z,
                  r2[0] * x + r2[1] * y + r2[2] * z)
        out.append(q)
    lo = [min(min(t[i], t[i + 3], t[i + 6]) for t in out) for i in range(3)]
    hi = [max(max(t[i], t[i + 3], t[i + 6]) for t in out) for i in range(3)]
    sh = (BED[0] / 2 - (lo[0] + hi[0]) / 2, BED[1] / 2 - (lo[1] + hi[1]) / 2, -lo[2])
    return [tuple(t[i] + sh[i % 3] for i in range(9)) for t in out]


def normal_area(t):
    ax, ay, az = t[3] - t[0], t[4] - t[1], t[5] - t[2]
    bx, by, bz = t[6] - t[0], t[7] - t[1], t[8] - t[2]
    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    a2 = math.sqrt(nx * nx + ny * ny + nz * nz)
    if a2 == 0:
        return (0.0, 0.0, 0.0), 0.0
    return (nx / a2, ny / a2, nz / a2), a2 / 2


def samples(t, cell):
    """(cell, z) points covering a triangle's XY projection at cell resolution."""
    xs, ys = (t[0], t[3], t[6]), (t[1], t[4], t[7])
    c0, c1 = int(min(xs) // cell), int(max(xs) // cell)
    r0, r1 = int(min(ys) // cell), int(max(ys) // cell)
    if c0 == c1 and r0 == r1:
        return [((c0, r0), (t[2] + t[5] + t[8]) / 3)]
    x0, y0, x1, y1, x2, y2 = t[0], t[1], t[3], t[4], t[6], t[7]
    det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(det) < 1e-12:
        return [((int((x0 + x1 + x2) / 3 // cell), int((y0 + y1 + y2) / 3 // cell)), (t[2] + t[5] + t[8]) / 3)]
    out = []
    for c in range(c0, c1 + 1):
        px = (c + 0.5) * cell
        for r in range(r0, r1 + 1):
            py = (r + 0.5) * cell
            a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / det
            b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / det
            g = 1 - a - b
            if a >= -0.01 and b >= -0.01 and g >= -0.01:
                out.append(((c, r), a * t[2] + b * t[5] + g * t[8]))
    if not out:  # sliver thinner than a cell
        out.append(((int((x0 + x1 + x2) / 3 // cell), int((y0 + y1 + y2) / 3 // cell)), (t[2] + t[5] + t[8]) / 3))
    return out


def analyze(tris, threshold=45.0):
    """Stats for tris already placed (z=0 is the bed)."""
    cos_t = math.cos(math.radians(threshold))
    cos_near = math.cos(math.radians(threshold + 10))
    lo = [min(min(t[i], t[i + 3], t[i + 6]) for t in tris) for i in range(3)]
    hi = [max(max(t[i], t[i + 3], t[i + 6]) for t in tris) for i in range(3)]
    span = max(hi[0] - lo[0], hi[1] - lo[1])
    cell = 1.0 if span <= 200 else 2.0
    contact = overhang = flat = near = 0.0
    up: dict = {}
    over: dict = {}
    for t in tris:
        (nx, ny, nz), a = normal_area(t)
        if a == 0:
            continue
        zmax = max(t[2], t[5], t[8])
        if nz < -0.985 and zmax < ON_BED:
            contact += a
            continue
        if nz > 0.1:
            for c, z in samples(t, cell):
                up.setdefault(c, []).append(z)
        elif nz < 0 and min(t[2], t[5], t[8]) > ON_BED / 2:
            if -nz > cos_t:
                overhang += a * -nz
                if -nz > 0.966:
                    flat += a * -nz
                for c, z in samples(t, cell):
                    over.setdefault(c, []).append(z)
            elif -nz > cos_near:
                near += a * -nz
    vol = on_bed = on_model = clearance = 0.0
    tallest = 0.0
    for c, zs in over.items():
        zs.sort()
        ups = sorted(up.get(c, []))
        last = -1.0
        for z in zs:
            if z - last < 1.0:      # same surface sampled twice
                continue
            last = z
            below = max((u for u in ups if u < z - 0.3), default=None)
            h = z - (below if below is not None else 0.0)
            if below is not None and below >= ON_BED and h < 1.0:
                clearance += cell * cell   # sub-mm gap over the part: print-in-place clearance, not support
                continue
            vol += h * cell * cell
            tallest = max(tallest, h)
            if below is None or below < ON_BED:
                on_bed += cell * cell
            else:
                on_model += cell * cell
    height = hi[2] - lo[2]
    return {
        "size_mm": [round(hi[i] - lo[i], 1) for i in range(3)],
        "fits_bed": all(hi[i] - lo[i] <= BED[i] for i in range(3)),
        "bed_contact_mm2": round(contact),
        "height_per_sqrt_contact": round(height / math.sqrt(max(contact, 1)), 2),
        "overhang_mm2": round(overhang), "flat_underside_mm2": round(flat),
        "near_threshold_mm2": round(near),
        "support": {"volume_cm3": round(vol / 1000, 1), "from_bed_mm2": round(on_bed),
                    "on_model_mm2": round(on_model), "tallest_mm": round(tallest, 1)},
        "clearance_gap_mm2": round(clearance),
    }


# ---------- rendering ----------

VIEWS = [(-1, -1, 0.9), (1, 1, 0.9), (-0.25, -1, 0.12), (0.3, -0.4, -1)]  # camera directions
SIZE = 420


def basis(d):
    dx, dy, dz = d
    n = math.sqrt(dx * dx + dy * dy + dz * dz)
    f = (-dx / n, -dy / n, -dz / n)                     # view direction (camera -> model)
    upw = (0, 0, 1) if abs(f[2]) < 0.95 else (0, 1, 0)
    r = (f[1] * upw[2] - f[2] * upw[1], f[2] * upw[0] - f[0] * upw[2], f[0] * upw[1] - f[1] * upw[0])
    rn = math.sqrt(sum(c * c for c in r))
    r = tuple(c / rn for c in r)
    u = (r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    return r, u, f


def render(tris, dest: Path, threshold=45.0):
    cos_t = math.cos(math.radians(threshold))
    cos_near = math.cos(math.radians(threshold + 10))
    info = []
    for t in tris:
        (nx, ny, nz), a = normal_area(t)
        if a == 0:
            continue
        if nz < -0.985 and max(t[2], t[5], t[8]) < ON_BED:
            col = (70, 170, 90)
        elif nz < 0 and min(t[2], t[5], t[8]) > ON_BED / 2 and -nz > cos_t:
            col = (225, 50, 50)
        elif nz < 0 and min(t[2], t[5], t[8]) > ON_BED / 2 and -nz > cos_near:
            col = (240, 150, 40)
        else:
            col = (165, 180, 200)
        info.append((t, (nx, ny, nz), col))
    W = SIZE
    canvas = [bytearray(b"\x1c\x1c\x20" * (2 * W)) for _ in range(2 * W)]
    xs_ = [t[i] for t, _, _ in info for i in (0, 3, 6)]
    ys_ = [t[i] for t, _, _ in info for i in (1, 4, 7)]
    views = list(VIEWS)
    if max(ys_) - min(ys_) > max(xs_) - min(xs_):   # long along Y: look at the low view from the side
        views[2] = (-1, -0.25, 0.12)
    for vi, d in enumerate(views):
        r, u, f = basis(d)
        light = (-(f[0] - 0.3 * u[0]), -(f[1] - 0.3 * u[1]), -(f[2] - 0.3 * u[2]))
        ln = math.sqrt(sum(c * c for c in light))
        light = tuple(c / ln for c in light)
        proj = []
        for t, n, col in info:
            if n[0] * f[0] + n[1] * f[1] + n[2] * f[2] > 0.02:
                continue  # back face
            pts = [(t[i] * r[0] + t[i + 1] * r[1] + t[i + 2] * r[2],
                    t[i] * u[0] + t[i + 1] * u[1] + t[i + 2] * u[2],
                    t[i] * f[0] + t[i + 1] * f[1] + t[i + 2] * f[2]) for i in (0, 3, 6)]
            shade = 0.35 + 0.65 * max(0.0, n[0] * light[0] + n[1] * light[1] + n[2] * light[2])
            proj.append((pts, tuple(int(c * shade) for c in col)))
        if not proj:
            continue
        xs = [p[0] for pts, _ in proj for p in pts]
        ys = [p[1] for pts, _ in proj for p in pts]
        sc = (W - 20) / max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
        ox = (W - (max(xs) - min(xs)) * sc) / 2 - min(xs) * sc
        oy = (W - (max(ys) - min(ys)) * sc) / 2 + max(ys) * sc
        zb = [1e18] * (W * W)
        img = bytearray(b"\x1c\x1c\x20" * (W * W))
        for pts, col in proj:
            P = [(p[0] * sc + ox, oy - p[1] * sc, p[2]) for p in pts]
            minx, maxx = max(0, int(min(p[0] for p in P))), min(W - 1, int(max(p[0] for p in P)) + 1)
            miny, maxy = max(0, int(min(p[1] for p in P))), min(W - 1, int(max(p[1] for p in P)) + 1)
            (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = P
            det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if maxx - minx <= 1 and maxy - miny <= 1 or abs(det) < 1e-9:
                px, py = int((x0 + x1 + x2) / 3), int((y0 + y1 + y2) / 3)
                if 0 <= px < W and 0 <= py < W:
                    k = py * W + px
                    zz = (z0 + z1 + z2) / 3
                    if zz < zb[k]:
                        zb[k] = zz
                        img[3 * k:3 * k + 3] = bytes(col)
                continue
            for py in range(miny, maxy + 1):
                cy = py + 0.5
                for px in range(minx, maxx + 1):
                    cx = px + 0.5
                    a = ((y1 - y2) * (cx - x2) + (x2 - x1) * (cy - y2)) / det
                    if a < -0.001:
                        continue
                    b = ((y2 - y0) * (cx - x2) + (x0 - x2) * (cy - y2)) / det
                    g = 1 - a - b
                    if b < -0.001 or g < -0.001:
                        continue
                    zz = a * z0 + b * z1 + g * z2
                    k = py * W + px
                    if zz < zb[k]:
                        zb[k] = zz
                        img[3 * k:3 * k + 3] = bytes(col)
        gx, gy = (vi % 2) * W, (vi // 2) * W
        for row in range(W):
            canvas[gy + row][3 * gx:3 * (gx + W)] = img[3 * row * W:3 * (row + 1) * W]
    for i in range(2 * W):  # divider lines
        canvas[W][3 * i:3 * i + 3] = b"\x60\x60\x60"
        canvas[i][3 * W:3 * W + 3] = b"\x60\x60\x60"
    png(dest, [bytes(r) for r in canvas], 2 * W)


# ---------- orientation ----------

def slicer_orient(path: Path):
    """The slicer's own auto-orient: (best up vector, candidate list) from its log, or (None, [])."""
    if not SLICER.exists() or path.suffix.lower() != ".stl":
        return None, []
    r = subprocess.run([str(SLICER), "--orient", "1", "--info", str(path.resolve())],
                       capture_output=True, text=True, cwd=path.resolve().parent)
    for f in path.resolve().parent.glob("0000*.log"):  # the CLI drops logs in cwd
        f.unlink(missing_ok=True)
    num = r"\s*([-\d.]+)" * 3
    best = re.search(r"best:" + num, r.stdout)
    cands = [tuple(map(float, m)) for m in re.findall(r"orientation:" + num, r.stdout)]
    return (tuple(map(float, best.groups())) if best else None), cands


def candidates(tris, extra=()):
    """Up vectors worth trying: the file's own, the axes, each big flat face down, extras."""
    areas: dict = {}
    for t in tris:
        (nx, ny, nz), a = normal_area(t)
        if a:
            k = (round(nx, 2), round(ny, 2), round(nz, 2))
            areas[k] = areas.get(k, 0) + a
    total = sum(areas.values())
    flats = [(-k[0], -k[1], -k[2]) for k, a in sorted(areas.items(), key=lambda kv: -kv[1])[:8]
             if a > 0.01 * total]  # face down => up is minus its normal
    out = []
    for v in [(0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), *flats, *extra]:
        n = math.sqrt(sum(c * c for c in v))
        v = tuple(c / n for c in v)
        if all(sum(a * b for a, b in zip(v, w)) < 0.999 for w, _ in out):
            out.append((v, ""))
    notes = []
    for v, _ in out:
        tags = []
        if v[2] > 0.999:
            tags.append("as in file")
        if extra and sum(a * b for a, b in zip(v, extra[0])) > 0.999:
            tags.append("slicer's pick")
        notes.append((v, ", ".join(tags)))
    return notes


def fmt(v):
    return ",".join(f"{c:.3g}" if abs(c) > 1e-9 else "0" for c in v)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["info", "render", "orient", "rotate"])
    ap.add_argument("file")
    ap.add_argument("dest", nargs="?")
    ap.add_argument("--up", default="0,0,1")
    ap.add_argument("--threshold", type=float, default=45.0)
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--out")
    ap.add_argument("--item", type=int, help="3MF build item (1-based) when a project holds several")
    ap.add_argument("--scale", type=float, default=1.0, help="uniform scale factor")
    a = ap.parse_args(argv)
    path = Path(a.file)
    out = Path(a.out) if a.out else path.parent / "mesh"
    raw = load(path, a.item)
    if a.scale != 1.0:
        raw = [tuple(c * a.scale for c in t) for t in raw]
    up = tuple(float(c) for c in a.up.split(","))

    if a.cmd == "rotate":
        if not a.dest:
            raise SystemExit("rotate needs OUT.stl")
        write_stl(transform(raw, up), Path(a.dest))
        print(a.dest)
        return
    if a.cmd == "info":
        res = {"file": str(path), "facets": len(raw), **analyze(transform(raw, up), a.threshold)}
        if SLICER.exists() and path.suffix.lower() == ".stl":
            r = subprocess.run([str(SLICER), "--info", str(path.resolve())], capture_output=True, text=True)
            res["slicer_info"] = dict(re.findall(r"(manifold|number_of_parts|volume) = (\S+)", r.stdout))
        print(json.dumps(res, indent=1))
        return
    out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "render":
        dest = out / f"{path.stem}_up_{fmt(up).replace(',', '_')}.png"
        render(transform(raw, up), dest, a.threshold)
        print(dest)
        return
    # orient
    best, _ = slicer_orient(path)
    rows = []
    for v, note in candidates(raw, (best,) if best else ()):
        placed = transform(raw, v)
        s = analyze(placed, a.threshold)
        rows.append({"up": fmt(v), "note": note, **s})
    # rank: least support volume, then least support on the part, then lower height
    # rank: fits the bed, then least support (support on the part counts extra), with a penalty for
    # tall-on-a-small-footprint, then lower height
    rows.sort(key=lambda r: (not r["fits_bed"],
                             r["support"]["volume_cm3"] + r["support"]["on_model_mm2"] / 200
                             + 2 * max(0.0, r["height_per_sqrt_contact"] - 3),
                             r["size_mm"][2]))
    for r in rows[:a.top]:
        dest = out / f"{path.stem}_up_{r['up'].replace(',', '_')}.png"
        render(transform(raw, tuple(float(c) for c in r["up"].split(","))), dest, a.threshold)
        r["image"] = str(dest)
    print(json.dumps({"file": str(path), "threshold_deg": a.threshold, "facets": len(raw),
                      "ranked": rows}, indent=1))


if __name__ == "__main__":
    main()
