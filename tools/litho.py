"""Lithophane disc generator: photo -> round lithophane STL with a solid rim, plus a lit preview.

usage:
  python tools/litho.py disc PHOTO OUT.stl [options]     writes OUT.stl, OUT-preview.png, OUT.json
  python tools/litho.py preview PHOTO OUT.png [options]  preview only (fast; use to tune crop/gamma)
  python tools/litho.py wedge OUT.stl [--from 0.6 --to 3.4 --step 0.2 --step-width 5 --height 15]
      calibration strip: print it like the lithophane (upright), hold it against the real light in the
      dark and photograph it with exposure locked; the steps give --t1 and the useful --min/--max.

Geometry (mm): --diameter 60 (outer, incl. rim)  --frame 2 (rim width)  --frame-thick 3.0
               --min 0.8 (brightest)  --max 3.0 (darkest)  --res 0.2 (mesh spacing)
Image:         --crop X,Y,SIZE (square, source pixels after EXIF rotation; default: centred largest square)
               --grey R,G,B (channel weights for greyscale; default 0.299,0.587,0.114 = luminance;
                 more red lightens and smooths skin, darkens blues and greens)
               --local A (local contrast: add A x (image - its blur over ~1/8 of the picture); 0 = off, try 0.3-0.8)
               --sharpen A (fine-edge sharpening, blur radius ~0.3 mm; 0 = off, try 0.5-1.5)
               --clip 0.5 (auto-contrast: % of darkest/brightest pixels clipped; 0 = off)
               --gamma 1.0 (<1 lightens mid-tones, >1 darkens)
Mapping:       --mapping log (default; Beer-Lambert, light through the disc follows the photo's brightness)
               or linear (thickness linear in brightness, what most web tools do)
               --t1 0.4 (fraction of light through 1 mm of the filament)
Filament:      --filament KEY loads t1/min/max from tools/litho_filaments.json (explicit flags win).
               One entry per filament; fill it in from a wedge print. `litho.py filaments` lists them.
Output:        --mirror (image reads correctly from the flat side instead of the relief side)
               --upright (stand the disc on its edge, relief facing +X, for printing vertically; each layer is then a
               strip whose ends are on the rim at +/-Y, so seam_position=back puts the seam on the rim)

The disc lies flat: back at z=0, relief on top, rim at --frame-thick. The mesh is polar rings
zipped together (watertight by construction). Prints size and estimated PLA grams.
Layers: photo -> tone() -> thickness() is shape-independent; build() is the disc geometry.
A new shape (rectangle, heart, curved panel) is a new builder fed by the same sampler.
Needs Pillow and numpy.
"""
import argparse, json, math, os, struct, sys

import numpy as np
from PIL import Image, ImageOps

PLA_DENSITY = 1.24  # g/cm3
FILAMENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "litho_filaments.json")


def load(path, crop, grey=None):
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    if grey:
        k = np.array(grey, dtype=float) / sum(grey)
        im = Image.fromarray(np.clip(np.asarray(im, dtype=float) @ k, 0, 255).astype(np.uint8))
    else:
        im = im.convert("L")
    w, h = im.size
    if crop:
        x, y, s = crop
    else:
        s = min(w, h); x, y = (w - s) // 2, (h - s) // 2
    if x < 0 or y < 0 or x + s > w or y + s > h:
        sys.exit(f"crop {x},{y},{s} is outside the {w}x{h} image")
    im = im.crop((x, y, x + s, y + s))
    return im, (w, h), (x, y, s)


def blur(a, sigma):
    """Separable Gaussian blur, edges reflected."""
    r = max(1, int(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2); k /= k.sum()
    p = np.pad(a, r, mode="reflect")
    p = np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 0, p)
    return np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 1, p)


def tone(a, clip, gamma, local=0.0, sharpen=0.0, px_mm=0.2):
    """a: float 0..1 square array. Local contrast and sharpening, auto-contrast inside the inscribed
    circle, then gamma."""
    n = a.shape[0]
    if local:
        a = a + local * (a - blur(a, n / 8 / 2.5))
    if sharpen:
        a = a + sharpen * (a - blur(a, max(0.6, 0.3 / px_mm)))
    yy, xx = np.mgrid[0:n, 0:n]
    inside = (xx - (n - 1) / 2) ** 2 + (yy - (n - 1) / 2) ** 2 <= ((n - 1) / 2) ** 2
    if clip > 0:
        lo, hi = np.percentile(a[inside], [clip, 100 - clip])
        if hi > lo:
            a = np.clip((a - lo) / (hi - lo), 0, 1)
    return np.clip(a, 0, 1) ** gamma


def thickness(b, o):
    """b: brightness 0..1 (1 = bright) -> thickness mm."""
    span = o.max - o.min
    if o.mapping == "linear":
        return o.max - b * span
    bmin = o.t1 ** span                     # relative light through the thickest part
    r = bmin + b * (1 - bmin)               # wanted relative light
    return o.min + np.log(r) / math.log(o.t1)


def sampler(img, ri, mirror):
    """Bilinear sampler of the toned image over the image circle (radius ri mm)."""
    n = img.shape[0]

    def f(x, y):
        if mirror:
            x = -x
        u = (x / ri * 0.5 + 0.5) * (n - 1)
        v = (0.5 - y / ri * 0.5) * (n - 1)
        u = np.clip(u, 0, n - 1); v = np.clip(v, 0, n - 1)
        u0 = np.minimum(np.floor(u).astype(int), n - 2); v0 = np.minimum(np.floor(v).astype(int), n - 2)
        fu, fv = u - u0, v - v0
        return (img[v0, u0] * (1 - fu) * (1 - fv) + img[v0, u0 + 1] * fu * (1 - fv)
                + img[v0 + 1, u0] * (1 - fu) * fv + img[v0 + 1, u0 + 1] * fu * fv)
    return f


def ring(r, res):
    n = max(6, math.ceil(2 * math.pi * r / res))
    t = np.arange(n) * (2 * math.pi / n)
    return r * np.cos(t), r * np.sin(t)


def zipper(A, B, tris):
    """Triangulate the band between consecutive rings A -> B (vertex index lists)."""
    na, nb = len(A), len(B)
    if na == 1:
        for j in range(nb):
            tris.append((A[0], B[j], B[(j + 1) % nb]))
        return
    if nb == 1:
        for i in range(na):
            tris.append((A[i], B[0], A[(i + 1) % na]))
        return
    i = j = 0
    while i < na or j < nb:
        if i < na and (j == nb or (i + 1) / na <= (j + 1) / nb):
            tris.append((A[i % na], B[j % nb], A[(i + 1) % na])); i += 1
        else:
            tris.append((A[i % na], B[j % nb], B[(j + 1) % nb])); j += 1


def build(img, o):
    ro = o.diameter / 2
    ri = ro - o.frame
    samp = sampler(img, ri, o.mirror)
    V, rings = [], []

    def add(x, y, z):
        start = sum(len(v) for v in V)
        V.append(np.column_stack([x, y, z]))
        rings.append(list(range(start, start + len(x))))

    k = max(2, math.ceil(ri / o.res))
    add(np.zeros(1), np.zeros(1), thickness(samp(np.zeros(1), np.zeros(1)), o))   # centre
    for i in range(1, k + 1):
        x, y = ring(ri * i / k, o.res)
        add(x, y, thickness(samp(x, y), o))
    x, y = ring(ri + 0.05, o.res)
    add(x, y, np.full(len(x), o.frame_thick))       # rim inner edge (steep step from image)
    x, y = ring(ro, o.res)
    add(x, y, np.full(len(x), o.frame_thick))       # rim outer top
    add(x, y, np.zeros(len(x)))                     # outer wall bottom
    add(np.zeros(1), np.zeros(1), np.zeros(1))      # back centre
    tris = []
    for a, b in zip(rings, rings[1:]):
        zipper(a, b, tris)
    V = np.vstack(V)
    F = np.array(tris, dtype=np.int64)
    if o.upright:
        V = np.column_stack([V[:, 2], V[:, 0], V[:, 1]])    # cyclic axis swap = rotation (keeps winding)
        V[:, 2] += ro
    return V, F


def wedge(steps, width, height):
    """Calibration step wedge standing upright: steps along X (thin -> thick), thickness along Y,
    height along Z. Built as one extruded staircase polygon, so it is a single watertight shell."""
    n = len(steps)
    xs = [i * width for i in range(n + 1)]
    idx, V = {}, []

    def vid(x, y, z):
        k = (round(x, 4), round(y, 4), round(z, 4))
        if k not in idx:
            idx[k] = len(V); V.append(k)
        return idx[k]

    caps = []                                     # CCW triangles of the profile in XY
    for i, t in enumerate(steps):
        A, B, C, D = (xs[i], 0), (xs[i + 1], 0), (xs[i + 1], t), (xs[i], t)
        if i == 0:
            caps += [(A, B, C), (A, C, D)]
        else:
            E = (xs[i], steps[i - 1])
            caps += [(C, D, E), (C, E, A), (C, A, B)]
    loop = [(x, 0) for x in xs] + [(xs[n], steps[-1])]
    for i in range(n - 1, 0, -1):
        loop += [(xs[i], steps[i]), (xs[i], steps[i - 1])]
    loop += [(0, steps[0])]
    tris = []
    for a, b, c in caps:
        tris.append((vid(*a, height), vid(*b, height), vid(*c, height)))   # top, +Z
        tris.append((vid(*a, 0), vid(*c, 0), vid(*b, 0)))                  # bottom, -Z
    for p, q in zip(loop, loop[1:] + loop[:1]):
        p0, q0, q1, p1 = vid(*p, 0), vid(*q, 0), vid(*q, height), vid(*p, height)
        tris += [(p0, q0, q1), (p0, q1, p1)]
    return np.array(V, dtype=float), np.array(tris, dtype=np.int64)


def write_stl(path, V, F):
    t = V[F]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True); ln[ln == 0] = 1
    rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n / ln; rec["v"] = t
    with open(path, "wb") as f:
        f.write(b"litho.py".ljust(80, b" ") + struct.pack("<I", len(F)) + rec.tobytes())
    vol = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6
    return abs(vol)


def preview(img, o, path):
    """Left: toned photo as it will be mapped. Right: simulated look when lit from behind."""
    n = 600
    ro = o.diameter / 2; ri = ro - o.frame
    c = (np.arange(n) + 0.5) / n * 2 * ro - ro
    X, Y = np.meshgrid(c, -c)
    R = np.hypot(X, Y)
    samp = sampler(img, ri, False)
    b = samp(np.clip(X, -ri, ri), np.clip(Y, -ri, ri))
    t = np.where(R <= ri, thickness(b, o), o.frame_thick)
    lit = o.t1 ** (t - o.min)                       # relative light transmitted (linear)
    lit = lit ** (1 / 2.2)                          # to display brightness
    lit[R > ro] = 0
    src = np.where(R <= ri, b, 0.15); src[R > ro] = 0
    out = np.hstack([src, np.full((n, 12), 1.0), lit])
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(path)


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("photo"); common.add_argument("out")
    common.add_argument("--diameter", type=float, default=60.0)
    common.add_argument("--frame", type=float, default=2.0)
    common.add_argument("--frame-thick", type=float, default=3.0)
    common.add_argument("--min", type=float)
    common.add_argument("--max", type=float)
    common.add_argument("--res", type=float, default=0.2)
    common.add_argument("--crop", type=lambda s: tuple(int(v) for v in s.split(",")))
    common.add_argument("--grey", type=lambda s: tuple(float(v) for v in s.split(",")))
    common.add_argument("--local", type=float, default=0.0)
    common.add_argument("--sharpen", type=float, default=0.0)
    common.add_argument("--clip", type=float, default=0.5)
    common.add_argument("--gamma", type=float, default=1.0)
    common.add_argument("--mapping", choices=["log", "linear"], default="log")
    common.add_argument("--t1", type=float)
    common.add_argument("--filament")
    common.add_argument("--mirror", action="store_true")
    common.add_argument("--upright", action="store_true")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("disc", parents=[common]); sub.add_parser("preview", parents=[common])
    sub.add_parser("filaments")
    w = sub.add_parser("wedge"); w.add_argument("out")
    w.add_argument("--from", dest="t0", type=float, default=0.6)
    w.add_argument("--to", dest="t9", type=float, default=3.4)
    w.add_argument("--step", type=float, default=0.2)
    w.add_argument("--step-width", type=float, default=5.0)
    w.add_argument("--height", type=float, default=15.0)
    o = p.parse_args()
    if o.cmd == "wedge":
        steps = [round(o.t0 + i * o.step, 3) for i in range(int(round((o.t9 - o.t0) / o.step)) + 1)]
        V, F = wedge(steps, o.step_width, o.height)
        vol = write_stl(o.out, V, F)
        print(f"wrote {o.out}: {len(steps)} steps {steps[0]}..{steps[-1]} mm (thin end at X=0), "
              f"{len(steps) * o.step_width:g} x {steps[-1]} x {o.height:g} mm, ~{vol / 1000 * PLA_DENSITY:.1f} g PLA")
        return
    profiles = json.load(open(FILAMENTS, encoding="utf-8"))
    if o.cmd == "filaments":
        for k, v in profiles.items():
            print(f"{k}: t1 {v['t1']}, min {v['min']}, max {v['max']}, {v.get('status', '')}")
        return
    prof = {}
    if o.filament:
        if o.filament not in profiles:
            sys.exit(f"unknown filament {o.filament!r}; known: {', '.join(profiles)} (add it to {FILAMENTS})")
        prof = profiles[o.filament]
        if prof.get("status", "").startswith("unmeasured"):
            print(f"note: {o.filament} is unmeasured; t1/min/max are starting guesses")
    for k, d in (("t1", 0.4), ("min", 0.8), ("max", 3.0)):
        if getattr(o, k) is None:
            setattr(o, k, prof.get(k, d))
    if not (0 < o.min < o.max) or o.frame >= o.diameter / 2 or not (0 < o.t1 < 1):
        sys.exit("need 0 < min < max, frame < radius, 0 < t1 < 1")

    im, size, crop = load(o.photo, o.crop, o.grey)
    ri = o.diameter / 2 - o.frame
    npx = max(64, int(2 * ri / o.res) + 1)
    if im.size[0] < npx:
        print(f"note: crop is {im.size[0]} px, below the {npx} px the mesh can use; detail will be soft")
    a = np.asarray(im.resize((npx, npx), Image.LANCZOS), dtype=float) / 255
    img = tone(a, o.clip, o.gamma, o.local, o.sharpen, 2 * ri / npx)

    stem = os.path.splitext(o.out)[0]
    if o.cmd == "preview":
        preview(img, o, o.out)
        print(f"wrote {o.out}  (photo {size[0]}x{size[1]}, crop {crop})")
        return
    V, F = build(img, o)
    vol = write_stl(o.out, V, F)
    preview(img, o, stem + "-preview.png")
    info = {
        "photo": os.path.abspath(o.photo), "photo_size": size, "crop": crop,
        "settings": {k: getattr(o, k) for k in ("filament", "diameter", "frame", "frame_thick", "min", "max", "res",
                                                 "grey", "local", "sharpen", "clip", "gamma", "mapping", "t1", "mirror", "upright")},
        "facets": len(F), "volume_mm3": round(vol, 1), "pla_g": round(vol / 1000 * PLA_DENSITY, 1),
        "bbox_mm": [round(float(v), 2) for v in (V.max(0) - V.min(0))],
    }
    json.dump(info, open(stem + ".json", "w", encoding="utf-8"), indent=1)
    print(f"wrote {o.out}: {len(F)} facets, bbox {info['bbox_mm']} mm, "
          f"volume {vol / 1000:.2f} cm3 = ~{info['pla_g']} g PLA (before supports/brim)")
    print(f"preview {stem}-preview.png, settings {stem}.json")


if __name__ == "__main__":
    main()
