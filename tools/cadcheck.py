"""Design + checks for our own models. A design script imports Design from here; cad.py runs it.

A design script (models/local-<name>/files/design.py):

    from build123d import *
    from cadcheck import Design, move

    d = Design("Pin joint", material="PETG")             # PLA / PETG: picks the fits and strength figures
    d.need("the pin stays in when the joint is shaken", "held:pin")       # what it must DO, and the check that proves it
    d.need("it can be pushed in by hand", "test print")                   # ... or how else it gets settled
    PIN  = d.dim("pin diameter", 5.0, "measured: calipers, 2026-12-20")
    GAP  = d.fit("slide", "upright", pin="real", size=PIN)   # gap per side from the table in knowledge/fits.md; shape="flat" if not round
    WALL = d.dim("wall", 2.4, "design choice")           # source "ASSUMED ..." is reported loudly

    block = Box(20, 20, 30) - Cylinder(PIN / 2 + GAP, 30)
    d.part("block", block)                               # modelled in its assembled position, mm
    d.part("pin", Cylinder(PIN / 2, 40), up=(1, 0, 0))   # up = model direction that points up when printed
    d.part("float", hull, voids=1)                       # a sealed hollow inside is a fault unless you say how many are meant
    d.standin("bolt", "bolt.step")                       # a real object: checked against, never exported

    d.size("block", (20, 20, 30))                        # bounding box
    d.line("block", (-50, 0, 0), (1, 0, 0), [7.2, 5.6, 7.2])   # solid, gap, solid, ... along a line
    d.expect("anything", value, target, tol)             # any other number worth pinning down
    d.clearance("pin", "block", 0.25, 0.35)              # smallest gap between two things, in place
    d.press("pin", "block", 0.05, 0.15)                  # deliberate overlap (depth), in place
    d.route("pin", [move(z=60)], gap=0.2)                # the way OUT (= the way in, reversed)
    d.held("pin", (1, 0, 0), within=0.5, bite=0.4)       # stopped within 0.5 mm by at least 0.4 mm of material
                                                         # (pinched=True: overlap already there at rest doesn't count as the stop)
    d.wont_turn("cell", (0, 1, 0), within=5, bite=0.4)   # turned either way, stopped within 5 degrees: round things spin when pushed
    d.route("door", [move(turn=100, about=(0, 9, 0))], leaves=False)   # only has to move (hinge, drawer), not come off
    d.arm("latch", "lid", root=(18, 0, 14), along=(0, 0, -1), push=(1, 0, 0), bend="route:lid", often=True)   # does snapping crack it?
    d.arm("hook", "bracket", root=(0, 0, 40), along=(1, 0, 0), push=(0, 0, -1), load=20)     # newtons at the tip: does it hold?
    d.skip("block", "base part")                         # no route/held needed, and why
    d.part("fit-test", block & Box(20, 20, 6), coupon=True)    # small test piece cut from the real part

route(flex=0.5) lets a snap deform: it may overlap up to 0.5 mm on the way. move(x,y,z, turn=deg, axis=, about=)
turns and slides together (bayonets, screws). A route starts in contact, so `gap` also proves the clearance all round.
arm: `root` is a point inside the arm where it leaves the body, `along` points to the tip, `push` is the way it bends. Its cross-section,
length and layer direction are measured from the exported part, with the walls and infill given in Design(walls=3, infill=15);
slicer.py refuses to slice it weaker than that. bend="route:lid" takes the bend the route check measured. A curved arm needs length=.
Write check targets as plain numbers from the requirement, not as the script's own variables: those agree with themselves.

Changing a download: body = load_mesh("thing.stl"), then body - Cylinder(3, 20), body + Box(...), body & ...,
body.moved(move(z=5)). The mesh goes on the left. Parts and stand-ins may also be plain file paths (STL/3MF/STEP).

Sculpted shapes: build123d is for exact, mechanical geometry; splines, lofts and big soft blends are slow or fail in it. Shape
those as meshes instead, then cut the exact features in: both kinds combine with + - & (mesh on the left).
    ball = mesh_of(Sphere(36)).warp(lambda p: p * (1 + 0.05 * np.cos(16 * np.arctan2(p[:, 1], p[:, 0])))[:, None])   # flutes
    blob = sculpt(lambda x, y, z: soft(4, 20 - math.hypot(x, y, z), 8 - math.hypot(x, y, z - 24)), (-22, -22, -22), (22, 22, 34))
warp moves every surface point (an (n,3) array) by a formula; mesh_of(shape, edge=1) sets how finely. sculpt takes a function that is
positive inside, in mm from the surface; soft(k, a, b, ...) joins such functions with a blend about k mm wide. Hollow it by making the
inside the same way, a wall thickness smaller, and subtracting. `cad.py look` shows the result in seconds.

Always checked, with nothing to declare: every boolean against a second geometry engine; kernel validity; body count; hollows sealed
inside with no way out; the exported STL read back by our own parser (closed, consistent, size and volume match the CAD solid); the slicer's
manifold verdict; bed size; walls and gaps too thin to print; how much support the chosen `up` needs;
undeclared overlaps; which ways each thing is still free to move; numbers with no source; checks dropped since the last run.
Every measurement is taken from the exported file, not from the CAD model or the script's own numbers.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import mesh as meshtool  # noqa: E402

EXPORT_TOL = 0.01        # mm, chord error of exported curves
EPS_VOL = 0.02           # mm3 of overlap that counts as touching, not colliding
LINE = 0.42              # extrusion width, 0.4 mm nozzle
THIN = 0.8               # two lines side by side; thinner prints as one line or with a gap inside
LAYER = 0.2              # mm, the usual layer height; slicer.py refuses thicker layers if a thin floor needs these
LYING = math.cos(math.radians(30))   # flatter than 30 degrees: laid as layers, so judged by layers. At 30, two layers are still two lines wide
FUSE_GAP = 0.2           # own-part gaps narrower than this tend to print fused
STEP = 0.1               # smallest step along a route
MAX_STEPS = 600          # per leg, for long screw motions; the result says when this made the steps coarser
# Printed specimens, 100 % infill, Prusament datasheets (PLA v1.1 2022-07, PETG v1.1 2022-02): tensile yield MPa, modulus MPa,
# elongation at yield, strength between layers MPa. Other brands differ; treat as a guide.
MATERIALS = {"PLA": (51, 2300, 0.029, 17), "PETG": (47, 1500, 0.051, 18)}
SAFETY = 3               # on steady loads: creep, infill, flaws
SLICER = meshtool.SLICER
CHECKS = ("boolean", "valid", "bodies", "void", "closed", "export-size", "export-volume", "export-accuracy", "slicer", "bed", "wall", "gap",
          "support", "size", "line", "expect", "overlap", "clearance", "press", "route", "held", "arm", "need", "source", "dropped")


def move(x=0.0, y=0.0, z=0.0, turn=0.0, axis=(0, 0, 1), about=(0, 0, 0)) -> dict:
    """One leg of a route: slide by (x,y,z) while turning `turn` degrees about `axis` through `about`."""
    return {"d": (x, y, z), "turn": turn, "axis": axis, "about": about}


# ---------- fits we know, from knowledge/fits.md ----------

FITS = Path(__file__).resolve().parent.parent / "knowledge" / "fits.md"
TAG_RANK = {"verified": 0, "tried-once": 1, "practice": 2, "unverified": 3}


def fit_table(path: Path | None = None) -> list[dict]:
    """Rows of the gap table in fits.md, one dict per row with the table's headings as keys."""
    rows, cols = [], None
    for line in (path or FITS).read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0].lower() == "material":
            cols = [c.lower() for c in cells]
        elif cols and not set(cells[0]) <= set("-: "):
            r = dict(zip(cols, cells))
            r["gap"] = float(r["gap"])
            rows.append(r)
    return rows


def lookup_fit(rows, material, kind, hole, brand="", pin="printed") -> dict | None:
    """The most specific row: this brand, then this material, then any; this hole direction, then any; this kind of
    pin (printed / real), then any; best evidence."""
    want = [f"{material} {brand}".strip().upper(), material.upper(), "ANY"]
    hits = [r for r in rows if r["fit"] == kind and r["material"].upper() in want and r["hole"] in (hole, "any")
            and r.get("pin", "any") in (pin, "any")]
    return min(hits, key=lambda r: (want.index(r["material"].upper()), r["hole"] == "any", r.get("pin", "any") == "any",
                                    TAG_RANK.get(r["tag"], 9)), default=None)


# ---------- mesh basics (ours, so exports aren't judged by the code that wrote them) ----------

def read_triangles(path: Path) -> np.ndarray:
    """(n,3,3) triangles from an STL or 3MF."""
    if path.suffix.lower() == ".stl":
        b = path.read_bytes()
        if len(b) >= 84 and len(b) == 84 + 50 * struct.unpack("<I", b[80:84])[0]:
            rec = np.frombuffer(b, dtype=np.dtype([("f", "<f4", 12), ("a", "<u2")]), offset=84)
            return rec["f"][:, 3:].reshape(-1, 3, 3).astype(float)
    return np.array(meshtool.load(path), dtype=float).reshape(-1, 3, 3)


def weld(tris: np.ndarray):
    """Shared vertices and faces, joining only identical (float32) points."""
    v, inv = np.unique(np.round(tris.reshape(-1, 3), 5).astype(np.float32), axis=0, return_inverse=True)
    return v.astype(float), inv.reshape(-1, 3)


def mesh_facts(tris: np.ndarray) -> dict:
    v, f = weld(tris)
    good = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    degenerate = int((~good).sum())
    f = f[good]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    n = len(v)
    key, back = e[:, 0] * n + e[:, 1], e[:, 1] * n + e[:, 0]
    ku, kc = np.unique(key, return_counts=True)
    bu, bc = np.unique(back, return_counts=True)
    both = np.union1d(ku, bu)                                  # closed: every edge is used equally in both directions
    fwd, rev = np.zeros(len(both), int), np.zeros(len(both), int)
    fwd[np.searchsorted(both, ku)], rev[np.searchsorted(both, bu)] = kc, bc
    open_edges = int(np.maximum(fwd - rev, 0).sum())
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    # shells: faces joined across edges that exactly two of them share. Boxes that only share a corner or an edge stay
    # apart, so `unite` can merge their overlap
    face = np.tile(np.arange(len(f)), 3)
    _, cnt = np.unique(np.minimum(key, back), return_counts=True)
    order = np.argsort(np.minimum(key, back), kind="stable")
    at = np.cumsum(cnt) - cnt
    two = cnt == 2
    a, b = face[order[at[two]]], face[order[at[two] + 1]]
    g = coo_matrix((np.ones(len(a)), (a, b)), shape=(len(f), len(f)))
    shells, lab = connected_components(g, directed=False)
    part_of = np.full(len(tris), -1)
    part_of[good] = lab
    t = tris
    each = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6
    vol = float(each.sum())
    by_shell = np.bincount(lab, weights=each[good], minlength=shells)          # negative: faces inward, so a hollow
    return {"facets": len(tris), "degenerate": degenerate, "open_edges": open_edges,
            "repeated_edges": int((kc > 1).sum()), "shells": int(shells), "volume": vol, "shell_volumes": by_shell, "shell_of": part_of,
            "lo": tris.min((0, 1)), "hi": tris.max((0, 1))}


def ray_spans(tris: np.ndarray, origin, direction) -> list[tuple[float, float]]:
    """[(enter, exit)] distances where the line is inside material. Overlapping shells merge."""
    o, d = np.asarray(origin, float), np.asarray(direction, float)
    d = d / np.linalg.norm(d)
    a, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    area = np.linalg.norm(np.cross(e1, e2), axis=1)
    ok = np.abs(det) > 1e-7 * np.maximum(area, 1e-12)
    a, e1, e2, p, det = a[ok], e1[ok], e2[ok], p[ok], det[ok]
    s = o - a
    u = np.einsum("ij,ij->i", s, p) / det
    q = np.cross(s, e1)
    w = np.einsum("j,ij->i", d, q) / det
    hit = (u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6)
    t = np.einsum("ij,ij->i", e2, q)[hit] / det[hit]
    sign = np.sign(det[hit])                      # >0: entering (normal faces the ray)
    out, depth, start, last = [], 0, 0.0, {}
    for tt, sg in sorted(zip(t, -sign)):          # entering first at equal distance
        sg = -sg
        if abs(last.get(sg, -1e9) - tt) < 1e-4:   # a line through a shared edge hits both triangles
            continue
        last[sg] = tt
        if sg > 0:
            if depth == 0:
                start = tt
            depth += 1
        else:
            depth -= 1
            if depth == 0 and tt - start > 1e-4:
                if out and start - out[-1][1] < 1e-4:
                    out[-1] = (out[-1][0], tt)
                else:
                    out.append((start, tt))
    return [(float(a), float(b)) for a, b in out]


def alternating(spans) -> list[float]:
    """solid, gap, solid, ... lengths."""
    out = []
    for i, (a, b) in enumerate(spans):
        if i:
            out.append(a - spans[i - 1][1])
        out.append(b - a)
    return [round(float(x), 3) for x in out]


def manifold_of(tris):
    import manifold3d as m
    v, f = weld(tris)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    try:
        man = m.Manifold(m.Mesh(v.astype(np.float32), f.astype(np.uint32)))
        return man if man.status() == m.Error.NoError and not man.is_empty() else None
    except m.ManifoldError:
        return None


def unite(tris: np.ndarray, shell_of: np.ndarray):
    """Overlapping shells (common in downloads; slicers merge them) as one clean mesh, or None if that isn't possible."""
    import manifold3d as m
    shells = [manifold_of(tris[shell_of == i]) for i in range(shell_of.max() + 1)]
    if any(s is None or s.volume() <= 0 for s in shells):      # broken, or an inner void
        return None
    u = m.Manifold.batch_boolean(shells, m.OpType.Add).to_mesh()
    return np.asarray(u.vert_properties)[:, :3].astype(float)[np.asarray(u.tri_verts)]


class MeshBody:
    """A downloaded mesh that can be cut and added to (build123d can't do that on meshes)."""

    def __init__(self, man):
        self.man = man

    @staticmethod
    def _of(other):
        if isinstance(other, MeshBody):
            return other.man
        man = None
        for s in other.solids():
            one = manifold_of(shape_triangles(s, EXPORT_TOL))
            if one is None:
                raise ValueError("that shape doesn't mesh into a clean solid")
            man = one if man is None else man + one
        if man is None:
            raise ValueError("that shape has no solid in it")
        return man

    def __add__(self, o): return MeshBody(self.man + self._of(o))
    def __sub__(self, o): return MeshBody(self.man - self._of(o))
    def __and__(self, o): return MeshBody(self.man ^ self._of(o))
    def warp(self, fn): return MeshBody(self.man.warp_batch(lambda v: np.asarray(fn(np.asarray(v, float)), float)))
    def moved(self, *legs): return MeshBody(self.man.transform(Runner.pose(legs, len(legs))[:3]))
    def triangles(self):
        m = self.man.simplify(0.005).to_mesh64()            # cuts leave slivers that collapse in an STL, and the slicer objects
        return np.asarray(m.vert_properties)[:, :3][np.asarray(m.tri_verts)]


def mesh_of(shape, edge=1.0) -> MeshBody:
    """An exact shape as a mesh with no triangle side longer than `edge` mm, ready for warp()."""
    return MeshBody(MeshBody._of(shape).refine_to_length(edge))


def sculpt(inside, lo, hi, edge=0.8) -> MeshBody:
    """The solid where inside(x, y, z) > 0 within the box lo..hi. `inside` should be roughly the distance to the surface, mm."""
    import manifold3d as m
    man = m.Manifold.level_set(inside, (*map(float, lo), *map(float, hi)), edge, 0.0, 0.005)
    if man.is_empty():
        raise ValueError("sculpt: the function is nowhere positive inside that box")
    return MeshBody(man)


def soft(k, *d) -> float:
    """Union of sculpt functions with a rounded join about k mm wide."""
    top = max(d)
    return top + k / 4 * math.log(sum(math.exp(4 * (x - top) / k) for x in d))


def load_mesh(path) -> MeshBody:
    tris = read_triangles(Path(path))
    f = mesh_facts(tris)
    man = manifold_of(tris) if f["shells"] == 1 else None
    if man is None:
        one = unite(tris, f["shell_of"])
        man = None if one is None else manifold_of(one)
    if man is None or man.volume() <= 0:
        raise ValueError(f"{path} isn't a clean solid ({f['open_edges']} open edges, {f['shells']} shells); repair it in the slicer first")
    return MeshBody(man)


def thickness(tris: np.ndarray, inward: bool):
    """(distances, areas, points, flatness): wall thickness (inward) or gap to the part itself (outward), sampled at every
    facet's centre plus ~20,000 points spread by area. Only roughly parallel faces count, so blunt wedges
    don't. Flatness is 1 for a level face, 0 for an upright one."""
    import trimesh
    tm = trimesh.Trimesh(*weld(tris), process=False)
    tm.update_faces(tm.nondegenerate_faces())
    pts, fid = trimesh.sample.sample_surface(tm, 20000, seed=1)
    weight = np.full(len(pts), tm.area / len(pts))
    pts = np.concatenate([pts, tm.triangles_center])
    fid = np.concatenate([fid, np.arange(len(tm.faces))])
    weight = np.concatenate([weight, np.zeros(len(tm.faces))])
    n = tm.face_normals[fid]
    d = -n if inward else n
    loc, ray, tri = tm.ray.intersects_location(pts + d * 1e-3, d, multiple_hits=False)
    along = np.einsum("ij,ij->i", tm.face_normals[tri], d[ray])
    ok = along > 0.8 if inward else along < -0.8
    dist = np.linalg.norm(loc - pts[ray], axis=1)
    return dist[ok], weight[ray][ok], pts[ray][ok], np.abs(n[ray][ok][:, 2])


# ---------- every boolean, checked against a second engine ----------

class BooleanAudit:
    """Wraps build123d's one boolean entry point. OCCT can drop a body and still call the result valid, so each
    3D boolean is redone with Manifold on meshes of the same inputs and the volumes compared."""
    TOL = 0.02
    COARSE = 0.05            # for big sculpted surfaces, which take minutes to mesh finely

    def __init__(self):
        self.count, self.bad, self.undecided, self.seen = 0, [], 0, {}

    def install(self):
        from build123d.topology import Shape
        self._orig = Shape._bool_op
        audit = self

        def wrapped(shape, args, tools, operation):
            args, tools = list(args), list(tools)
            result = audit._orig(shape, args, tools, operation)
            audit.compare(args, tools, operation, result)
            return result
        Shape._bool_op = wrapped

    def remove(self):
        from build123d.topology import Shape
        Shape._bool_op = self._orig
        self.seen = {}

    def _mesh(self, solid, tol):
        """Each shape comes back as the input of the next boolean, so mesh it once."""
        for s, t, man in self.seen.get(hash(solid.wrapped), ()):
            if t == tol and s.wrapped.IsSame(solid.wrapped):
                return man
        man = manifold_of(shape_triangles(solid, tol))
        self.seen.setdefault(hash(solid.wrapped), []).append((solid, tol, man))
        return man

    def _solids(self, shapes):
        return [s for sh in shapes if sh is not None and getattr(sh, "_wrapped", None) is not None for s in sh.solids()]

    def _union(self, solids, tol):
        import manifold3d as m
        ms = [self._mesh(s, tol) for s in solids]
        if any(x is None for x in ms):
            return None
        return m.Manifold.batch_boolean(ms, m.OpType.Add)

    def compare(self, args, tools, operation, result):
        kind = type(operation).__name__.rsplit("_", 1)[-1]
        if kind not in ("Fuse", "Cut", "Common"):
            return
        a, b = self._solids(args), self._solids(tools)
        if not a or not b:
            return
        self.count += 1
        tol = self.COARSE if any(sculpted(s) for s in a + b) else self.TOL
        A, B = self._union(a, tol), self._union(b, tol)
        if A is None or B is None:
            self.undecided += 1
            return
        M = {"Fuse": lambda: A + B, "Cut": lambda: A - B, "Common": lambda: A ^ B}[kind]()
        want = M.volume()
        got = sum(s.volume for s in self._solids([result]))
        curved = sum(f.area for s in a + b for f in s.faces() if f.geom_type.name != "PLANE")
        allow = tol * curved + 1e-4 * max(A.volume(), B.volume()) + 0.02
        off = abs(got - want) > allow
        stray = 0.0 if off or allow < 0.5 else self.stray(M, self._union(self._solids([result]), tol), 10 * tol)
        if off or stray > 10 * tol:
            where = next((f"{Path(fr.filename).name}:{fr.lineno}" for fr in reversed(__import__("traceback").extract_stack())
                          if "cadcheck" not in fr.filename and "site-packages" not in fr.filename), "?")
            self.bad.append(f"{where} {kind.lower()}: {got:.1f} mm3, second engine says {want:.1f} (allowed +/-{allow:.1f})"
                            + (f"; shapes differ by {stray:.1f} mm" if stray else ""))

    @staticmethod
    def stray(M, R, enough=0.0) -> float:
        """Furthest the two results differ, mm. On big curved parts the volume allowance alone would hide a lost boss.
        Distances to a dense sample come first; they can only be too long, so just those over `enough` are worked out exactly."""
        import trimesh
        from scipy.spatial import cKDTree
        worst = 0.0
        for X, Y in ((M, R), (R, M)) if R is not None else ():
            D = X - Y
            if D.volume() < 0.02:
                continue
            y = Y.to_mesh()
            tm = trimesh.Trimesh(np.asarray(y.vert_properties)[:, :3], np.asarray(y.tri_verts), process=False)
            v = np.unique(np.round(np.asarray(D.to_mesh().vert_properties)[:, :3], 2), axis=0)
            near = cKDTree(trimesh.sample.sample_surface(tm, int(min(100000, 1000 + 15 * tm.area)), seed=1)[0]).query(v)[0]
            far = [i for i in np.argsort(-near)[:300] if near[i] > enough]
            if far:
                worst = max(worst, float(trimesh.proximity.closest_point(tm, v[far])[1].max()))
        return worst


def sculpted(shape) -> bool:
    """Has a big free-form surface: slow to mesh, and nothing a fit depends on to the last hundredth."""
    return sum(f.area for f in shape.faces() if f.geom_type.name not in ("PLANE", "CYLINDER", "CONE", "SPHERE", "TORUS")) > 1500


def lighter(tris: np.ndarray, off=0.002, above=20000) -> np.ndarray:
    """The same surface to within `off` mm with far fewer facets; small or unclean meshes come back as they are."""
    man = manifold_of(tris) if len(tris) > above else None
    if man is None:
        return tris
    m = man.simplify(off).to_mesh64()
    return np.asarray(m.vert_properties)[:, :3][np.asarray(m.tri_verts)]


def face_meshes(shape, tol) -> list[tuple]:
    """[(face, triangles)] with a chord error of about `tol` mm. build123d's export_stl and tessellate treat the
    tolerance as relative to edge length and reuse any coarser mesh already on the shape, so round holes come out
    undersized. Spheres follow only the angle setting, so it is derived from their radius. `deviation` checks the result."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_Orientation
    from OCP.TopLoc import TopLoc_Location
    faces = list(shape.faces())
    angle = min([0.2] + [2 * math.acos(1 - min(1.0, tol / f.radius)) for f in faces if f.geom_type.name == "SPHERE" and f.radius])
    BRepTools.Clean_s(shape.wrapped)
    BRepMesh_IncrementalMesh(shape.wrapped, tol, False, max(angle, 0.01), True)
    out = []
    for f in faces:
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f.wrapped, loc)
        if tri is None:
            continue
        T = loc.Transformation()
        v = np.array([(q.X(), q.Y(), q.Z()) for q in (tri.Node(i).Transformed(T) for i in range(1, tri.NbNodes() + 1))])
        idx = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
        if f.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED:
            idx = idx[:, ::-1]
        out.append((f, v[idx]))
    return out


def shape_triangles(shape, tol) -> np.ndarray:
    parts = [t for _, t in face_meshes(shape, tol)]
    return np.concatenate(parts) if parts else np.zeros((0, 3, 3))


def deviation(meshes, per_face=25) -> float:
    """Largest distance (mm) from the middle of a facet to the exact CAD surface, over the biggest facets of each curved face."""
    from build123d import Vertex
    worst = 0.0
    for f, t in meshes:
        if f.geom_type.name == "PLANE" or not len(t):
            continue
        area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
        for c in t[np.argsort(-area)[:per_face]].mean(1):
            worst = max(worst, f.distance_to(Vertex(*c)))
    return worst


# ---------- the design ----------

class Design:
    current: "Design | None" = None

    def __init__(self, title: str, material: str | None = None, brand: str = "", walls: int = 3, infill: float = 15):
        if material and material.upper() not in MATERIALS:
            raise ValueError(f"no strength figures for {material!r}; have {', '.join(MATERIALS)}")
        self.title, self.material, self.brand, self.fits = title, (material or "").upper(), brand, []
        self.walls, self.infill = walls, infill          # what the strength sums assume; the slicing gate holds us to it
        self.dims, self.items, self.asks, self.needs = [], {}, [], []
        self.skips, self.sections = {}, []
        Design.current = self

    # what it is
    def dim(self, name, value, source):
        if not str(source).strip():
            raise ValueError(f"dim {name!r} needs a source: measured / a spec / a knowledge claim / design choice / ASSUMED")
        self.dims.append({"name": name, "value": value, "source": source,
                          "assumed": str(source).strip().upper().startswith("ASSUM")})
        return value

    def fit(self, kind, hole="upright", pin="printed", size=None, shape="round"):
        """Gap per side (mm) for a press / snug / slide / loose / print-in-place fit, from knowledge/fits.md.
        hole: "upright" (axis vertical as printed) or "sideways". pin: "printed" (both parts printed) or "real"
        (a measured real object in a printed hole; printed pins come out smaller). size: mm across. shape: "round" or "flat".
        Recorded as a dim with its evidence; ASSUMED unless a print of yours tested this shape between half and twice this size."""
        if not self.material:
            raise ValueError("fit needs Design(..., material=)")
        r = lookup_fit(fit_table(), self.material, kind, hole, self.brand, pin)
        if r is None:
            raise ValueError(f"knowledge/fits.md has no {kind!r} row for {self.material} or any material")
        self.fits.append({"material": self.material, "brand": self.brand, "kind": kind, "hole": hole, "pin": pin,
                          "gap": r["gap"]})
        generic = r["material"].upper() == "ANY" or r["hole"] == "any" or r.get("pin", "any") == "any"
        across, _, like = r.get("tested", "").partition(" ")
        near = across.replace(".", "").isdigit() and size and 0.5 <= size / float(across) <= 2 and shape == like
        if not generic and not near:
            generic = True
            r = {**r, "evidence": r["evidence"] + f"; tested only at {r.get('tested') or 'an unknown size'}, used here for {size or 'an unstated size'} {shape}"}
        return self.dim(f"{kind} gap per side, {hole} hole, {pin} pin", r["gap"], ("ASSUMED from " if generic else "") +
                        f"knowledge/fits.md: {r['material']}, {r['hole']} holes, {r.get('pin', 'any')} pins, [{r['tag']}] {r['evidence']}")

    def _add(self, name, shape, **kw):
        if name.lower() in map(str.lower, self.items):         # they'd be the same file on Windows
            raise ValueError(f"two things named {name!r}")
        if not re.fullmatch(r"[\w.-]+", name):
            raise ValueError(f"name {name!r}: letters, digits, - _ . only (it becomes a file name)")
        self.items[name] = {"shape": shape, **kw}

    def part(self, name, shape, up=(0, 0, 1), bodies=1, voids=0, min_wall=THIN, min_gap=FUSE_GAP, coupon=False):
        self._add(name, shape, role="coupon" if coupon else "part", up=up, bodies=bodies, voids=voids, min_wall=min_wall, min_gap=min_gap)

    def standin(self, name, shape):
        self._add(name, shape, role="standin")

    # what must be true
    def need(self, text, how):
        """What the thing must do, in plain words, and what settles it: "check:thing" (a declared check) or who/what will."""
        self.needs.append((text, how))
    def size(self, part, xyz, tol=0.05): self._ask("size", part, xyz=tuple(xyz), tol=tol)
    def line(self, part, start, direction, lengths, tol=0.05):
        self._ask("line", part, start=tuple(start), direction=tuple(direction), lengths=list(lengths), tol=tol)
    def expect(self, label, value, target, tol=0.01): self.asks.append(
        {"check": "expect", "what": label, "value": float(value), "target": float(target), "tol": tol})
    def clearance(self, a, b, least, most=None): self._ask("clearance", a, b, least=least, most=most)
    def press(self, a, b, least, most): self._ask("press", a, b, least=least, most=most)
    def route(self, part, out, gap=0.0, flex=0.0, past=None, leaves=True):
        if gap and flex:
            raise ValueError("route: give gap or flex, not both (something that bends on the way out has no clearance there)")
        self._ask("route", part, out=list(out), gap=gap, flex=flex, past=past, leaves=leaves)
    def arm(self, label, part, root, along, push, bend=None, load=None, often=False, length=None):
        if (bend is None) == (load is None):
            raise ValueError("arm: give bend (mm, or 'route:part') or load (N)")
        if not self.material:
            raise ValueError("arm needs Design(..., material=)")
        a, p = (np.array(v, float) / np.linalg.norm(v) for v in (along, push))
        if abs(a @ p) > 0.05:
            raise ValueError("arm: push must be square to along")
        self._known(part)
        self.asks.append({"check": "arm", "what": label, "a": part, "root": np.array(root, float), "along": a, "push": p,
                          "bend": bend, "load": load, "often": often, "length": length})
    def held(self, part, toward, within=0.5, bite=0.4, by=None, pinched=False):
        self._ask("held", part, toward=tuple(toward), within=within, bite=bite, past=by, pinched=pinched)
    def wont_turn(self, part, axis, about=(0, 0, 0), within=5.0, bite=0.4, by=None):
        for sign in (1, -1):
            self._ask("held", part, turn=tuple(sign * v for v in axis), about=tuple(about), within=within, bite=bite, past=by)
    def skip(self, part, reason):
        self._known(part)
        self.skips[part] = reason
    def section(self, axis, at): self.sections.append((axis, at))

    def _known(self, *names):
        for n in names:
            if n not in self.items:
                raise ValueError(f"nothing named {n!r}; have {', '.join(self.items)}")

    def _ask(self, check, a, b=None, **kw):
        self._known(a, *([b] if b else []), *(kw.get("past") or []))
        self.asks.append({"check": check, "what": f"{a} / {b}" if b else a, "a": a, "b": b, **kw})


class Runner:
    """Exports a Design and runs everything. Results: ok / fail / warn / unchecked."""

    def __init__(self, design: Design, out: Path, audit: BooleanAudit | None = None, slicer=True):
        self.d, self.out, self.audit, self.use_slicer = design, out, audit, slicer
        self.results, self.files = [], {}
        self.tris, self.man = {}, {}           # assembled position, from the exported files
        self.flexed = {}                       # what each flex route needed, mm
        self.floors = []                       # thinnest floor or roof of each part that has a thin one, mm

    def add(self, level, check, what, text):
        self.results.append({"level": level, "check": check, "what": what, "text": text})

    def judge(self, ok, check, what, text):
        self.add("ok" if ok else "fail", check, what, text)

    # ----- exports and automatic checks
    def run(self):
        self.out.mkdir(parents=True, exist_ok=True)
        if self.audit:
            for b in self.audit.bad:
                self.add("fail", "boolean", "model", b)
            if not self.audit.bad and self.audit.count:
                self.add("ok", "boolean", "model", f"{self.audit.count - self.audit.undecided} booleans agree with the second engine")
            if self.audit.undecided:
                self.add("unchecked", "boolean", "model", f"{self.audit.undecided} booleans the second engine could not redo")
        if not any(i["role"] == "part" for i in self.d.items.values()):
            self.add("fail", "bodies", "model", "the script declares no part")
        for name, it in self.d.items.items():
            self.load_item(name, it)
        for name in self.d.items:
            self.man[name] = manifold_of(self.tris[name]) if len(self.tris[name]) else None
            if self.man[name] and self.man[name].num_tri() > 20000:
                self.man[name] = self.man[name].simplify(0.005)       # for the fit checks: hundreds of positions
            if self.man[name] is None:
                self.add("unchecked", "overlap", name, "mesh is not a clean solid, so no fit check can use it")
        self.declared()
        self.pairs()
        self.coverage()
        self.needs()
        return self.results

    def load_item(self, name, it):
        shape = it["shape"]
        brep = not isinstance(shape, (str, Path, MeshBody))
        if isinstance(shape, MeshBody):
            tris = shape.triangles()
        elif not brep:
            p = Path(shape)
            if p.suffix.lower() in (".step", ".stp"):
                from build123d import import_step
                shape, brep = import_step(str(p)), True
            else:
                tris = read_triangles(p)
        if it["role"] == "standin":
            self.tris[name] = shape_triangles(shape, EXPORT_TOL) if brep else tris
            return
        R = np.array(meshtool.rotation_to_up(it["up"]), float)
        if brep:
            solids = shape.solids()
            self.judge(bool(solids) and all(s.is_valid for s in solids), "valid", name, "kernel validity")
            self.judge(len(solids) == it["bodies"], "bodies", name, f"{len(solids)} solid(s), expected {it['bodies']}")
            if not solids:
                self.tris[name] = np.zeros((0, 3, 3))
                return
            from build123d import Compound, export_step
            whole = solids[0] if len(solids) == 1 else Compound(solids)
            tol = 2 * EXPORT_TOL if sculpted(whole) else EXPORT_TOL
            meshes = face_meshes(whole, tol)
            tris = lighter(np.concatenate([t for _, t in meshes]))
            off = deviation(meshes)
            self.judge(off <= 3 * tol, "export-accuracy", name, f"facets within {off:.3f} mm of the CAD surface")
            export_step(whole, str(self.out / f"{name}.step"))
        placed = tris @ R.T
        shift = -np.array([*(placed.min((0, 1)) + placed.max((0, 1)))[:2] / 2, placed[..., 2].min()])
        stl = self.out / f"{name}.stl"
        meshtool.write_stl([tuple(t) for t in (placed + shift).reshape(-1, 9)], stl)
        self.files[name] = stl
        back = read_triangles(stl)                              # from here on, only the file counts
        self.tris[name] = (back - shift) @ R
        f = mesh_facts(back)
        self.judge(f["open_edges"] == 0 and (f["repeated_edges"] == 0 or not brep), "closed", name,
                   f"{f['facets']} facets, {f['open_edges']} open edges, {f['repeated_edges']} repeated edges")
        voids = self.voids(name, it, f, back, shift, R)
        if brep:
            bb = whole.bounding_box()
            got = self.tris[name].max((0, 1)) - self.tris[name].min((0, 1))
            self.judge(np.allclose(got, tuple(bb.size), atol=0.03 + 2 * EXPORT_TOL), "export-size", name,
                       "file {} mm, CAD {} mm".format(*(" x ".join(f"{c:.2f}" for c in s) for s in (got, tuple(bb.size)))))
            vol = sum(s.volume for s in solids)
            allow = tol * whole.area + 0.02
            self.judge(vol > 0 and abs(f["volume"] - vol) <= allow, "export-volume", name,
                       f"file {f['volume']:.1f} mm3, CAD {vol:.1f} mm3")
        else:
            self.judge(f["volume"] > 0, "export-volume", name, f"{f['volume']:.1f} mm3")
            if f["shells"] - voids == it["bodies"]:
                self.add("ok", "bodies", name, f"{f['shells'] - voids} body(s), expected {it['bodies']}")
            else:
                one = unite(back, f["shell_of"])
                if one is None:
                    self.add("warn", "bodies", name, f"{f['shells']} separate shells in the mesh, expected {it['bodies']}; they could not be merged, "
                             "so wall and fit results may be wrong")
                else:
                    back, n = one, mesh_facts(one)["shells"]
                    self.tris[name] = (back - shift) @ R
                    self.add("ok" if n == it["bodies"] else "warn", "bodies", name,
                             f"{f['shells']} shells, {n} bodies once overlaps are merged, expected {it['bodies']}")
        size = f["hi"] - f["lo"]
        self.judge(bool((size <= meshtool.BED).all()), "bed", name, "as printed {:.1f} x {:.1f} x {:.1f} mm".format(*size))
        if size.max() < 3:
            self.add("warn", "bed", name, "under 3 mm across: units mix-up?")
        if self.use_slicer and SLICER.exists():
            r = subprocess.run([str(SLICER), "--info", str(stl.resolve())], capture_output=True, text=True, cwd=tempfile.gettempdir())
            info = dict(re.findall(r"(manifold|number_of_parts) = (\S+)", r.stdout))
            if info.get("manifold"):
                self.judge(info["manifold"] == "yes", "slicer", name, f"the slicer: manifold = {info['manifold']}")
            else:
                self.add("unchecked", "slicer", name, "the slicer gave no verdict")
        else:
            self.add("unchecked", "slicer", name, "slicer not run")
        self.thin(name, it, back, shift, R)
        self.support(name, back, R)

    def voids(self, name, it, f, tris, shift, R) -> int:
        """Hollows sealed inside: a shell that never opened. Every other check calls such a part sound."""
        if f["open_edges"] or f["volume"] <= 0:                 # already failing; a shell's sign means nothing here
            return 0
        inner = np.flatnonzero(f["shell_volumes"] < -EPS_VOL)
        text = f"{len(inner)} hollow(s) sealed inside, expected {it['voids']}"
        for i in inner[np.argsort(f["shell_volumes"][inner])][:3]:
            pts = (tris[f["shell_of"] == i].reshape(-1, 3) - shift) @ R
            text += "; {:.1f} mm3 around ({:.1f}, {:.1f}, {:.1f})".format(-f["shell_volumes"][i], *((pts.min(0) + pts.max(0)) / 2))
        # someone else's file has nobody to declare a hollow, so there it is only pointed out
        self.add("ok" if len(inner) == it["voids"] else "warn" if isinstance(it["shape"], (str, Path)) else "fail", "void", name, text)
        return len(inner)

    def support(self, name, placed, R):
        """Would the chosen print orientation need support, and would another need less?"""
        def look(t):
            t = t - np.array([0, 0, t[..., 2].min()])
            return meshtool.analyze([tuple(x) for x in t.reshape(-1, 9)])
        placed = lighter(placed, 0.05, 4000)                          # an estimate: no need for every facet
        a = look(placed)
        text = f"{a['bed_contact_mm2']} mm2 on the bed, {a['overhang_mm2']} mm2 of overhang, {a['support']['volume_cm3']} cm3 of support if enabled"
        if a["bed_contact_mm2"] >= 20 and a["support"]["volume_cm3"] < 0.5:
            self.add("ok", "support", name, text)
            return
        model = placed @ R
        best = min(((look(model @ np.array(meshtool.rotation_to_up(u), float).T), u) for u in
                    ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))),
                   key=lambda b: (b[0]["bed_contact_mm2"] < 20, b[0]["support"]["volume_cm3"]))
        if best[0]["support"]["volume_cm3"] < 0.7 * a["support"]["volume_cm3"] or a["bed_contact_mm2"] < 20 <= best[0]["bed_contact_mm2"]:
            text += f"; up={best[1]} would need {best[0]['support']['volume_cm3']} cm3 on {best[0]['bed_contact_mm2']} mm2"
        self.add("warn", "support", name, text)

    def thin(self, name, it, tris, shift, R):
        walls, gaps = thickness(tris, True), thickness(tris, False)
        thin_floor = (walls[3] > LYING) & (walls[0] < THIN - 0.01)          # floors and roofs: layers, not lines, decide
        kinds = [("wall", "wall", [x[~thin_floor] for x in walls], it["min_wall"], LINE, "one extrusion line"),
                 ("gap", "gap to itself", gaps, it["min_gap"], None, "")]
        if thin_floor.any():
            two = it["min_wall"] if it["min_wall"] > THIN else min(it["min_wall"], 2 * LAYER)
            kinds.insert(1, ("wall", "floor or roof", [x[thin_floor] for x in walls], two, LAYER, f"one {LAYER} mm layer"))
            self.floors.append(float(walls[0][thin_floor].min()))
        for check, word, (dist, area, pts, _), limit, hard, least in kinds:
            if not len(dist):
                self.add("ok", check, name, "none found")
                continue
            i = int(dist.argmin())
            at = "({:.1f}, {:.1f}, {:.1f})".format(*((pts[i] - shift) @ R))
            low = dist < limit - 0.01
            text = f"thinnest {word} found {dist[i]:.2f} mm at {at}"
            if low.any():
                text += f"; ~{area[low].sum():.0f} mm2 under {limit:.2f} mm"
            if hard and dist[i] < min(hard, limit) - 0.01:     # min_wall below one line = thin on purpose
                self.add("fail", check, name, f"{text}: thinner than {least}")
            else:
                self.add("warn" if low.any() else "ok", check, name, text)

    # ----- fit
    def overlap(self, A, B):
        """(volume, least depth, most depth) of the overlap, measured from each body's surface."""
        both = A ^ B
        vol = both.volume()
        if vol <= EPS_VOL:
            return vol, 0.0, 0.0
        import trimesh
        mesh = both.to_mesh()
        v, f = np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts)
        pts = np.concatenate([v, v[f].mean(1)])
        if len(pts) > 4000:
            pts = pts[np.random.default_rng(1).choice(len(pts), 4000, replace=False)]
        deep = []
        for m in (A, B):
            mm = m.to_mesh()
            tm = trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts), process=False)
            deep.append(float(trimesh.proximity.closest_point(tm, pts)[1].max()))
        return vol, min(deep), max(deep)

    @staticmethod
    def in_the_way(A, B, u):
        """Seen along the travel direction u, how wide is the overlap? That is how far something must give way
        sideways to pass: a snap's flex, a lip's bite. Doesn't depend on how thick the lip is."""
        return Runner.width_across(A ^ B, u)

    @staticmethod
    def width_across(both, u):
        import shapely
        if both.volume() <= EPS_VOL:
            return 0.0
        R = np.zeros((3, 4))
        R[:, :3] = meshtool.rotation_to_up(tuple(u))
        rings = [shapely.Polygon(p) for p in both.transform(R).project().to_polygons() if len(p) > 2]
        area = shapely.Polygon()
        for r in rings:                                        # outlines and holes: even-odd
            area = area.symmetric_difference(r.buffer(0))
        return max((2 * shapely.maximum_inscribed_circle(g, tolerance=0.005).length
                    for g in getattr(area, "geoms", [area]) if g.area > 1e-4), default=0.0)

    def gap(self, A, B, reach):
        if (A ^ B).volume() > EPS_VOL:
            return -self.overlap(A, B)[2]
        return A.min_gap(B, reach)

    def others(self, part, past):
        names = past or [n for n, i in self.d.items.items() if n != part and i["role"] != "coupon"]
        return {n: self.man[n] for n in names}

    @staticmethod
    def pose(legs, upto):
        """4x4 after `upto` legs (float; fractions are part-way) and the displacement bound function."""
        M = np.eye(4)
        for i, leg in enumerate(legs):
            t = min(1.0, max(0.0, upto - i))
            if t == 0:
                break
            ax = np.array(leg["axis"], float) / np.linalg.norm(leg["axis"])
            c, s = math.cos(math.radians(leg["turn"] * t)), math.sin(math.radians(leg["turn"] * t))
            K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
            L = np.eye(4)
            L[:3, :3] = np.eye(3) + s * K + (1 - c) * K @ K
            o = np.array(leg["about"], float)
            L[:3, 3] = o - L[:3, :3] @ o + np.array(leg["d"], float) * t
            M = L @ M
        return M

    def declared(self):
        for q in sorted(self.d.asks, key=lambda q: q["check"] == "arm"):       # arms last: they may use a route's result
            c = q["check"]
            need = [n for n in (q.get("a"), q.get("b")) if n]
            if c in ("clearance", "press", "route", "held", "arm"):
                need += list(self.others(q["a"], q.get("past")) if c in ("route", "held") else [])
                broken = [n for n in need if self.man[n] is None]
                if broken:
                    self.add("fail", c, q["what"], f"can't be checked: {', '.join(broken)} is not a clean solid")
                    continue
            elif need and not len(self.tris[need[0]]):
                self.add("fail", c, q["what"], "part is empty")
                continue
            getattr(self, "ask_" + c)(q)

    def ask_expect(self, q):
        self.judge(abs(q["value"] - q["target"]) <= q["tol"], "expect", q["what"],
                   f"{q['value']:.3f}, wanted {q['target']:.3f} +/- {q['tol']}")

    def ask_size(self, q):
        t = self.tris[q["a"]]
        got = t.max((0, 1)) - t.min((0, 1))
        self.judge(bool((np.abs(got - q["xyz"]) <= q["tol"]).all()), "size", q["a"],
                   "{:.2f} x {:.2f} x {:.2f}".format(*got) + ", wanted " + " x ".join(f"{c:g}" for c in q["xyz"]))

    def ask_line(self, q):
        got = alternating(ray_spans(self.tris[q["a"]], q["start"], q["direction"]))
        ok = len(got) == len(q["lengths"]) and all(abs(a - b) <= q["tol"] for a, b in zip(got, q["lengths"]))
        say = lambda xs: " / ".join(f"{x:.2f}" for x in xs) or "nothing"   # noqa: E731
        self.judge(ok, "line", q["a"], f"solid/gap/solid from {q['start']} along {q['direction']}: {say(got)}, wanted {say(q['lengths'])}")

    def ask_clearance(self, q):
        g = self.gap(self.man[q["a"]], self.man[q["b"]], max(q["least"], q["most"] or 0) + 5)
        ok = g >= q["least"] - 0.02 and (q["most"] is None or g <= q["most"] + 0.02)
        want = f"at least {q['least']}" if q["most"] is None else f"{q['least']} to {q['most']}"
        self.judge(ok, "clearance", q["what"], f"smallest gap {g:.2f} mm, wanted {want}" + (" (negative = overlap)" if g < 0 else ""))

    def ask_press(self, q):
        _, least, most = self.overlap(self.man[q["a"]], self.man[q["b"]])
        self.judge(q["least"] - 0.02 <= least and most <= q["most"] + 0.02, "press", q["what"],
                   f"overlap depth {least:.2f} to {most:.2f} mm, wanted {q['least']} to {q['most']}")

    def ask_route(self, q):
        A, others, legs = self.man[q["a"]], self.others(q["a"], q["past"]), q["out"]
        verts = np.concatenate([self.tris[q["a"]].reshape(-1, 3), np.ones((len(self.tris[q["a"]]) * 3, 1))], 1)
        travelled, steps, tight, worst, coarse = 0.0, 0, (1e9, 0, ""), (0.0, 0, ""), STEP
        for i, leg in enumerate(legs):
            M0 = self.pose(legs, i)
            ax = np.array(leg["axis"], float) / np.linalg.norm(leg["axis"])
            r = (verts @ M0.T)[:, :3] - np.array(leg["about"], float)
            radius = float(np.linalg.norm(r - np.outer(r @ ax, ax), axis=1).max()) if leg["turn"] else 0.0
            reach = float(np.linalg.norm(leg["d"])) + radius * math.radians(abs(leg["turn"]))   # no point moves further
            if reach == 0:
                continue
            at, least, look = 0.0, max(STEP, reach / MAX_STEPS), 1.0   # look: how far to search for a gap (wide searches are slow)
            coarse = max(coarse, least)
            while True:
                P = A.transform(self.pose(legs, i + at / reach)[:3].astype(float))
                need = min(q["gap"], travelled + at)            # starts in contact with what it rests on
                free = 1e9
                for n, B in others.items():
                    if not leg["turn"] and (P ^ B).volume() > EPS_VOL:
                        g = -max(self.in_the_way(P, B, leg["d"]), 0.001)
                    else:
                        g = self.gap(P, B, need + look)
                    if -g > worst[0]:
                        worst = (-g, travelled + at, n)
                    if g - need < tight[0]:
                        tight = (g - need, travelled + at, f"{n}, gap {max(g, 0):.2f} mm where {need:.2f} is wanted")
                    free = min(free, g - need)
                steps += 1
                look = min(10.0, max(0.3, 2 * free))
                if at >= reach:
                    break
                at = min(reach, at + max(least, free))          # can't hit anything nearer than the gap
            travelled += reach
        side = "" if not q["past"] else f", looking only at {', '.join(q['past'])}"
        side += f", sampled every {coarse:.1f} mm where parts touch" if coarse > STEP else ""
        if q["leaves"] and legs:
            end, u = A.transform(self.pose(legs, len(legs))[:3].astype(float)), np.array(legs[-1]["d"], float)
            axes = [*np.eye(3), *([u / np.linalg.norm(u)] if u.any() else [])]
            pts = np.asarray(end.to_mesh().vert_properties)[:, :3]
            for n, B in others.items():
                b = np.asarray(B.to_mesh().vert_properties)[:, :3]
                if not any((pts @ x).min() >= (b @ x).max() - 0.01 or (b @ x).min() >= (pts @ x).max() - 0.01 for x in axes):
                    self.add("fail", "route", q["a"], f"the route ends after {travelled:.0f} mm with it still inside or around {n}; "
                             "carry on until it's out, or say leaves=False")
                    return
        if q["flex"]:
            self.flexed[q["a"]] = worst[0]
            self.judge(worst[0] <= q["flex"] + 0.02, "route", q["a"],
                       f"comes out with {worst[0]:.2f} mm of flex (limit {q['flex']})" + (f", most at {worst[1]:.1f} mm against {worst[2]}" if worst[0] else "") + side)
        elif worst[0] > 0:
            self.add("fail", "route", q["a"], f"blocked by {worst[2]}: {worst[0]:.2f} mm in the way, {worst[1]:.1f} mm along")
        else:
            self.judge(tight[0] >= -0.02, "route", q["a"], f"clear all the way{' out' if q['leaves'] else ''} ({travelled:.0f} mm, {steps} positions{side})"
                       if tight[0] >= -0.02 else f"too tight {tight[1]:.1f} mm along: {tight[2]}")

    def ask_held_turning(self, q):
        """Turn it one way and see what new material comes in the way. Overlap that was there at rest (a pinch) is left out:
        a round thing keeps it all the way round, and it stops nothing."""
        A, others = self.man[q["a"]], self.others(q["a"], q["past"])
        axis, about = np.array(q["turn"], float) / np.linalg.norm(q["turn"]), np.array(q["about"], float)
        rest = {n: A ^ B for n, B in others.items()}
        stop, bite, by, deg = None, 0.0, "", 0.0
        while deg <= q["within"] + 20 and (stop is not None or deg <= q["within"] + 1e-6):
            P = A.transform(self.pose([move(turn=deg, axis=axis, about=about)], 1)[:3])
            for n, B in others.items():
                for new in ((P ^ B) - rest[n]).decompose():
                    if new.volume() <= EPS_VOL:
                        continue
                    lo, hi = np.array(new.bounding_box()).reshape(2, 3)
                    way = np.cross(axis, (lo + hi) / 2 - about)
                    if np.linalg.norm(way) < 1e-6:
                        continue
                    depth = self.width_across(new, way / np.linalg.norm(way))
                    if depth > 0.05 and stop is None:
                        stop, by = deg, n
                    bite = max(bite, depth)
            if bite >= q["bite"]:
                break
            deg += 0.5
        where = "turning about ({:g}, {:g}, {:g})".format(*q["turn"])
        if stop is None:
            self.add("fail", "held", q["a"], f"{where}: nothing stops it within {q['within']:g} degrees, it spins")
        else:
            self.judge(bite >= q["bite"] - 0.02, "held", q["a"],
                       f"{where} stops after {stop:.1f} degrees on {by}, {bite:.2f} mm of material in the way (wanted {q['bite']})")

    def ask_held(self, q):
        if "turn" in q:
            return self.ask_held_turning(q)
        A, others = self.man[q["a"]], self.others(q["a"], q["past"])
        u = np.array(q["toward"], float) / np.linalg.norm(q["toward"])
        rest = {n: A ^ B for n, B in others.items()} if q["pinched"] else {}
        pinch = {n: self.width_across(o, u) for n, o in rest.items()}      # the same pinch, slid along, is no stop either
        stop, bite, by = None, 0.0, ""
        s, far, flat = 0.0, q["within"] + max(2.0, 3 * q["bite"]), 0
        while s <= far + 1e-9 and flat < 3:                    # push past the stop until no more material comes in the way:
            P = A.translate(tuple(u * s))                      # a tiny bead must not borrow the bite of a wall behind it
            deepest = 0.0
            for n, B in others.items():
                depth = self.width_across((P ^ B) - rest[n], u) if rest else self.in_the_way(P, B, u)
                if rest and depth < pinch[n] + 0.05:
                    depth = 0.0
                if depth and stop is None:
                    stop, by = s, n
                deepest = max(deepest, depth)
            flat = flat + 1 if stop is not None and deepest < bite + 0.01 else 0
            bite = max(bite, deepest)
            s += STEP / 2 if stop is None else STEP
            if stop is None and s > q["within"] + 1e-6:
                break
        where = "({:g}, {:g}, {:g})".format(*q["toward"])
        if stop is None:
            self.add("fail", "held", q["a"], f"nothing stops it within {q['within']} mm toward {where}")
        else:
            self.judge(bite >= q["bite"] - 0.02, "held", q["a"],
                       f"toward {where} stops after {stop:.2f} mm on {by}, {bite:.2f} mm of material in the way (wanted {q['bite']})")

    def section_at(self, part, root, along, push, x):
        """(second moment mm4, half-thickness, thickness, width) of the arm's cross-section x mm out from root, as it will be
        printed: solid walls, sparse infill inside. None where the line leaves the material."""
        import shapely
        R = np.zeros((3, 4))
        R[:, :3] = np.cross(push, along), push, along
        s, y, z = R[:, :3] @ root
        area = shapely.Polygon()
        for r in self.man[part].transform(R).slice(z + x).to_polygons():
            if len(r) > 2:
                area = area.symmetric_difference(shapely.Polygon(r).buffer(0))
        here = next((g for g in getattr(area, "geoms", [area]) if g.distance(shapely.Point(s, y)) < 0.02), None)
        if here is None:
            return None

        def moment(g, about):                                  # integral of (y - about)^2 over the area
            total = 0.0
            for p in getattr(g, "geoms", [g]):
                for ring, sign in ((p.exterior, 1), *((h, -1) for h in p.interiors)):
                    c = np.array(ring.coords)
                    a, b = c[:-1], c[1:]
                    ya, yb = a[:, 1] - about, b[:, 1] - about
                    total += sign * abs(((a[:, 0] * yb - b[:, 0] * ya) * (ya * ya + ya * yb + yb * yb)).sum()) / 12
            return total
        mid, (x0, y0, x1, y1) = here.centroid.y, here.bounds
        inner = here.buffer(-LINE * self.d.walls)
        I = moment(here, mid) - (1 - min(1, self.d.infill / 100)) * (0 if inner.is_empty else moment(inner, mid))
        return I, max(y1 - mid, mid - y0), y1 - y0, x1 - x0

    def ask_arm(self, q):
        """Cantilever, from the exported shape: strain = 3 half-thickness bend / length^2; stress = moment x half-thickness / I at
        the worst place. Limits: the snap-fit guide's 70 % of yield strain once, 60 % of that often; yield / SAFETY for a load."""
        root, along, push = q["root"], q["along"], q["push"]
        ahead = [b - 500 for a, b in ray_spans(self.tris[q["a"]], root - 500 * along, along) if a - 0.01 <= 500 < b]
        if not ahead or self.section_at(q["a"], root, along, push, 0.05) is None:
            self.add("fail", "arm", q["what"], f"root {tuple(root.tolist())} is not inside {q['a']}")
            return
        L = q["length"] or ahead[0]
        places = [0.05] if q["length"] else np.linspace(0.05, 0.9 * L, 25)
        cuts = [(x, c) for x in places if (c := self.section_at(q["a"], root, along, push, x))]
        strong, E, stretch, between = MATERIALS[self.d.material]
        across = abs(along @ np.array(self.d.items[q["a"]]["up"], float) / np.linalg.norm(self.d.items[q["a"]]["up"])) > 0.5
        lie = ", layers pulled apart" if across else ""
        if q["bend"] is not None:
            bend = q["bend"]
            if isinstance(bend, str):
                bend = self.flexed.get(bend.partition(":")[2])
                if bend is None:
                    self.add("fail", "arm", q["what"], f"bend={q['bend']!r}: no route with flex has that name")
                    return
            near = [c for x, c in cuts if x <= L / 2 and (x >= L / 10 or q["length"])]
            half, thick = max((c[1], c[2]) for c in near)
            strain = 3 * half * bend / L ** 2
            limit = 0.7 * (between / E if across else stretch) * (0.6 if q["often"] else 1)
            self.reserve(strain / limit, q["what"], f"{L:.1f} mm long, {thick:.2f} thick: bending {bend:.2f} mm strains it {strain:.1%}, "
                         f"limit {limit:.1%} ({self.d.material}, {'opened often' if q['often'] else 'one use'}{lie})")
        else:
            stress, x, (I, _, thick, wide) = max(((q["load"] * (L - x) * c[1] / c[0], x, c) for x, c in cuts), key=lambda s: s[0])
            limit = (between if across else strong) / SAFETY
            self.reserve(stress / limit, q["what"], f"{L:.1f} mm long, weakest {x:.0f} mm out where it is {thick:.2f} x {wide:.2f}: {q['load']} N gives "
                         f"{stress:.1f} MPa, limit {limit:.1f} ({self.d.material}, {self.d.walls} walls, {self.d.infill:g} % infill, safety factor "
                         f"{SAFETY}{lie}); tip sags about {q['load'] * L ** 3 / (3 * E * I):.1f} mm")

    def reserve(self, used, what, text):
        """A design tuned until it just passes has nothing left for what the sums leave out."""
        self.add("fail" if used > 1 else "warn" if used > 0.8 else "ok", "arm", what,
                 text + (f": only {1 - used:.0%} in reserve, aim for 20 %" if 0.8 < used <= 1 else ""))

    def free_ways(self, name):
        """Directions (of the six axes) in which nothing stops it within 2 mm."""
        out = []
        for u in (*np.eye(3), *-np.eye(3)):
            if not any(self.in_the_way(self.man[name].translate(tuple(u * s)), B, u) >= 0.2
                       for s in (2.0, 1.0) for B in self.others(name, None).values() if B is not None):
                out.append(("+" if u.sum() > 0 else "-") + "xyz"[int(np.abs(u).argmax())])
        return out

    def needs(self):
        for text, how in self.d.needs:
            check, _, thing = how.partition(":")
            if check not in CHECKS:
                self.add("unchecked", "need", text, f"to be settled by: {how}")
                continue
            rows = [r for r in self.results if r["check"] == check and thing.strip() in (r["what"], r["what"].split(" / ")[0])]
            if not rows:
                self.add("fail", "need", text, f"points to {how}, which isn't a declared check")
            else:
                bad = [r for r in rows if r["level"] != "ok"]
                self.add("fail" if any(r["level"] == "fail" for r in bad) else "warn" if bad else "ok", "need", text, f"{how}: {(bad or rows)[0]['text']}")

    def pairs(self):
        names = [n for n, i in self.d.items.items() if i["role"] != "coupon" and self.man[n] is not None]
        said = {frozenset((q["a"], q["b"])) for q in self.d.asks if q.get("b")}
        clean = 0
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if frozenset((a, b)) in said:
                    continue
                vol, depth, _ = self.overlap(self.man[a], self.man[b])
                if vol > EPS_VOL:
                    self.add("fail", "overlap", f"{a} / {b}", f"undeclared overlap: {vol:.1f} mm3, {depth:.2f} mm deep")
                    continue
                clean += 1
                g = self.man[a].min_gap(self.man[b], 1.0)
                if 0.005 < g < 0.15:
                    self.add("warn", "overlap", f"{a} / {b}", f"only {g:.2f} mm apart and no clearance declared")
        if clean:
            self.add("ok", "overlap", "assembly", f"{clean} undeclared pair(s) don't overlap")

    def coverage(self):
        """What nobody asked about. A pass says nothing about these."""
        real = [n for n, i in self.d.items.items() if i["role"] == "part"]
        things = [n for n, i in self.d.items.items() if i["role"] != "coupon"]
        measured = {q.get("a") for q in self.d.asks if q["check"] in ("size", "line")}
        for n in real:
            if n not in measured:
                self.add("unchecked", "size", n, "no size or line check: nothing confirms its dimensions")
        if len(things) > 1:
            for n in things:
                if n in self.d.skips:
                    continue
                mine = [q for q in self.d.asks if q.get("a") == n]
                kinds = {q["check"] for q in mine if q.get("leaves", True)}
                if "route" not in kinds:
                    self.add("unchecked", "route", n, "no route: can it be put in and taken out?")
                if "press" in kinds or self.man[n] is None:
                    continue
                said = {("+" if sum(q["toward"]) > 0 else "-") + "xyz"[int(np.abs(q["toward"]).argmax())] for q in mine if "toward" in q}
                free = [w for w in self.free_ways(n) if w not in said]
                if free:
                    self.add("unchecked", "held", n, f"free to move toward {', '.join(free)}: nothing stops it within 2 mm")
                elif "held" not in kinds:
                    self.add("ok", "held", n, "can't move more than 2 mm along any axis")
        if not self.d.needs and self.audit:
            self.add("unchecked", "need", "model", "no d.need(): what must it do, and what proves it?")


def unsourced(code: str) -> list[str]:
    """Named numbers in a design script that skipped d.dim(), so nobody sees where they came from."""
    import ast
    out, tree = [], ast.parse(code)
    design = {t.id for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
              and getattr(n.value.func, "id", "") == "Design" for t in n.targets if isinstance(t, ast.Name)}
    asks = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and getattr(n.func.value, "id", "") in design and n.func.attr not in ("part", "standin")]
    reads = lambda t: [x.id for x in ast.walk(t) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)]   # noqa: E731
    total, checked = reads(tree), [i for a in asks for i in reads(a)]
    for n in tree.body:
        if isinstance(n, ast.Assign) and not any(isinstance(x, (ast.Name, ast.Call)) for x in ast.walk(n.value)) \
                and any(isinstance(x, ast.Constant) and type(x.value) in (int, float) for x in ast.walk(n.value)):
            names = [t.id for t in n.targets if isinstance(t, ast.Name)]
            if not any(i in checked and checked.count(i) == total.count(i) for i in names):     # only a check's target: fine
                out += [f"{ast.unparse(n)} (line {n.lineno})"]
    return out


def inputs_of(script: Path) -> dict:
    """{name: sha256} of the files a design script mentions, so a changed download or stand-in makes the check out of date."""
    names = re.findall(r"""["']([^"'\n]+\.(?:stl|3mf|step|stp|svg|dxf|brep|json|csv))["']""", script.read_text(encoding="utf-8"), re.I)
    return {n: sha(script.parent / n) for n in sorted(set(names)) if (script.parent / n).is_file()}


def dropped(design: Design, before: dict) -> list[str]:
    """Checks the last report had and this one doesn't: fixing a model by losing its check is an easy mistake."""
    now = {(q["check"], q["what"]) for q in design.asks} | {("need", t) for t, _ in design.needs}
    return [f"{c} {w}" for c, w in map(tuple, before.get("declared", [])) if (c, w) not in now]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_report(dest: Path, source: Path | None, design: Design, run: Runner, images) -> dict:
    levels = [r["level"] for r in run.results]
    rep = {"title": design.title, "status": "fail" if "fail" in levels else "pass",
           "counts": {k: levels.count(k) for k in ("ok", "fail", "warn", "unchecked")},
           "source": {"file": source.name, "sha256": sha(source)} if source else None,
           "inputs": inputs_of(source) if source else {},
           "material": design.material, "fits": design.fits,
           "strength": {"walls": design.walls, "infill": design.infill} if any(q["check"] == "arm" for q in design.asks) else None,
           "thin_floor": round(min(run.floors), 3) if getattr(run, "floors", None) else None,
           "declared": [[q["check"], q["what"]] for q in design.asks] + [["need", t] for t, _ in design.needs],
           "exports": {p.name: sha(p) for p in run.files.values()},
           "dims": design.dims, "skipped": design.skips, "results": run.results, "images": sorted({Path(i).name for i in images})}
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return rep
