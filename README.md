# 3D printing with Claude

A project folder that turns [Claude Code](https://claude.com/claude-code) into a 3D printing assistant: it finds a model, decides how to print it, slices it, checks the slice, runs the printer, and learns from how the print came out.

There are other tools that let an AI design a part or press print. This one is about the judgement in between:

![Side view of a sliced T-shaped part. The undersides of both arms are pink: they would be printed over thin air.](docs/slice-check.png)

*A slice check, seen from the front. Pink would be printed over thin air, so this T needs support or another orientation.*

- **It checks the sliced G-code before anything is printed.** `review.py` reads the toolpaths and finds walls over thin air, drooping overhangs, supports that will fuse to the part, and bridges that end on nothing. It draws them, so both of you can look.
- **It reads the comments, not just the listing**, so "tips over when loaded" turns up before you print it.
- **It keeps score.** Every rule it uses is tagged with its evidence: your own prints, documented practice, or a guess. After each print you say how it went, and the rule is confirmed or corrected.
- **It won't print a part it designed until the checks pass.** Fits, clearances, snap arms, walls and assembly are tested on the exported file.

## Status
Made for one Elegoo Centauri Carbon and used for real prints on it. Shared as it is, in case it's useful.

| | |
|---|---|
| Printer control | Elegoo Centauri Carbon, firmware V1.1.29 only. Newer firmware is untested. The commands were moved into an adapter for this release; since then only the read-only ones have been run on a printer, so stay next to it the first time |
| Other printers | Everything except remote control should work if OrcaSlicer has a preset. Test cubes sliced for 20 printers from 10 brands, and the slice check was tried on one Bambu Lab P1S slice. Nothing was printed on them |
| Slicer | ElegooSlicer 1.5.3.5 and OrcaSlicer 2.5.5. OrcaSlicer 2.3.1 slices, but crashes while writing the 3MF |
| Computer | Windows 11 with Python 3.13. The macOS and Linux paths are written but untested |
| Model sites | Thingiverse. For others, download by hand into `inbox/` |
| Colours | One filament per print |

## Start
You need Claude Code, Python 3.12 or newer, and OrcaSlicer or ElegooSlicer.

1. Download or clone this folder and open it in Claude Code.
2. Say "set this up". Claude follows [SETUP.md](SETUP.md): it asks about your printer, room and filament, writes `config.json` and `my-setup.md`, and slices a test cube.
3. Ask for something: "find me a cable clip for a 6 mm cable and print it in PETG".
4. Before designing parts that must fit together, print the [fit gauge](models/local-fit-gauge/model.md) once per filament. It shows which gap gives which fit on your printer.

Your settings, models, print history and tokens stay out of git.

## Safety
A 3D printer is a heater that runs for hours. Claude is told to ask before every print and to check that the bed is clear, but those are instructions, not a lock: keep Claude Code's permission prompts on for `tools/printer.py`, watch the first layers, and don't leave a print alone in a place where a fire would go unnoticed.

## Make it yours
[docs/extending.md](docs/extending.md) covers adding a printer, your own sensors, a power switch and model sites. Adapters for other printers are welcome, with the printer and firmware you tested. The rules in `knowledge/` start from published guides; let your own prints correct them.

## Licence and credits
[Apache 2.0](LICENSE). Upload and start on the Centauri Carbon follow [pycentauri](https://github.com/bjan/pycentauri). Parts are designed with [build123d](https://github.com/gumyr/build123d). The thumbnail idea comes from [text-to-cad](https://github.com/earthtojake/text-to-cad). Sources for each printing rule are linked where it's stated.

Not affiliated with Elegoo, Anthropic, OrcaSlicer or Thingiverse.
