"""Settings for this printer and PC, from config.json at the project root (SETUP.md explains each one).

Usage:
  python tools/config.py     show the settings in use and anything that looks wrong
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "config.json"
APPS = {"elegoo": "ElegooSlicer", "orca": "OrcaSlicer"}


def load() -> dict:
    """config.json, or the example's settings while there is none."""
    path = FILE if FILE.exists() else ROOT / "config.example.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise SystemExit(f"{path.name} isn't valid JSON: {e}")


def require() -> dict:
    if not FILE.exists():
        raise SystemExit("config.json is missing: follow SETUP.md first")
    return load()


def bed() -> tuple[float, float, float]:
    x, y, z = load()["printer"]["bed_mm"]
    return float(x), float(y), float(z)


def slicer(app: str | None = None) -> dict[str, Path]:
    """Where the slicer's program, bundled presets and your saved presets are. `slicer.paths.<app>` in config.json
    overrides any of the three; the defaults are the normal install folders on Windows and macOS."""
    cfg = load()["slicer"]
    app = app or cfg["app"]
    name = APPS.get(app, app)
    if os.name == "nt":
        home = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / name
        exe = home / {"elegoo": "elegoo-slicer.exe", "orca": "orca-slicer.exe"}.get(app, f"{name}.exe")
        found = {"exe": exe, "profiles": home / "resources" / "profiles",
                 "user": Path(os.environ.get("APPDATA", "")) / name / "user"}
    else:
        home = Path(f"/Applications/{name}.app/Contents")
        found = {"exe": home / "MacOS" / name, "profiles": home / "Resources" / "profiles",
                 "user": Path.home() / "Library" / "Application Support" / name / "user"}
    return {**found, **{k: Path(v).expanduser() for k, v in cfg.get("paths", {}).get(app, {}).items()}}


def secret(name: str) -> str | None:
    """A token or address from the environment, .env, or the Windows user variables (which programs started
    before the variable was set don't inherit)."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and k.strip() == name and v.strip().strip("\"'"):
                return v.strip().strip("\"'")
    except OSError:
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0] or None
    except (ImportError, OSError):
        return None


def run(command: str, timeout: int = 20) -> str:
    """What a command from config.json (a sensor or the power switch) prints. Raises RuntimeError if it fails."""
    if command.startswith("python "):
        command = f'"{sys.executable}"{command[6:]}'
    try:
        r = subprocess.run(command, shell=True, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"no answer within {timeout} s")
    if r.returncode:
        raise RuntimeError((r.stderr.strip() or r.stdout.strip() or f"exit {r.returncode}").splitlines()[-1])
    return r.stdout.strip()


def problems() -> list[str]:
    if not FILE.exists():
        return ["config.json is missing: follow SETUP.md"]
    cfg, out = load(), []
    for part, keys in {"printer": ("adapter", "bed_mm"), "slicer": ("app", "printer", "bed_type", "process", "filament")}.items():
        out += [f"config.json: `{part}.{k}` is missing" for k in keys if not cfg.get(part, {}).get(k)]
    if out:
        return out
    adapter = cfg["printer"]["adapter"]
    if adapter != "none" and not (ROOT / "tools" / "printers" / f"{adapter}.py").exists():
        out.append(f"no adapter tools/printers/{adapter}.py")
    out += [f"slicer {k} not found: {p}" for k, p in slicer().items() if k != "user" and not p.exists()]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({**load(), "slicer_files": {k: str(v) for k, v in slicer().items()}}, indent=1, ensure_ascii=False))
    print("\n".join(problems()) or "No problems found.")
