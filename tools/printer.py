"""The printer: what it's doing, its files, and control. Works through an adapter in tools/printers/ (config.json picks it).

Usage:
  python tools/printer.py status | files | history | info     # state, temperatures and job; stored files; past jobs; details
  python tools/printer.py snapshot [FILE.jpg]                 # one camera picture; default: the temp folder
  python tools/printer.py download NAME DIR                   # copy a file off the printer
  python tools/printer.py light on|off
  python tools/printer.py power                               # the mains switch, and whether the printer answers
Control (Claude runs these only after the user says go for that print):
  python tools/printer.py upload FILE [NAME]
  python tools/printer.py start NAME [--OPTION ...]           # options depend on the adapter; see its header
  python tools/printer.py pause | resume | stop
  python tools/printer.py power on | off [--force]            # off refuses unless the printer answers, is idle and its
                                                              # nozzle is at or below 50 C
Power runs the commands under "power" in config.json. How to write an adapter: docs/extending.md.
"""
from __future__ import annotations

import importlib
import json
import sys
import tempfile
import time
from pathlib import Path

import config

sys.stdout.reconfigure(encoding="utf-8")


def connect():
    settings = config.require()["printer"]
    if settings["adapter"] == "none":
        raise SystemExit("no printer adapter is set in config.json: copy the G-code to the printer by hand")
    return importlib.import_module(f"printers.{settings['adapter']}").Printer(settings)


def power_command(which):
    cmd = config.require().get("power", {}).get(which)
    if not cmd:
        raise SystemExit(f"no `power.{which}` command in config.json")
    try:
        return config.run(cmd)
    except RuntimeError as e:
        raise SystemExit(f"power {which} failed: {e}")


def power(which, force=False):
    """on: switch, then wait up to 3 min for the printer to answer. off: cutting power stops the fan that keeps the
    heat-break cool, so a hot nozzle can then clog; hence the 50 C limit. --force skips the checks."""
    p = connect()
    if which == "status":
        return {"switch": power_command("status"), "printer_answering": p.answering()}
    if which == "on":
        out, t0 = {"switch": power_command("on")}, time.time()
        while time.time() - t0 < 180:
            if p.answering():
                return {**out, "printer_answering_after_s": round(time.time() - t0)}
            time.sleep(3)
        return {**out, "printer_answering": False, "note": "no reply after 3 min; check the printer's screen"}
    if not force:
        if not (p.answering() or p.answering()):         # one lost packet isn't an answer either way
            raise SystemExit("refusing power off: the printer doesn't answer, so it may be printing. Look first, then use --force")
        st = p.status()
        if st["state"] != ["idle"]:
            raise SystemExit(f"refusing power off: printer busy {st['state']} {st.get('job', '')}")
        if st["nozzle_c"] > 50:
            raise SystemExit(f"refusing power off: nozzle {st['nozzle_c']} C, wait for <= 50 C")
    return {"switch": power_command("off")}


def main(a):
    if not a:
        raise SystemExit(__doc__)
    cmd, rest = a[0], a[1:]
    flags, args = [x for x in rest if x.startswith("--")], [x for x in rest if not x.startswith("--")]
    if cmd == "power" and (args or ["status"])[0] in ("status", "on", "off") and len(args) <= 1:
        out = power((args or ["status"])[0], "--force" in flags)
    elif cmd in ("status", "files", "history", "info", "snapshot", "download", "light", "upload", "start", "pause", "resume", "stop"):
        wants = {"snapshot": (0, 1), "download": (2,), "light": (1,), "upload": (1, 2), "start": (1,)}.get(cmd, (0,))
        if len(args) not in wants or cmd == "light" and args[0] not in ("on", "off"):
            raise SystemExit(__doc__)
        do = getattr(connect(), cmd, None)
        if not do:
            raise SystemExit(f"this printer's adapter has no `{cmd}`")
        if cmd == "snapshot":
            args = args or [str(Path(tempfile.gettempdir()) / "printer-snapshot.jpg")]
        elif cmd == "light":
            args = [args[0] == "on"]
        out = do(*args, *flags)
    else:
        raise SystemExit(__doc__)
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
