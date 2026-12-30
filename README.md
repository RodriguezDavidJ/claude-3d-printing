# 3D printing with Claude

A project folder that turns [Claude Code](https://claude.com/claude-code) into a 3D printing assistant. It finds or designs a model, decides how to print it, checks the slice, runs the printer, and learns from the result.

**I built this for my own Elegoo Centauri Carbon, and I'm sharing it in case it's useful to you.** Use all of it or just the parts you like. It comes as is, and [what you do with your printer is your responsibility](#safety-and-responsibility).

![Three cutaways of a sliced dust cyclone. Upright: the tube inside starts in mid-air. With supports: the inside is packed with them, 267 g. Upside down: nothing to support, 126 g.](docs/dust-cyclone.jpg)

*One part, sliced three ways and cut open by the slice check. Pink starts in mid-air. Yellow is support shut in by the part.*

## Things to ask it
- "Find a marble run that doesn't jam, and print it."
- "Design a bracket that holds this charger under my desk."
- "If I print this with supports, will I be able to get them out?"
- "Turn this photo into a lithophane for a night light."
- "The corners lifted on that last one. What do we change?"

## What it does
- **Finds models**, and reads the comments for what the listing leaves out.
- **Designs parts** in code with [build123d](https://github.com/gumyr/build123d), and tests fits, clearances, snap arms and assembly before slicing.
- **Checks the slice** for walls in mid-air, drooping overhangs, trapped supports and bridges that end on nothing.
- **Runs the printer** once you say go.
- **Keeps score.** Every printing rule is tagged as proven, published or a guess, and your prints update the tags.
- **Makes lithophanes** from photos, and shows how they'll look lit before you print:

![Left: a sliced round lithophane of mountains and fir trees. Right: the same disc simulated with a light behind it.](docs/lithophane.jpg)

## Start
You need Claude Code, Python 3.12 or newer, and OrcaSlicer or ElegooSlicer.

1. Download or clone this folder and open it in Claude Code.
2. Say "set this up". Claude asks about your printer, room and filament, then slices a test cube ([SETUP.md](SETUP.md)).
3. Ask for something. With no printer, try "slice the [dust cyclone](models/local-dust-cyclone/model.md) both ways up and show me the difference".

Before designing parts that fit together, print the [fit gauge](models/local-fit-gauge/model.md) once per filament. Your settings, models, prints and tokens stay out of git.

## Status
| | |
|---|---|
| Printer control | Elegoo Centauri Carbon, firmware V1.1.29 only. Upload, start, pause and stop were reorganised for this release and haven't been run since, so stay next to it the first time |
| Other printers | Everything but remote control should work if OrcaSlicer has a preset. Test cubes sliced for 20 printers from 10 brands; none were printed |
| Slicer | ElegooSlicer 1.5.3.5 and OrcaSlicer 2.5.5 |
| Computer | Windows 11, Python 3.13. macOS and Linux are untested |
| Model sites | Thingiverse. For others, download by hand into `inbox/` |
| Colours | One filament per print |
| Pictures above | Drawn from real slices. Neither part has been printed |

## Safety and responsibility
You're responsible for your printer, for what you print, and for printing it safely. Claude and these tools can be wrong, and I'm not liable for damage, injury or failed prints.

- Keep Claude Code's permission prompts on for `tools/printer.py`. Claude is told to ask before every print and check the bed, but that's an instruction, not a lock.
- Watch the first layers.
- Don't leave a print running where a fire would go unnoticed.

## Make it yours
[docs/extending.md](docs/extending.md) covers other printers, sensors, power switches and model sites. Printer adapters are welcome: say which printer and firmware you tested.

## Licence and credits
[Apache 2.0](LICENSE). Upload and start on the Centauri Carbon follow [pycentauri](https://github.com/bjan/pycentauri). The thumbnail idea comes from [text-to-cad](https://github.com/earthtojake/text-to-cad). Printing rules link their sources.

Not affiliated with Elegoo, Anthropic, OrcaSlicer or Thingiverse.
