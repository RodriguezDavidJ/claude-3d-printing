"""Headless slicing via ElegooSlicer / OrcaSlicer CLI.

Profiles are resolved by name from the slicer's bundled system presets and the
user's GUI-saved presets, with the `inherits` chain flattened here. The CLI does
not resolve parents itself: unflattened, filament density/vendor come out empty,
some processes fail outright, and the machine silently loses multi-bed support
(so bed temps fall back to Cool Plate). A flattened machine needs
--curr-bed-type, which slice_models always passes. OrcaSlicer 2.5 and later ship the
presets as binary .opc files; orca_presets.py reads those.

Usage:
  python slicer.py list [machine|process|filament] [--filter TEXT]
  python slicer.py slice MODEL [MODEL...] --process NAME --filament NAME
                   [--printer NAME] [--bed "Textured PEI Plate"]
                   [--set key=value ...] [--out DIR] [--slicer elegoo|orca]
      An STL next to a design.py is refused unless its cad.py checks pass, are current (design, inputs, fits.md gaps)
      and were made for this filament's material, with at least the walls and infill its strength check assumed (--unchecked overrides);
      the design is copied into DIR as design-as-sliced.py.
      The G-code gets a thumbnail for the printer's screen, drawn from its toolpaths by review.py ("thumbnail" in the output).
  python slicer.py compare MODEL --process NAME --filament NAME [--set key=value ...]
                   --try "key=value key=value" --try "..." [--jobs 3]
      Slices each --try variant in parallel (no 3MF, G-code discarded) and prints grams and time.
  python slicer.py info FILE.gcode|FILE.3mf
  python slicer.py check      slice a 20 mm cube with the presets in config.json: proves the setup works, and keeps the
                              slicer's own project file, which bambu3mf.py needs. Run it again after a slicer update.

--printer, --bed and --slicer default to config.json, which also says where the slicer is installed.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config  # noqa: E402

CFG = config.load()["slicer"]
DEFAULT_PRINTER, DEFAULT_BED, DEFAULT_APP = CFG["printer"], CFG["bed_type"], CFG["app"]
PROJECT = Path(__file__).resolve().parent / "templates" / "slicer-project.3mf"      # written by `check`
KINDS = ("machine", "process", "filament")


class Profiles:
    """Index of presets by (kind, name). User presets shadow system ones."""

    def __init__(self, slicer: str):
        cfg = config.slicer(slicer)
        if not cfg["profiles"].exists():
            raise SystemExit(f"no slicer presets at {cfg['profiles']}: install the slicer or set slicer.paths in config.json (SETUP.md)")
        self.index: dict[tuple[str, str], list[Path]] = {}
        self.inst: dict[tuple[str, str], bool] = {}   # first preset's "instantiation" (listable or base-only)
        self.packed: dict[Path, dict] = {}            # .opc files read so far
        # Reading ~12,000 bundled presets takes 5 s warm and minutes cold, so the index is cached in
        # the temp folder and rebuilt when the slicer is updated or a GUI-saved user preset changes.
        user = sorted(f for kind in KINDS for f in cfg["user"].glob(f"*/{kind}/*.json")) if cfg["user"].exists() else []
        key = [str(cfg["profiles"]), cfg["exe"].stat().st_mtime if cfg["exe"].exists() else 0, cfg["profiles"].stat().st_mtime,
               *[f"{f}|{f.stat().st_mtime}" for f in user]]
        cache = Path(tempfile.gettempdir()) / f"slicer-presets-{slicer}.json"
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if c["key"] == key:
                for kind, name, paths, inst in c["entries"]:
                    self.index[(kind, name)] = [Path(p) for p in paths]
                    self.inst[(kind, name)] = inst
                return
        except (OSError, ValueError, KeyError):
            pass
        # OrcaSlicer 2.5+ ships a vendor as one <Vendor>.opc; like Orca, use it only where there is no <Vendor>.json.
        # A preset in it gets the path <Vendor>.opc/<kind>/<number>.
        packed = [f for f in sorted(cfg["profiles"].glob("*.opc")) if not f.with_suffix(".json").exists()]
        for vendor_dir in sorted(p for p in cfg["profiles"].iterdir() if p.is_dir() and p.with_name(p.name + ".opc") not in packed):
            for kind in KINDS:
                for f in (vendor_dir / kind).rglob("*.json") if (vendor_dir / kind).exists() else []:
                    self._add(kind, f)
        for f in packed:
            for kind in KINDS:
                for i in range(len(self._unpack(f)[kind])):
                    self._add(kind, f / kind / str(i))
        # GUI-saved user presets: user/<id or default>/<kind>/*.json
        for f in user:
            self._add(f.parent.name, f, front=True)
        entries = [[k, n, [str(p) for p in ps], self.inst[(k, n)]] for (k, n), ps in self.index.items()]
        try:
            cache.write_text(json.dumps({"key": key, "entries": entries}), encoding="utf-8")
        except OSError:
            pass

    def _unpack(self, f: Path) -> dict:
        if f not in self.packed:
            from orca_presets import presets
            self.packed[f] = presets(f)
        return self.packed[f]

    def _read(self, f: Path) -> dict:
        box = f.parent.parent
        return self._unpack(box)[f.parent.name][int(f.name)] if box.suffix == ".opc" else json.loads(f.read_text(encoding="utf-8"))

    def _add(self, kind: str, f: Path, front: bool = False):
        try:
            data = self._read(f)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        name = data.get("name") or f.stem
        lst = self.index.setdefault((kind, name), [])
        if front or not lst:
            self.inst[(kind, name)] = str(data.get("instantiation", "true")).lower() == "true"
        lst.insert(0, f) if front else lst.append(f)

    def find(self, kind: str, name: str, near: Path | None = None) -> Path:
        cands = self.index.get((kind, name))
        if not cands:
            raise SystemExit(f"{kind} preset not found: {name!r}")
        if near is not None:  # prefer a parent from the same vendor folder
            vendor = _vendor_root(near)
            for c in cands:
                if _vendor_root(c) == vendor:
                    return c
            for c in cands:           # then from the library Orca's vendors share
                if _vendor_root(c).stem == "OrcaFilamentLibrary":
                    return c
        return cands[0]

    def resolve(self, kind: str, name: str) -> dict:
        chain, seen = [], set()
        path = self.find(kind, name)
        while True:
            data = self._read(path)
            chain.append(data)
            for inc in reversed(data.get("include") or []):      # layered between the preset and its parent
                chain.append({k: v for k, v in self._read(self.find(kind, inc, near=path)).items() if k not in ("inherits", "include")})
            parent = data.get("inherits")
            if not parent or parent in seen:
                break
            seen.add(parent)
            path = self.find(kind, parent, near=path)
        merged: dict = {}
        for layer in reversed(chain):
            merged.update(layer)
        merged["name"] = chain[0].get("name", name)
        merged.pop("inherits", None)
        merged.pop("include", None)
        # Keep "from" as-is: a machine preset marked "user" makes the CLI fail.
        return merged

    def names(self, kind: str, filt: str = "") -> list[str]:
        out = []
        for (k, n) in self.index:
            if k == kind and filt.lower() in n.lower() and self.inst.get((k, n), True):
                out.append(n)
        return sorted(out)


def _vendor_root(p: Path) -> Path:
    for parent in p.parents:
        if parent.name in KINDS:
            return parent.parent
    return p.parent


def _coerce(key: str, value: str, base: dict):
    """Match the shape of the existing value (list-valued keys stay lists)."""
    cur = base.get(key)
    return [value] * max(1, len(cur)) if isinstance(cur, list) else value


def slice_models(models, process, filament, printer=DEFAULT_PRINTER, bed=DEFAULT_BED,
                 overrides=(), out=None, slicer=DEFAULT_APP, name=None, export_3mf=True):
    prof = Profiles(slicer)
    machine = prof.resolve("machine", printer)
    proc = prof.resolve("process", process)
    fil = prof.resolve("filament", filament)
    for kv in overrides:
        k, _, v = kv.partition("=")
        target = next((d for d in (proc, fil, machine) if k in d), proc)
        target[k] = _coerce(k, v, target)

    out = Path(out or tempfile.mkdtemp(prefix="slice_")).resolve()  # CLI runs inside out/, so relative paths break
    out.mkdir(parents=True, exist_ok=True)
    models = [str(Path(m).resolve()) for m in models]
    tmp = Path(tempfile.mkdtemp(prefix="profiles_"))
    files = {}
    for kind, data in (("machine", machine), ("process", proc), ("filament", fil)):
        files[kind] = tmp / f"{kind}.json"
        files[kind].write_text(json.dumps(data, indent=1), encoding="utf-8")

    stem, no3mf = name or Path(models[0]).stem, None
    cmd = [str(config.slicer(slicer)["exe"]), "--slice", "0", "--arrange", "1",
           "--curr-bed-type", bed,
           "--load-settings", f"{files['machine']};{files['process']}",
           "--load-filaments", str(files["filament"]),
           "--outputdir", str(out), *(["--export-3mf", f"{stem}.3mf"] if export_3mf else []),
           *[str(Path(m).resolve()) for m in models]]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=out)  # CLI drops logs in cwd
    if export_3mf and r.returncode & 0xFFFFFFFF == 0xC0000005 and not (out / f"{stem}.3mf").exists():
        # OrcaSlicer before 2.5 crashes while writing the 3MF (fixed upstream in PR 16010): slice again without it
        no3mf = "none: this slicer version crashes while writing it (OrcaSlicer 2.5.5 doesn't)"
        r = subprocess.run([c for c in cmd if c not in ("--export-3mf", f"{stem}.3mf")], capture_output=True, text=True, cwd=out)
    gcodes = sorted(out.glob("plate_*.gcode"))
    if r.returncode != 0 or not gcodes:
        sys.stderr.write(r.stdout[-3000:] + r.stderr[-3000:])
        raise SystemExit(f"slice failed (exit {r.returncode})")
    renamed = []
    for g in gcodes:
        dest = out / (f"{stem}.gcode" if len(gcodes) == 1 else f"{stem}_{g.stem}.gcode")
        g.replace(dest)
        renamed.append(dest)
    pics = [add_thumbnail(g) for g in renamed] if export_3mf else []    # not for compare
    res = {"out": str(out), **({"3mf": no3mf or str(out / f"{stem}.3mf")} if export_3mf else {}),
           "gcode": [str(g) for g in renamed], **gcode_info(renamed[0]),
           **({"thumbnail": ", ".join(pics)} if pics else {})}
    ov = [o for m in models for o in model_overrides(m)]
    if ov:
        res["model_overrides"] = ov   # from the input 3MF: modifiers etc., not in the G-code header
    return res


def add_thumbnail(path: Path) -> str:
    """Draw the part into the G-code for the printer's screen, as the app does (the CLI can't). Returns what happened:
    a missing picture is no reason to lose the slice."""
    try:
        from review import thumbnail
        text = path.read_bytes().decode("utf-8")
        want = re.search(r"^; thumbnails = (\d+)x\1/PNG", text, re.M)
        ends = list(re.finditer(r"^; HEADER_BLOCK_END\r?\n", text[:20000], re.M))
        if not want or not ends or "; thumbnail begin" in text[:20000]:
            return "none: already there, or no square PNG size or header in the G-code"
        size = int(want[1])
        pic = thumbnail(text, size)
        if not pic:
            return "none: nothing to draw"
        b64 = base64.b64encode(pic).decode()
        block = [";", f"; thumbnail begin {size}x{size} {len(b64)}", *(f"; {b64[i:i + 78]}" for i in range(0, len(b64), 78)), "; thumbnail end"]
        at = ends[-1].end()
        text = text[:at] + "\n\n\n; THUMBNAIL_BLOCK_START\n\n" + "\n".join(block) + "\n; THUMBNAIL_BLOCK_END\n" + text[at:]
        part = path.with_suffix(".part")
        part.write_bytes(text.encode("utf-8"))
        part.replace(path)
        return f"{size}x{size}"
    except Exception as e:   # noqa: BLE001
        return f"none: {type(e).__name__}: {e}"


def compare(models, process, filament, variants, printer=DEFAULT_PRINTER, bed=DEFAULT_BED,
            overrides=(), slicer=DEFAULT_APP, jobs=3):
    """Slice the same model once per variant (a list of 'key=value key=value' strings, on top of
    `overrides`) in parallel, skipping the 3MF, and return grams/time per variant. G-code is discarded."""
    from concurrent.futures import ThreadPoolExecutor

    def one(v):
        with tempfile.TemporaryDirectory(prefix="compare_") as d:
            try:
                extra = [] if v.strip() in ("", "base") else v.split()
                r = slice_models(models, process, filament, printer, bed, [*overrides, *extra],
                                 d, slicer, "v", export_3mf=False)
                return {"variant": v or "base", "filament_g": r.get("filament_g"), "time": r.get("time")}
            except SystemExit as e:
                return {"variant": v or "base", "error": str(e)}
    with ThreadPoolExecutor(max_workers=jobs) as ex:   # the CLI is multi-threaded too; 3 at once suits a desktop PC
        return list(ex.map(one, variants))


# ---------- reading results ----------

SUMMARY_KEYS = [
    "printer_settings_id", "print_settings_id", "filament_settings_id", "filament_type",
    "curr_bed_type", "layer_height", "nozzle_temperature", "wall_loops",
    "sparse_infill_density", "sparse_infill_pattern", "enable_support", "support_type",
    "brim_type", "different_settings_to_system",
]


def _read_text(path: Path) -> str:
    if path.suffix.lower() == ".3mf":
        with zipfile.ZipFile(path) as z:
            g = [n for n in z.namelist() if n.endswith(".gcode")]
            if g:
                return z.read(g[0]).decode("utf-8", "replace")
            return z.read("Metadata/project_settings.config").decode("utf-8", "replace")
    return path.read_text(encoding="utf-8", errors="replace")


def gcode_config(text: str) -> dict:
    if text.lstrip().startswith("{"):  # project_settings.config (JSON)
        return {k: (";".join(map(str, v)) if isinstance(v, list) else v)
                for k, v in json.loads(text).items()}
    cfg = {}
    for m in re.finditer(r"^; ([a-z0-9_]+) = (.*)$", text, re.M):
        cfg[m.group(1)] = m.group(2).strip()
    return cfg


def model_overrides(path) -> list:
    """Per-object and per-part (modifier) settings stored in a 3MF. The G-code header only shows global
    settings, so these are how a designer's modifiers get into the print record."""
    path = Path(path)
    if path.suffix.lower() != ".3mf":
        return []
    try:
        with zipfile.ZipFile(path) as z:
            ms = z.read("Metadata/model_settings.config").decode("utf-8", "replace")
    except (KeyError, zipfile.BadZipFile):
        return []
    skip = r"(?!matrix|source_|name\b|extruder\b)"
    out = []
    for body in re.findall(r"<object id=\"\d+\">(.*?)</object>", ms, re.S):
        obj = (re.search(r'key="name" value="([^"]*)"', body) or [None, "?"])[1]
        own = dict(re.findall(rf'^\s*<metadata key="{skip}([^"]+)" value="([^"]*)"', body.split("<part")[0], re.M))
        if own:
            out.append({"object": obj, "settings": own})
        for sub, pbody in re.findall(r'<part id="\d+" subtype="([^"]+)">(.*?)</part>', body, re.S):
            ps = dict(re.findall(rf'key="{skip}([^"]+)" value="([^"]*)"', pbody))
            if ps:
                out.append({"object": obj, "part": sub, "settings": ps})
    return out


def gcode_info(path) -> dict:
    path = Path(path)
    text = _read_text(path)
    cfg = gcode_config(text)
    info = {k: cfg[k] for k in SUMMARY_KEYS if k in cfg}
    for key, pat in {
        "time": r"estimated printing time \(normal mode\) = (.+)",
        "filament_g": r"total filament used \[g\] = ([\d.]+)",
        "filament_m": r"filament used \[mm\] = ([\d.]+)",
        "layers": r"total layer number: (\d+)",
        "max_z": r"max_z_height: ([\d.]+)",
        "slicer": r"generated by (.+?) on",
        # Bambu printers' G-code words these two differently
        "time ": r"total estimated time: ([^;\n]+)",
        "filament_g ": r"^; filament used \[g\] = ([\d.]+)\s*$",
    }.items():
        m = re.search(pat, text, re.M)
        if m:
            info.setdefault(key.strip(), m.group(1).strip())
    if "filament_m" in info:
        info["filament_m"] = f"{float(info['filament_m']) / 1000:.2f}"
    return info


def check():
    """Slice a cube with config.json's presets and keep the 3MF as bambu3mf.py's template."""
    s = 20.0
    v = [(x, y, z) for z in (0, s) for x, y in ((0, 0), (s, 0), (s, s), (0, s))]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    facets = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    with tempfile.TemporaryDirectory(prefix="slicer_check_", ignore_cleanup_errors=True) as tmp:
        cube = Path(tmp) / "cube.stl"
        cube.write_text("solid cube\n" + "".join(
            "facet normal 0 0 0\nouter loop\n" + "".join("vertex {} {} {}\n".format(*v[i]) for i in t) + "endloop\nendfacet\n"
            for t in facets) + "endsolid cube\n")
        res = slice_models([cube], CFG["process"], CFG["filament"], out=Path(tmp) / "out")
        made = Path(tmp) / "out" / "cube.3mf"
        if made.exists():
            PROJECT.parent.mkdir(exist_ok=True)
            shutil.copy2(made, PROJECT)
    return {**{k: res.get(k) for k in ("slicer", "printer_settings_id", "print_settings_id", "filament_settings_id",
                                       "curr_bed_type", "nozzle_temperature", "filament_g", "time", "thumbnail")},
            "3mf": res["3mf"] if res["3mf"].startswith("none") else f"saved as {PROJECT}"}


def design_problem(model: Path, filament: str = "", settings: dict | None = None) -> str | None:
    """Why an STL made by one of our design scripts (cad.py) isn't ready to slice, or None. Anyone else's model: None."""
    import hashlib
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()   # noqa: E731
    design, report = model.parent / "design.py", model.parent / "checks" / "report.json"
    if model.suffix.lower() != ".stl" or not design.exists():
        return None
    rep = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
    if not rep.get("source"):
        return "its design was never checked"
    if rep["source"]["sha256"] != sha(design):
        return "design.py changed since the last check"
    for name, was in rep.get("inputs", {}).items():
        if not (model.parent / name).exists() or sha(model.parent / name) != was:
            return f"{name} changed since the last check"
    if rep["exports"].get(model.name) != sha(model):
        return "the STL is not the one that was checked"
    if rep["status"] != "pass":
        return f"{rep['counts']['fail']} check(s) fail"
    if rep.get("fits"):
        from cadcheck import fit_table, lookup_fit
        rows = fit_table()
        for f in rep["fits"]:
            now = lookup_fit(rows, f["material"], f["kind"], f["hole"], f.get("brand", ""), f.get("pin", "printed"))
            if not now or now["gap"] != f["gap"]:
                return f"knowledge/fits.md now gives a different {f['kind']} gap for {f['material']} than the design was checked with"
    if filament and rep.get("material") and rep["material"] not in filament.upper():
        return f"it was designed and checked for {rep['material']}, not {filament}"
    if settings and rep.get("thin_floor") and rep["thin_floor"] < 2 * float(settings["layer_height"]) - 0.01:
        return f"it has a {rep['thin_floor']:.2f} mm floor or roof, under two layers of {settings['layer_height']} mm"
    if settings and rep.get("strength"):
        walls, infill = int(settings["wall_loops"]), float(str(settings["sparse_infill_density"]).rstrip("%"))
        want = rep["strength"]
        if walls < want["walls"] or infill < want["infill"]:
            return f"its strength was checked with {want['walls']} walls and {want['infill']:g} % infill, not {walls} and {infill:g} %"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("list"); a.add_argument("kind", choices=KINDS)
    a.add_argument("--filter", default=""); a.add_argument("--slicer", default=DEFAULT_APP)
    s = sub.add_parser("slice"); s.add_argument("models", nargs="+")
    s.add_argument("--process", required=True); s.add_argument("--filament", required=True)
    s.add_argument("--printer", default=DEFAULT_PRINTER); s.add_argument("--bed", default=DEFAULT_BED)
    s.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    s.add_argument("--out"); s.add_argument("--name"); s.add_argument("--slicer", default=DEFAULT_APP)
    s.add_argument("--unchecked", action="store_true", help="slice one of our designs although its checks fail or are stale")
    c = sub.add_parser("compare"); c.add_argument("models", nargs="+")
    c.add_argument("--process", required=True); c.add_argument("--filament", required=True)
    c.add_argument("--printer", default=DEFAULT_PRINTER); c.add_argument("--bed", default=DEFAULT_BED)
    c.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="applies to every variant")
    c.add_argument("--try", dest="variants", action="append", required=True, metavar='"KEY=VALUE ..."',
                   help='one variant; repeat. "base" = the --set settings alone')
    c.add_argument("--jobs", type=int, default=3); c.add_argument("--slicer", default=DEFAULT_APP)
    i = sub.add_parser("info"); i.add_argument("file")
    sub.add_parser("check")
    args = ap.parse_args(argv)
    if args.cmd in ("slice", "compare", "check"):
        config.require()

    if args.cmd == "check":
        print(json.dumps(check(), indent=2))
    elif args.cmd == "list":
        print("\n".join(Profiles(args.slicer).names(args.kind, args.filter)))
    elif args.cmd == "slice":
        settings = None
        if any((Path(m).resolve().parent / "design.py").exists() for m in args.models):
            settings = {**Profiles(args.slicer).resolve("process", args.process), **dict(kv.split("=", 1) for kv in args.set)}
        for m in args.models:
            why = design_problem(Path(m).resolve(), args.filament, settings)
            if why and not args.unchecked:
                raise SystemExit(f"{m}: {why}. Run: python tools/cad.py check \"{Path(m).parent / 'design.py'}\"")
        res = slice_models(args.models, args.process, args.filament, args.printer, args.bed,
                           args.set, args.out, args.slicer, args.name)
        for folder in {Path(m).resolve().parent for m in args.models}:     # keep what was printed: designs change later
            if (folder / "design.py").exists():
                shutil.copy2(folder / "design.py", Path(res["out"]) / "design-as-sliced.py")
        print(json.dumps(res, indent=2))
    elif args.cmd == "compare":
        for r in compare(args.models, args.process, args.filament, args.variants, args.printer, args.bed,
                         args.set, args.slicer, args.jobs):
            print(f"{r.get('filament_g', '-'):>9} g  {r.get('time', r.get('error', '')):<14}  {r['variant']}")
    elif args.cmd == "info":
        info = gcode_info(args.file)
        ov = model_overrides(args.file)
        if ov:
            info["model_overrides"] = ov
        print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
