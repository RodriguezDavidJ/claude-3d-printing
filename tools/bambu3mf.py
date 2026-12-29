"""Make a Bambu Studio / MakerWorld 3MF sliceable by our slicer's CLI, keeping the designer's setup.

The CLI rejects Bambu project files ("File Version ... not supported"); the check is only the
Application label. This writes, into OUTDIR:

  <stem>-ready.3mf    the same project relabelled for your slicer, sliceable with slicer.py.
                      Keeps the designer's orientation, modifier parts (per-region settings),
                      per-object settings and painted supports/seams. Swaps the Bambu printer
                      config for a neutral one from your own slicer (`slicer.py check` saves it), because slicer.py's
                      presets replace it anyway and Bambu-only values fail validation. Every part
                      is put on filament 1 (single filament here). --scale F scales the whole plate.
  <name>-<id>.stl     one STL per build item in print orientation, centred on z=0, for mesh.py
                      (renders and orientation checks). Modifiers are not in these.

It also prints what the designer set: main settings, per-object overrides and modifiers. Per-object
and modifier settings in the 3MF win over slicer.py --set for their region, so check them.

usage: python bambu3mf.py IN.3mf OUTDIR [--scale F]
"""
import argparse, json, re, struct, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from slicer import PROJECT  # noqa: E402

if not PROJECT.exists():
    sys.exit("run `python tools/slicer.py check` first: it saves the slicer's own project file, which this needs")
with zipfile.ZipFile(PROJECT) as own:
    CONFIG = own.read("Metadata/project_settings.config")
    APP = "\n ".join(re.findall(r'<metadata name="(?:Application|OrcaSlicer)">[^<]*</metadata>', own.read("3D/3dmodel.model").decode()))

ap_ = argparse.ArgumentParser()
ap_.add_argument("src")
ap_.add_argument("out")
ap_.add_argument("--scale", type=float, default=1.0)
args = ap_.parse_args()
src, out, S = args.src, Path(args.out), args.scale
out.mkdir(parents=True, exist_ok=True)
z = zipfile.ZipFile(src)
ms = z.read("Metadata/model_settings.config").decode()
modifiers = {int(m.group(1)) for m in re.finditer(r'<part id="(\d+)" subtype="(?!normal_part)', ms)}
names = {}
for m in re.finditer(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]+)"', ms):
    names[int(m.group(1))] = re.sub(r"[^\w.-]+", "_", m.group(2)).removesuffix(".STL")

SKIP = r"(?!matrix|source|name|extruder\b)"
ps = json.loads(z.read("Metadata/project_settings.config"))
print("designer:", {k: ps.get(k) for k in ("print_settings_id", "filament_settings_id", "layer_height",
      "wall_loops", "sparse_infill_density", "enable_support", "support_type", "support_on_build_plate_only",
      "support_threshold_angle", "support_top_z_distance", "brim_type")})
# What the designer changed from their presets (process; filament; printer). The -ready.3mf replaces the
# project config with ours, so these are lost unless passed to slicer.py as --set: decide each one.
diff = ps.get("different_settings_to_system") or []
for label, keys in zip(("process", "filament", "printer"), diff):
    keys = [k for k in keys.split(";") if k]
    if keys:
        vals = {k: ps.get(k) for k in keys}
        vals = {k: (";".join(map(str, v)) if isinstance(v, list) else v) for k, v in vals.items()}
        print(f"designer changed ({label}):", " ".join(f"{k}={v}" for k, v in vals.items()))
if any(n == "Metadata/brim_ear_points.txt" for n in z.namelist()):
    print("brim ears: the designer placed some (kept in the 3MF); check in the slice whether they print")
for oid, body in re.findall(r'<object id="(\d+)">(.*?)</object>', ms, re.S):
    own = dict(re.findall(rf'^\s*<metadata key="{SKIP}([^"]+)" value="([^"]*)"', body.split("<part")[0], re.M))
    if own:
        print(f"object {names.get(int(oid), oid)} overrides:", own)
for m in re.finditer(r'<part id="(\d+)" subtype="(?!normal_part)([^"]+)">(.*?)</part>', ms, re.S):
    print("modifier:", m.group(2), dict(re.findall(rf'key="{SKIP}([^"]+)" value="([^"]*)"', m.group(3))))
meshes = {}
for n in z.namelist():
    if n.startswith("3D/Objects/"):
        t = z.read(n).decode()
        for oid, body in re.findall(r'<object id="(\d+)"[^>]*>(.*?)</object>', t, re.S):
            v = [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
            f = [tuple(map(int, m)) for m in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)]
            painted = body.count("paint_supports=")
            if painted:
                print(f"painted supports: {painted} facets in {n} object {oid} (kept in the -ready.3mf)")
            meshes[("/" + n, int(oid))] = (v, f)


def mat(s):
    a = list(map(float, s.split()))
    return [a[0:3], a[3:6], a[6:9], a[9:12]]  # rows; p' = p*M + t


def mul(a, b):  # apply a then b
    r = [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    t = [sum(a[3][k] * b[k][j] for k in range(3)) + b[3][j] for j in range(3)]
    return r + [t]


def ap(p, m):
    return tuple(sum(p[k] * m[k][j] for k in range(3)) + m[3][j] for j in range(3))


def scaled(tr):
    """Scale a 12-number 3MF transform about the origin (z offset too, so the part stays on the bed)."""
    a = [float(x) for x in tr.split()]
    a = [x * S for x in a[:9]] + [a[9], a[10], a[11] * S]
    return " ".join(f"{x:.9g}" for x in a)


# ---- 1. the project our slicer can load ----
root = z.read("3D/3dmodel.model").decode()
dest3 = out / f"{Path(src).stem.replace(' ', '_')}-ready.3mf"
with zipfile.ZipFile(dest3, "w", zipfile.ZIP_DEFLATED) as zo:
    for n in z.namelist():
        if n == "Metadata/slice_info.config" or re.match(r"Metadata/plate_\d+\.gcode", n):
            continue
        data = z.read(n)
        if n == "3D/3dmodel.model":
            t = re.sub(r'<metadata name="Application">[^<]*</metadata>', APP, data.decode())
            if S != 1.0:
                t = re.sub(r'(<item [^>]*transform=")([^"]+)"', lambda m: m.group(1) + scaled(m.group(2)) + '"', t)
            data = t.encode()
        elif n == "Metadata/project_settings.config":
            data = CONFIG
        elif n == "Metadata/model_settings.config":
            t = re.sub(r'(<metadata key="extruder" value=")\d+"', r'\g<1>1"', data.decode())
            if S != 1.0:
                t = re.sub(r'(<assemble_item [^>]*transform=")([^"]+)"',
                           lambda m: m.group(1) + scaled(m.group(2)) + '"', t)
            data = t.encode()
        zo.writestr(n, data)
print(dest3.name, f"(scale {S})" if S != 1.0 else "")

# ---- 2. STLs for mesh.py ----
objs = {int(o): body for o, body in re.findall(r'<object id="(\d+)"[^>]*>(.*?)</object>', root, re.S)}
for oid, tr in re.findall(r'<item objectid="(\d+)"[^>]*transform="([^"]+)"', root):
    oid, M = int(oid), mat(scaled(tr) if S != 1.0 else tr)
    tris = []
    comps = re.findall(r'<component p:path="([^"]+)" objectid="(\d+)"[^>]*transform="([^"]+)"', objs[oid])
    for path, cid, ctr in comps:
        if int(cid) in modifiers:
            continue
        v, f = meshes[(path, int(cid))]
        T = mul(mat(ctr), M)
        vv = [ap(p, T) for p in v]
        tris += [(vv[a], vv[b], vv[c]) for a, b, c in f]
    if not tris:
        continue
    lo = [min(p[i] for t in tris for p in t) for i in range(3)]
    hi = [max(p[i] for t in tris for p in t) for i in range(3)]
    sh = [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]]  # center XY, sit on z=0
    dest = out / f"{names.get(oid, 'obj')}-{oid}.stl"
    with open(dest, "wb") as fh:
        fh.write(b"\0" * 80 + struct.pack("<I", len(tris)))
        for t in tris:
            fh.write(struct.pack("<3f", 0, 0, 0))
            for p in t:
                fh.write(struct.pack("<3f", *(p[i] + sh[i] for i in range(3))))
            fh.write(b"\0\0")
    print(dest.name, [round(hi[i] - lo[i], 1) for i in range(3)], len(tris))
