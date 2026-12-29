# Lithophanes

Make the model with `tools/litho.py` (see its header). Keep generated ones in `models/local-litho-<name>/`, with the source photo in images/ and the STL, preview and settings JSON in files/. Copy the litho.py settings into print.md so outcomes can be tied back to them.

## Model
- [practice] Crop tight on the subject, use grayscale and lift the contrast a little. Busy backgrounds turn to mush at small sizes. Judge the result under its real light, not room light. ([QIDI](https://qidi3d.com/blogs/print-lab/3d-printed-lithophanes-technical-guide), [3daistudio](https://www.3daistudio.com/blog/how-to-make-a-lithophane))
- [unverified] Start with the default processing (auto-contrast only). Extra contrast and sharpening are for flat or dull photos; on a well-lit portrait they can bring out skin texture.
- [unverified] Choose a photo with the whole face clear and little plain white around it.
- [practice] White PLA thickness: about 0.8 mm minimum (thinner risks holes or breakage) and 3.0–3.2 mm maximum. With a dim light, a thick maximum reads as flat black. ([madegooddesigns](https://madegooddesigns.com/tools/lithophane-maker/), [facfox](https://facfox.com/docs/kb/3d-printed-lithophane-turn-your-art-and-photos-into-lithophanes))
- [practice] Light falls off exponentially with thickness (Beer–Lambert), so a thickness that is linear in brightness darkens mid-tones. litho.py defaults to the log mapping. ([UT paper](https://utw10945.utweb.utexas.edu/sites/default/files/2014-069-Yuan.pdf), [Ultimaker](https://support.ultimaker.com/articles/Knowledge/000002923), [All3DP](https://all3dp.com/2/llithophane-cura-settings/))
- [unverified] Light through 1 mm of white PLA (`--t1`): published figures run from ~27 % to ~50 %, and brand and pigment load vary a lot. litho.py defaults to 0.4. Each filament gets its own entry in `tools/litho_filaments.json` (`--filament KEY`); measure it with `litho.py wedge`. ([uscalculators](https://uscalculators.com/3d-printing/lithophane-thickness-calculator/), [3DToolDeck](https://3dtooldeck.com/tools/lithophane-generator))
- [unverified] A casual phone photo of the wedge can't calibrate t1: phone tone-mapping and front light compress it. Put the light right behind the strip and fix the camera's exposure; otherwise judge a real disc.
- [unverified] Try the relief side toward the viewer and the flat side toward the light first: the light spreads in the flat back, and the relief, being nearest the eye, stays sharp. `--mirror` is for the other way round.
- [practice] Some web lithophane makers process photos on their own servers. litho.py works on your PC, so prefer it for private photos.

## Print
- [practice] Print upright (standing on edge) with 0.1–0.12 mm layers, so detail comes from layer height rather than nozzle width. Use a brim and small supports at the base for round discs, at 30–45 mm/s. ([ItsLitho](https://itslitho.com/?p=3848), [QIDI](https://qidi3d.com/blogs/print-lab/3d-printed-lithophanes-technical-guide))
- [practice] Use 100 % infill (or many walls and 0 % infill). 99 % can leave gaps that show as a moiré pattern when lit. Turn off thin-wall detection. ([ItsLitho](https://itslitho.com/?p=3848), [QIDI](https://qidi3d.com/blogs/print-lab/3d-printed-lithophanes-technical-guide))

## Material and light
- [practice] Standard white PLA is the default. PETG lets more light through but strings and gives a softer image. Matte PLA's filler lowers transmission. ([Prusa forum](https://forum.prusa3d.com/forum/english-forum-general-discussion-announcements-and-releases/lithophanes-in-petg), [QIDI](https://qidi3d.com/blogs/print-lab/3d-printed-lithophanes-technical-guide))
- [unverified] A light below the disc, rather than behind it, gives a brighter bottom (a hotspot). Fixes: a thin white diffuser over the light, a white or foil lining, or a brightness ramp in the image. ([All3DP lamp](https://all3dp.com/2/3d-printed-lithophane-lamp/))
