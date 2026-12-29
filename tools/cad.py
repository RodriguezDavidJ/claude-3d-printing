"""Design our own models and check them; cut open and measure any model.

Usage:
  python cad.py check DESIGN.py [--all]     build, export, run every check, draw the images. Exit 1 if anything fails
  python cad.py check FILE.stl|3mf|step     the automatic checks only, on someone else's model (report in mesh/check-<name>/)
  python cad.py section FILE... --x N | --y N | --z N [--scan u=N] [--scan v=N] [--out PNG]
                                            cutaway with measured spans and hole diameters (DESIGN.py, STL, 3MF, STEP)
  python cad.py look FILE|DESIGN.py [--from x,y,z ...] [--cut x=N|y=N|z=N] [--apart] [--only NAME,NAME] [--at x,y,z --zoom MM] [--out PNG]
                                            just draw it, no checks: from any side, cut open, taken apart along its routes, close up
  python cad.py selftest                    prove each check still catches a planted fault (after any change to
                                            cad.py, cadcheck.py or the library versions)

How to write a design script, and what is checked: the header of cadcheck.py.
`check DESIGN.py` writes <part>.stl (already in print orientation, on the bed) and <part>.step beside the script, and
checks/report.json plus images in checks/. slicer.py refuses an STL whose design has failing or out-of-date checks.

Reading the result: NEED lines say whether the thing will do its job; "open" ones still have to be settled. FAIL must be fixed. WARN needs a look and a reason. NOT CHECKED lists what a pass does not
cover; close it or tell the user. ASSUMED dimensions are guesses: ask before printing.

Section planes: --z cuts horizontally (u = x, v = y); --x shows u = y, v = z; --y shows u = x, v = z. Coordinates are the
model's own. Default scans run through the middle; --scan v=12 measures along the line at v = 12.
Runs in its own Python environment (tools/.cad-env, versions in cad-requirements.txt) and switches to it by itself.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = Path(os.environ.get("CAD_ENV") or HERE / ".cad-env")
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if Path(sys.prefix).resolve() != ENV.resolve():
    if not PY.exists():
        sys.exit("tools/.cad-env is missing; rebuild it with the commands at the top of tools/cad-requirements.txt")
    sys.exit(subprocess.run([str(PY), str(Path(__file__).resolve()), *sys.argv[1:]]).returncode)

import numpy as np  # noqa: E402

sys.path.insert(0, str(HERE))
import cadcheck as cc  # noqa: E402
import mesh as meshtool  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
AXES = {"x": (0, (1, 2)), "y": (1, (0, 2)), "z": (2, (0, 1))}
PALETTE = ["#4477aa", "#ee6677", "#228833", "#ccbb44", "#66ccee", "#aa3377", "#bbbbbb"]


def build(path: Path, audited=True):
    """Run a design script, every boolean audited unless it's only to look at. Returns (design, audit)."""
    import runpy
    audit = cc.BooleanAudit()
    cc.Design.current = None
    if audited:
        audit.install()
    cwd = Path.cwd()
    try:
        os.chdir(path.parent)                       # file paths in a design are relative to it
        runpy.run_path(str(path), run_name="__main__")
    finally:
        os.chdir(cwd)
        if audited:
            audit.remove()
    if cc.Design.current is None:
        sys.exit(f"{path.name} never creates a Design")
    d = cc.Design.current
    used = {(path.parent / n).resolve() for n in cc.inputs_of(path)}
    for n, it in d.items.items():
        if it["role"] != "standin" and used & {(path.parent / f"{n}{e}").resolve() for e in (".stl", ".step")}:
            sys.exit(f"part {n!r} would overwrite the input file it is built from; give the part another name")
    for it in d.items.values():
        if isinstance(it["shape"], (str, Path)):
            it["shape"] = (path.parent / it["shape"]).resolve()
    return d, audit


def triangles_of(path: Path, design=None) -> dict:
    """{name: triangles} for any file we can read, in the model's own coordinates."""
    if path.suffix.lower() == ".py":
        d = design or build(path, audited=False)[0]
        return {n: (i["shape"].triangles() if isinstance(i["shape"], cc.MeshBody)
                    else cc.shape_triangles(i["shape"], cc.EXPORT_TOL) if not isinstance(i["shape"], Path)
                    else next(iter(triangles_of(i["shape"]).values())))
                for n, i in d.items.items() if i["role"] != "coupon"}
    if path.suffix.lower() in (".step", ".stp"):
        from build123d import import_step
        return {path.stem: cc.shape_triangles(import_step(str(path)), cc.EXPORT_TOL)}
    return {path.stem: cc.read_triangles(path)}


def circle(pts):
    """(centre, diameter) if the closed outline is a circle to within 0.05 mm."""
    if len(pts) < 12:
        return None
    A = np.c_[2 * pts, np.ones(len(pts))]
    sol, *_ = np.linalg.lstsq(A, (pts ** 2).sum(1), rcond=None)
    r = np.sqrt(sol[2] + sol[0] ** 2 + sol[1] ** 2)
    away = np.linalg.norm(pts - sol[:2], axis=1)
    if np.abs(away - r).max() > 0.05:
        return None
    return sol[:2], 2 * away.max()           # facet corners sit on the true circle, the cuts between them inside it


def section(named: dict, axis: str, at: float, dest: Path, scans=()):
    """Draw one cut; return the measurements."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import trimesh
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath
    from shapely.ops import linemerge
    k, (u, v) = AXES[axis]
    normal = np.eye(3)[k]
    fig, ax = plt.subplots(figsize=(9, 9), dpi=110)
    found, lo, hi = {}, np.full(2, np.inf), np.full(2, -np.inf)
    for i, (name, tris) in enumerate(named.items()):
        V, F = cc.weld(tris)
        tm = trimesh.Trimesh(V, F, process=False)
        seg = trimesh.intersections.mesh_plane(tm, normal, normal * (at + 1e-5))   # off any flat face lying exactly here
        if not len(seg):
            continue
        seg = np.round(seg[:, :, [u, v]], 4)
        seg = seg[np.linalg.norm(seg[:, 0] - seg[:, 1], axis=1) > 1e-4]
        merged = linemerge([s.tolist() for s in seg])
        rings = [np.array(g.coords) for g in getattr(merged, "geoms", [merged])]
        col = PALETTE[i % len(PALETTE)]
        ax.add_patch(PathPatch(MPath.make_compound_path(*[MPath(r) for r in rings]), facecolor=col, alpha=0.45, edgecolor=col, lw=1, label=name))
        circles = []
        for r in rings:
            lo, hi = np.minimum(lo, r.min(0)), np.maximum(hi, r.max(0))
            c = circle(r[:-1]) if np.allclose(r[0], r[-1]) else None
            if c:
                circles.append({"center": [round(float(x), 2) for x in c[0]], "diameter": round(float(c[1]), 2)})
        for c in sorted(circles, key=lambda c: -c["diameter"])[:8]:
            ax.annotate(f"Ø{c['diameter']:.2f}", (c["center"][0] + c["diameter"] / 2 * 0.707, c["center"][1] + c["diameter"] / 2 * 0.707), fontsize=8, color=col)
        found[name] = {"circles": circles, "scans": {}}
    if not found:
        plt.close(fig)
        return None
    if not scans:
        scans = [("v", (lo[1] + hi[1]) / 2), ("u", (lo[0] + hi[0]) / 2)]
    pad = 0.06 * max(hi - lo) + 1
    for which, val in scans:
        start, d = np.zeros(3), np.zeros(3)
        start[k] = at + 1e-5
        along = u if which == "v" else v
        start[v if which == "v" else u] = val + 1e-5
        start[along] = (lo[0] if which == "v" else lo[1]) - 10
        d[along] = 1
        (ax.axhline if which == "v" else ax.axvline)(val, color="#888", lw=0.6, ls="--")
        for name in found:
            spans = [(a + start[along], b + start[along]) for a, b in cc.ray_spans(named[name], start, d)]
            found[name]["scans"][f"{which}={val:.2f}"] = {"solid_gap_solid": cc.alternating(spans), "from": round(spans[0][0], 3) if spans else None}
            marks = [(a, b, f"{b - a:.2f}") for a, b in spans] + [(a[1], b[0], f"({b[0] - a[1]:.2f})") for a, b in zip(spans, spans[1:])]
            for a, b, txt in marks:
                p = ((a + b) / 2, val) if which == "v" else (val, (a + b) / 2)
                ax.annotate(txt, p, fontsize=7, ha="center", va="bottom", rotation=0 if which == "v" else 90)
    ax.set_xlim(lo[0] - pad, hi[0] + pad)
    ax.set_ylim(lo[1] - pad, hi[1] + pad)
    ax.set_aspect("equal")
    ax.set_xlabel("xyz"[u] + " (mm)")
    ax.set_ylabel("xyz"[v] + " (mm)")
    ax.set_title(f"cut at {axis} = {at:g}   solid lengths, (gaps), Ø circles", fontsize=10)
    ax.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return found


def unit(v):
    return np.asarray(v, float) / np.linalg.norm(v)


def picture(named: dict, dest: Path, views=None, cut=None, apart=None, at=None, zoom=None, overhangs=False, size=560):
    """Shaded drawing with outlines, one panel per view (camera directions). cut=("x", 0): everything beyond that plane is taken
    away and the cut faces are drawn pale. apart={name: 4x4}: where to draw a part instead of in place."""
    import trimesh
    from PIL import Image, ImageDraw
    k = AXES[cut[0]][0] if cut else None
    if views is None:
        views = meshtool.VIEWS if not cut else [unit(np.eye(3)[k] + 0.001), np.eye(3)[k] + [0.45, -0.45, 0.4] * (1 - np.eye(3)[k])]
    tris, cols = [], []
    for i, (name, t) in enumerate(named.items()):
        base = np.array([int(PALETTE[i % len(PALETTE)][j:j + 2], 16) for j in (1, 3, 5)], float)
        if cut and (man := cc.manifold_of(t)) is not None:
            m = man.trim_by_plane(tuple(-np.eye(3)[k]), -cut[1]).to_mesh64()
            t = np.asarray(m.vert_properties)[:, :3][np.asarray(m.tri_verts)]
        if not len(t):
            continue
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        c = np.tile(base, (len(t), 1))
        if overhangs:                                          # same colours as mesh.py: red needs support, orange nearly, green on the bed
            low, high = t[..., 2].min(1), t[..., 2].max(1)
            c[:] = (165, 180, 200)
            c[(low > meshtool.ON_BED / 2) & (-n[:, 2] > np.cos(np.radians(55)))] = (240, 150, 40)
            c[(low > meshtool.ON_BED / 2) & (-n[:, 2] > np.cos(np.radians(45)))] = (225, 50, 50)
            c[(n[:, 2] < -0.985) & (high < meshtool.ON_BED)] = (70, 170, 90)
        if cut:
            c[(n[:, k] > 0.999) & (np.abs(t[..., k] - cut[1]).max(1) < 1e-3)] = base * 0.35 + 255 * 0.65
        if apart and name in apart:
            t = t @ apart[name][:3, :3].T + apart[name][:3, 3]
        tris.append(t)
        cols.append(np.c_[c, np.full(len(t), i)])
    if not tris:
        return False
    tris, cols = np.concatenate(tris), np.concatenate(cols)
    tm = trimesh.Trimesh(tris.reshape(-1, 3), np.arange(3 * len(tris)).reshape(-1, 3), process=False)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    pts = tris.reshape(-1, 3)
    columns = min(2, len(views))
    sheet = Image.new("RGB", (columns * size, -(-len(views) // columns) * size))
    for vi, d in enumerate(views):
        r, u, f = (np.array(x) for x in meshtool.basis(tuple(d)))
        px, py = pts @ r, pts @ u
        mid = (np.array(at) @ r, np.array(at) @ u) if at is not None else ((px.min() + px.max()) / 2, (py.min() + py.max()) / 2)
        half = zoom / 2 if zoom else max(np.ptp(px), np.ptp(py)) / 2 * 1.05
        g = (np.arange(size) + 0.5) / size * 2 - 1
        X, Y = np.meshgrid(mid[0] + g * half, mid[1] - g * half)
        O = X.reshape(-1, 1) * r + Y.reshape(-1, 1) * u + f * ((pts @ f).min() - 10)
        hit = tm.ray.intersects_first(O, np.tile(f, (len(O), 1)))
        on = hit >= 0
        N = np.zeros((size * size, 3))
        N[on] = n[hit[on]] * -np.sign(n[hit[on]] @ f)[:, None]
        light = unit(-f + 0.3 * u - 0.25 * r)
        img = np.tile([28.0, 28, 32], (size * size, 1))
        img[on] = cols[hit[on], :3] * (0.35 + 0.65 * np.clip(N[on] @ light, 0, 1))[:, None]
        depth = np.full(size * size, 1e6)
        slope = n[hit[on]] @ f
        depth[on] = np.einsum("ij,ij->i", tris[hit[on], 0] - O[on], n[hit[on]]) / np.where(np.abs(slope) < 1e-6, 1e-6, slope)
        part = np.where(on, cols[hit, 3], -1).reshape(size, size)
        N, depth, line = N.reshape(size, size, 3), depth.reshape(size, size), np.zeros((size, size), bool)
        for a, b in ((np.s_[:, 1:], np.s_[:, :-1]), (np.s_[1:], np.s_[:-1])):
            steep = 1 / np.maximum(np.abs(np.minimum(np.abs(N[a] @ f), np.abs(N[b] @ f))), 0.05)
            line[a] |= (part[a] != part[b]) | ((N[a] * N[b]).sum(-1) < 0.85) | (np.abs(depth[a] - depth[b]) > (4 + 3 * steep) * 2 * half / size)
        img = img.reshape(size, size, 3)
        img[line] *= 0.35
        panel = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
        ImageDraw.Draw(panel).text((8, 6), "from (" + ", ".join(f"{x:.2g}" for x in np.round(d, 2)) + ")" + (f", cut at {cut[0]} = {cut[1]:g}" if cut else "")
                                   + (", taken apart" if apart else ""), fill=(200, 200, 200))
        sheet.paste(panel, (vi % columns * size, vi // columns * size))
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return True


def taken_apart(design) -> dict:
    """Where each part ends up at the end of its declared route."""
    return {q["a"]: cc.Runner.pose(q["out"], len(q["out"])) for q in design.asks if q["check"] == "route" and q["leaves"]}


def look(path: Path, a) -> int:
    design = build(path, audited=False)[0] if path.suffix.lower() == ".py" else None
    named = triangles_of(path, design)
    if a.only:
        named = {n: named[n] for n in a.only.split(",")}
    nums = lambda s: tuple(float(x) for x in s.split(","))     # noqa: E731
    cut = (a.cut.split("=")[0], float(a.cut.split("=")[1])) if a.cut else None
    dest = a.out or path.parent / "mesh" / f"{path.stem}-look.png"
    if not picture(named, dest, [nums(v) for v in a.view] or None, cut, taken_apart(design) if a.apart and design else None,
                   nums(a.at) if a.at else None, a.zoom, size=1000 if len(a.view) == 1 else 700):
        sys.exit("nothing left to draw")
    print(dest)
    return 0


def images(design, run, dest: Path):
    out = []
    for name, stl in run.files.items():
        p = dest / f"{name}.png"
        picture({name: cc.read_triangles(stl)}, p, overhangs=True)
        out.append(p)
    named = {n: t for n, t in run.tris.items() if design.items[n]["role"] != "coupon" and len(t)}
    if not named:
        return out
    if len(named) > 1:
        p = dest / "assembly.png"
        picture(named, p)
        out.append(p)
        ways = taken_apart(design)
        if ways:
            picture(named, dest / "apart.png", apart=ways)
            out.append(dest / "apart.png")
    pts = np.concatenate([t.reshape(-1, 3) for t in named.values()])
    mid = (pts.min(0) + pts.max(0)) / 2
    for axis, at in design.sections or [("x", round(float(mid[0]), 2) + 0.0), ("y", round(float(mid[1]), 2) + 0.0)]:
        p = dest / f"section-{axis}{at:g}.png"
        if section(named, axis, at, p):
            out.append(p)
        if axis == (design.sections or [("x", 0)])[0][0] and picture(named, dest / "cutaway.png", cut=(axis, at)):
            out.append(dest / "cutaway.png")
    return out


def show(rep, every=False):
    rows = [r for r in rep["results"] if r["check"] != "need"]
    for r in rep["results"]:
        if r["check"] == "need":
            print(f"{'NEED ' + {'ok': 'ok', 'fail': 'FAIL', 'warn': 'WARN', 'unchecked': 'open'}[r['level']]:<12}{r['what']}  <- {r['text']}")
    for level, label in (("fail", "FAIL"), ("warn", "WARN"), ("unchecked", "NOT CHECKED")):
        for r in rows:
            if r["level"] == level:
                print(f"{label:<12}{r['check']:<16}{r['what']}: {r['text']}")
    for d in rep["dims"]:
        if d["assumed"]:
            print(f"{'ASSUMED':<12}{d['name']} = {d['value']}: {d['source']}")
    if every:
        for r in rows:
            if r["level"] == "ok":
                print(f"{'ok':<12}{r['check']:<16}{r['what']}: {r['text']}")
    else:
        print(f"{'ok':<12}{sum(r['level'] == 'ok' for r in rows)} checks passed (--all lists them; all are in checks/report.json)")
    c = rep["counts"]
    print(f"\n{rep['status'].upper()}: {c['ok']} ok, {c['fail']} failed, {c['warn']} warnings, {c['unchecked']} not checked")


def check(path: Path, out: Path | None, every=False) -> int:
    if path.suffix.lower() == ".py":
        d, audit = build(path)
        run = cc.Runner(d, out or path.parent, audit)
        dest, src = (out or path.parent) / "checks", path
    else:
        d = cc.Design(path.name)
        d.part(path.stem.replace(" ", "_"), path)
        import tempfile
        run = cc.Runner(d, Path(tempfile.mkdtemp()))           # the copy is only for checking
        dest, src = out or path.parent / "mesh" / f"check-{path.stem}", None
    run.run()
    if src:
        for s in cc.unsourced(src.read_text(encoding="utf-8")):
            run.add("unchecked", "source", "model", f"{s} has no source: use d.dim()")
        old = dest / "report.json"
        for s in cc.dropped(d, json.loads(old.read_text(encoding="utf-8")) if old.exists() else {}):
            run.add("warn", "dropped", "model", f"{s}: was declared in the last check and isn't now")
    dest.mkdir(parents=True, exist_ok=True)
    pics = images(d, run, dest)
    rep = cc.write_report(dest, src, d, run, pics)
    show(rep, every)
    for p in pics:
        print(p)
    return 0 if rep["status"] == "pass" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file", type=Path)
    c.add_argument("--out", type=Path)
    c.add_argument("--all", action="store_true", help="also list every check that passed")
    s = sub.add_parser("section")
    s.add_argument("files", type=Path, nargs="+")
    for a in AXES:
        s.add_argument(f"--{a}", type=float)
    s.add_argument("--scan", action="append", default=[], help="u=N or v=N")
    s.add_argument("--out", type=Path)
    k = sub.add_parser("look")
    k.add_argument("file", type=Path)
    k.add_argument("--from", dest="view", action="append", default=[], help="camera direction x,y,z; repeat for more panels")
    for name in ("cut", "only", "at"):
        k.add_argument(f"--{name}")
    k.add_argument("--apart", action="store_true")
    k.add_argument("--zoom", type=float, help="mm across the picture")
    k.add_argument("--out", type=Path)
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        import cad_selftest
        return cad_selftest.main()
    if a.cmd == "look":
        return look(a.file.resolve(), a)
    if a.cmd == "check":
        return check(a.file.resolve(), a.out, a.all)
    named = {}
    for f in a.files:
        for n, t in triangles_of(f.resolve()).items():
            named[n if n not in named else f"{n}-{len(named)}"] = t
    for n, t in named.items():
        print(n, "from", np.round(t.min((0, 1)), 2).tolist(), "to", np.round(t.max((0, 1)), 2).tolist())
    cuts = [(x, getattr(a, x)) for x in AXES if getattr(a, x) is not None]
    if not cuts:
        sys.exit("give a plane: --x N, --y N or --z N")
    scans = [(s.split("=")[0], float(s.split("=")[1])) for s in a.scan]
    for axis, at in cuts:
        dest = a.out if a.out and len(cuts) == 1 else (a.out or a.files[0].resolve().parent / "mesh" / f"{a.files[0].stem}-{axis}{at:g}.png")
        if a.out and len(cuts) > 1:
            dest = a.out.with_stem(f"{a.out.stem}-{axis}{at:g}")
        got = section(named, axis, at, dest, scans)
        print(json.dumps({f"{axis}={at:g}": got}, indent=1) if got else f"{axis}={at:g}: the plane misses the model")
        if got:
            print(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
