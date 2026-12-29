"""Check the print workflow for things that need attention. Run at the start of print work.

Usage:
  python tools/status.py

Flags:
  - prints still at `printed` with no outcome (ask how they went), stale `sliced` prints
  - print records missing `date`/`models`, pointing at model folders that don't exist,
    or listing files that aren't in the folder
  - model folders without model.md, or listing files that aren't in files/
  - our own designs (files/design.py) whose cad.py checks are missing, out of date or failing
  - missing or wrong settings in config.json
  - anything sitting in inbox/, or loose files directly in models/ or prints/
  - knowledge/ claims tagged [verified] or [tried-once] that cite no print folder,
    claims with no tag, and citations of print folders that don't exist
First: the readings of the "sensors" in config.json (any command that prints a value).
Exit code is 0 either way; it's a report, not a gate.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import config

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
TAGS = ("verified", "tried-once", "practice", "unverified")
STALE_SLICED = timedelta(days=14)


def frontmatter(path: Path) -> dict:
    """Frontmatter here is one `key: <JSON value>` per line (see models.py)."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, sep, v = line.partition(":")
        if not sep:
            continue
        v = v.strip()
        try:
            out[k.strip()] = json.loads(v)
        except ValueError:
            out[k.strip()] = v
    return out


def check_prints(issues):
    models = {p.name for p in (ROOT / "models").iterdir() if p.is_dir()}
    for d in sorted((ROOT / "prints").iterdir()):
        if d.name.startswith("."):
            continue
        if not d.is_dir():
            issues["misplaced"].append(f"prints/{d.name} (loose file; prints are folders)")
            continue
        md = d / "print.md"
        if not md.exists():
            issues["prints"].append(f"{d.name}: no print.md")
            continue
        fm = frontmatter(md)
        for k in ("date", "models"):
            if not fm.get(k):
                issues["prints"].append(f"{d.name}: missing `{k}`")
        for m in fm.get("models") or []:
            if m not in models:
                issues["prints"].append(f"{d.name}: model folder `{m}` doesn't exist")
        for f in fm.get("files") or []:
            if not (d / f).exists():
                issues["prints"].append(f"{d.name}: listed file missing: {f}")
        status = fm.get("status")
        if status == "printed" and not fm.get("outcome"):
            issues["review"].append(f"{d.name}: printed, no outcome yet")
        elif status == "sliced":
            try:
                if date.today() - date.fromisoformat(str(fm.get("date"))) > STALE_SLICED:
                    issues["review"].append(f"{d.name}: still `sliced` after 2+ weeks (printed or abandoned?)")
            except ValueError:
                pass
    return models


def check_models(issues):
    for d in sorted((ROOT / "models").iterdir()):
        if d.name.startswith("."):
            continue
        if not d.is_dir():
            issues["misplaced"].append(f"models/{d.name} (loose file; models are folders)")
            continue
        md = d / "model.md"
        if not md.exists():
            issues["models"].append(f"{d.name}: no model.md")
            continue
        for f in frontmatter(md).get("files") or []:
            if not (d / "files" / f).exists() and not (d / f).exists():
                issues["models"].append(f"{d.name}: listed file missing: {f}")


def check_designs(issues):
    from slicer import design_problem
    for design in sorted((ROOT / "models").glob("*/files/design.py")):
        rel = design.parent.parent.name
        stls = sorted(design.parent.glob("*.stl"))
        if not stls:
            issues["designs"].append(f"{rel}: design.py has no exported STL")
        why = {w for w in map(design_problem, stls) if w}
        for w in sorted(why):
            issues["designs"].append(f"{rel}: {w}")


def check_inbox(issues):
    inbox = ROOT / "inbox"
    if inbox.exists():
        issues["inbox"] += [p.name for p in sorted(inbox.iterdir()) if not p.name.startswith(".")]


def check_knowledge(issues):
    kdir = ROOT / "knowledge"
    if not kdir.exists():
        return
    prints = {p.name for p in (ROOT / "prints").iterdir() if p.is_dir()}
    for f in sorted(kdir.rglob("*.md")):
        if f.name in ("README.md", "sources.md"):  # reference lists, not claims
            continue
        rel = f.relative_to(ROOT).as_posix()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            row = line.startswith("|") and not re.match(r"\|\s*(material\b|[-: |]+$)", line, re.I)
            if not line.lstrip().startswith("- ") and not row:
                continue
            tag = re.search(r"\[(" + "|".join(TAGS) + r")\]", line) or \
                (row and re.search(r"\|\s*(" + "|".join(TAGS) + r")\s*\|", line))       # a table's tag column
            cites = [c.rstrip(".") for c in re.findall(r"prints/([\w.-]+)", line)]
            for c in cites:
                if c not in prints:
                    issues["knowledge"].append(f"{rel}:{n}: cites missing print folder {c}")
            if not tag:
                issues["knowledge"].append(f"{rel}:{n}: claim has no [verified]/[tried-once]/[practice]/[unverified] tag")
            elif tag.group(1) in ("verified", "tried-once") and not cites:
                issues["knowledge"].append(f"{rel}:{n}: [{tag.group(1)}] but cites no prints/ folder")


SECTIONS = {
    "setup": "Setup",
    "review": "Prints needing an outcome",
    "prints": "Print record problems",
    "models": "Model folder problems",
    "designs": "Our designs (cad.py check)",
    "inbox": "Inbox (file these into models/ or prints/)",
    "misplaced": "Misplaced files",
    "knowledge": "Knowledge claims",
}


def sensors():
    """Print each sensor in config.json; one that fails says so and doesn't stop the report."""
    for name, command in config.load().get("sensors", {}).items():
        try:
            print(f"{name}: {config.run(command)}")
        except RuntimeError as e:
            print(f"{name}: no reading ({e})")


def main():
    sensors()
    issues = {k: [] for k in SECTIONS}
    issues["setup"] = config.problems()
    check_prints(issues)
    check_models(issues)
    check_designs(issues)
    check_inbox(issues)
    check_knowledge(issues)
    total = 0
    for k, title in SECTIONS.items():
        if issues[k]:
            total += len(issues[k])
            print(f"{title} ({len(issues[k])}):")
            for i in issues[k]:
                print(f"  - {i}")
    print("All clear." if not total else f"\n{total} item(s).")


if __name__ == "__main__":
    main()
