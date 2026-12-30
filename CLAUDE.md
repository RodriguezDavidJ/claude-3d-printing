# 3D printing with Claude

Claude finds models, decides how to print them, slices, checks the slice, runs the printer, and keeps the records. The hard calls (orientation, supports, walls, infill, material) are the point: make them from evidence, and improve that evidence with every print.

@my-setup.md

**First run:** if `config.json` or `my-setup.md` is missing, follow SETUP.md before anything else.

## Layout
- `config.json`: printer, slicer, sensors, power switch. `my-setup.md`: the user, their room and filament. Both are private and ignored by git, like `models/` (except the fit gauge and dust cyclone that came with the project), `prints/` and `inbox/`.
- `models/<site>-<id>-<name>/` or `models/local-<name>/`: files/, images/, model.md (frontmatter + source snapshot + `## Notes`), source.json. **Never rename a model folder**; print records refer to it by name.
  Our own designs: `files/design.py` (every dimension with its source), which writes the STL/STEP files and `files/checks/`. Requirements and decisions go in model.md Notes, not in knowledge/.
- `prints/YYYY-MM-DD-<name>/`: print.md, the .3mf/G-code, and `review/` (slice check images + report.json).
  print.md frontmatter, one `key: JSON value` per line: `date` and `models` (list of model folder names) are required; `material`, `status` (`sliced` → `printed` → `reviewed`, or `failed` / `abandoned`), `outcome`, `settings`, `estimate`, `files` are optional.
- `knowledge/`: conclusions only, each claim tagged by its evidence (knowledge/README.md).
- `inbox/`: files dropped by hand. File them into models/ or prints/ and leave it empty.
- `.env`: secrets the user fills in. **Claude never opens it**, and never reads, types or stores a token.

## Tools
Each tool's `--help` or header has the details.
- `python tools/status.py`: run at the start of print work; reports what needs attention, plus any sensors in config.json.
- `python tools/models.py search "query"` / `show SITE:ID` / `fetch SITE:ID` / `comments SITE:ID [--match REGEX]`: Thingiverse. `comments` summarises hundreds of comments; use `--match 'tip|warp|snap'` for a specific worry. For other sites, read the page and its comments in a browser, and have the user download the file into `inbox/`. Make its model.md by hand, with the link, author and licence.
- `python tools/mesh.py orient|render|info FILE` / `rotate FILE --up X,Y,Z [--scale F] OUT.stl`: before slicing. Renders the model (overhangs red) and ranks orientations by support.
- `python tools/slicer.py slice MODEL --process NAME --filament NAME [--set key=value] --out DIR` / `list KIND --filter X` / `info FILE` / `check`. To weigh options, use `compare MODEL --process NAME --filament NAME --try "k=v k=v" --try base`: grams and time per variant.
- `python tools/bambu3mf.py IN.3mf OUTDIR [--scale F]`: turns a MakerWorld/Bambu 3MF into `<stem>-ready.3mf`, which `slicer.py` can slice with the designer's orientation, modifiers, per-object settings and painted supports kept. Slice that, not the STLs. It prints the designer's settings: decide each one listed under "designer changed" (pass it with `--set`, or say why not).
- `python tools/review.py FILE.gcode`: after slicing. Finds walls over air, steep overhangs, support contact, support shut in by the part, print-in-place gaps and open-ended bridges, and writes images and `report.json`. `--view` adds a 3D drawing of the print with unsupported parts in pink and shut-in support in yellow (`--turn DEG` to walk round it, `--cut 0` to cut it open): use it to show the user a problem.
- `python tools/cad.py check|look|section|selftest`: design our own models (build123d) and check that they do their job. How to write a design: the header of `tools/cadcheck.py`. `slicer.py` refuses an STL whose design fails or has changed since its check.
- `python tools/litho.py disc|preview|wedge`: photo → lithophane.
- `python tools/printer.py status|files|history|info|snapshot|download|power` (read-only), `light on|off`, and `upload|start|pause|resume|stop|power on|off` (control).

## A print, start to finish
1. `status.py`. Ask the user about any print still at `printed` with no outcome.
2. Find or receive the model. Read the designer's description **and the comments** for print notes, the designer's replies, and how it actually performs. Do this before recommending a model, not only before slicing.
3. **Confirm the filament with the user** (material, brand, colour), then **decide** orientation, supports, walls and infill with knowledge/slicing-decisions.md and knowledge/materials.md, using `mesh.py orient` and looking at its render yourself. Say the choice and why in a line or two.
4. Slice into a new `prints/` folder and write print.md (status `sliced`), with the reasons for the choices in its Notes.
5. **Check the slice:** run `review.py`, look at its images yourself, and judge it with knowledge/slicing-review.md. Tell the user what you checked and anything doubtful, with the image.
6. Wait for the user's go for this specific print.
7. **Bed check:** take a `snapshot` (light on) and look at it yourself, or ask the user to look. The bed must be clear. Say what the camera can't see.
8. `upload`, `start`. Ask the user to watch the first layers.
9. When it finishes, set status `printed` and ask how it came out; a photo helps, especially of undersides.
10. **Record the outcome:** compare what the user says with `review/report.json`, set status `reviewed` (or `failed` / `abandoned`), and update the matching knowledge claim (tag, cited print, threshold). This is how the guidance gets proven; don't skip it.

## Designing our own model
Comes before step 3 above. Read knowledge/design-rules.md and fits.md first, and search the web for how others solved the same kind of part.
1. Settle with the user what it must do, then ask for the sizes that matter. Don't guess.
2. Write `design.py`: first the `need` lines and the checks that prove them, with real objects as stand-ins, then the shape. For snaps, hinges, threads and inserts, look for a proven design before making one up, and cite it.
3. `cad.py check` until nothing fails. Look at the images yourself. Give a reason for each WARN, and close or tell the user each open NEED, NOT CHECKED and ASSUMED. Never drop or loosen a check to make it pass without saying so.
4. Print the smallest piece that tests the riskiest fit first (`coupon=True`), then the whole part.
5. Ask how it fits and works. Put gaps in the table in knowledge/fits.md. If the checks missed a fault, add it to `tools/cad_selftest.py`, then make a check catch it.

## Rules
- **Run printer control commands only after the user says go for that specific print or power change.** Never start a print on a bed nobody has checked.
- Follow the ventilation and safety rules in my-setup.md; don't suggest breaking them.
- Record settings from the slice output, never retyped from memory.
- Check technical claims with a web search and cite them.
- Take camera snapshots occasionally, not in a loop.
- Tool-written text files are UTF-8 (°, ²).
