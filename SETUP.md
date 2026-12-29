# Setup

For Claude to follow with the user on the first run, or for you to do by hand. Ask only what you can't find out yourself, a few questions at a time.

1. **Python 3.12 or newer** and an OrcaSlicer-based slicer: [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) 2.5 or newer, or ElegooSlicer. Then `python -m pip install numpy pillow` (slice pictures and lithophanes).
2. **`config.json`:** copy `config.example.json` and change:
   - `printer.adapter`: `centauri_carbon`, or `none` for any other printer. With `none` everything works except `printer.py`; copy the G-code over by hand. To write an adapter: docs/extending.md.
   - `printer.address`: the printer's IP address (on its network screen, or in the router). Give it a fixed address in the router.
   - `printer.bed_mm`: print volume, x, y, z.
   - `slicer.app`: `elegoo` or `orca`.
   - `slicer.printer`, `process`, `filament`: preset names exactly as the slicer has them. Find them with `python tools/slicer.py list machine --filter "<printer>"`, then `list process` and `list filament`. The last two are only used for the test slice.
   - `slicer.bed_type`: `Textured PEI Plate`, `High Temp Plate` (smooth PEI), `Cool Plate` or `Engineering Plate`.
   - `slicer.paths`: only if the slicer isn't in its normal folder, and always on Linux: `{"orca": {"exe": "...", "profiles": ".../resources/profiles", "user": ".../OrcaSlicer/user"}}`.
   - `sensors` and `power` (optional): commands of your own. docs/extending.md has examples.
3. **`my-setup.md`:** copy `my-setup.example.md` and fill it in from the user's answers. Ask where the printer stands and how the room is ventilated.
4. **`.env`** (optional): the user copies `.env.example` and fills in a Thingiverse token themselves. Claude doesn't open this file.
5. **Test:** `python tools/config.py` (no problems), then `python tools/slicer.py check` (slices a cube; run it again after a slicer update), then `python tools/printer.py status` and `snapshot`.
6. **Designing parts** (optional, about 1 GB): run the commands at the top of `tools/cad-requirements.txt`, then `python tools/cad.py selftest`. Suggest printing `models/local-fit-gauge` before the first part that must fit something: knowledge/fits.md starts with general figures only.
7. **Another printer than the Centauri Carbon:** start `knowledge/printers/<adapter>.md` with its quirks as you find them.
