# Extending it

## Another printer
Everything except `tools/printer.py` works from `config.json` alone, if OrcaSlicer has a preset for your printer. To control it as well, add `tools/printers/<name>.py` with a class `Printer` and set `printer.adapter` to `<name>`. `centauri_carbon.py` is the example.

| method | does | returns |
|---|---|---|
| `__init__(settings)` | gets the `printer` part of config.json; add your own keys there | |
| `answering()` | quick check, about 2 s | True / False |
| `status()` | | `{"state": ["idle"], "nozzle_c": 25.0, "bed_c": 25.0, "job": {...}}`; `state` must be exactly `["idle"]` when nothing is running |
| `upload(path, name=None)` | refuse unless idle; confirm the file arrived | a dict to print |
| `start(name, *options)` | refuse unless idle; confirm it really started. Options arrive as typed (`--no-level`) | a dict |
| `pause()`, `resume()`, `stop()` | | a dict |
| `files()`, `history()`, `info()` | | lists or dicts |
| `snapshot(dest)` | save one camera picture as JPEG | a dict |
| `download(name, folder)`, `light(on)` | | a dict |

Leave out what your printer can't do; the command then says so. For problems, `raise SystemExit("what went wrong")`. `power off` relies on `answering()`, `state` and `nozzle_c`, so get those right first. Try the read-only commands before any control command, and stay next to the printer.

Then add `knowledge/printers/<name>.md`. Two limits: `review.py` expects relative extrusion (OrcaSlicer's default) and a bed whose corner is at 0,0.

## Your own sensors
A sensor is any command that prints a value. `status.py` runs each one, from the project folder:

```json
"sensors": {
  "Printer room humidity": "python tools/examples/home_assistant.py state sensor.office_humidity",
  "Dryer": "python my_sensors/dryer.py"
}
```

## A power switch
`printer.py power on|off` runs your commands and adds the safety checks (idle, nozzle at or below 50 °C):

```json
"power": {
  "status": "python tools/examples/home_assistant.py state switch.printer_plug",
  "on": "python tools/examples/home_assistant.py switch switch.printer_plug on",
  "off": "python tools/examples/home_assistant.py switch switch.printer_plug off"
}
```

The Home Assistant example needs `HA_URL` and `HA_TOKEN` in `.env`.

## Another model site
Only Thingiverse is built in, because it has a public API with free app tokens. **Read a site's terms first**: some forbid automated access. In `tools/models.py`, write a search, a detail and a comments function shaped like the `tv_` ones, and add them to `SITES`, `COMMENTS` and, if downloads need a login, `HEADERS`.

## Spotting failed prints
Not built in. One setup that works: the open-source [Obico ML server](https://github.com/TheSpaghettiDetective/obico-server) on your own network, fed camera pictures by Home Assistant while the printer prints, with a phone alert.

## Changing the tools
After a change to `cad.py`, `cadcheck.py` or library versions, run `python tools/cad.py selftest`. After a change to `slicer.py`, `review.py` or `mesh.py`, run `python tools/slicer.py check` and slice and review a model you know.
