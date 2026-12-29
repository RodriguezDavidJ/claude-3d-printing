# Fits

Gaps that work between printed parts, and between prints and real objects, by material. General results only: the sizes of a particular model live in its own folder.
Use when designing a fit (a `dim` source in design.py can point here) or judging someone else's. Say per side or total, every time.

## Gaps by material
`d.fit(kind, hole, pin, size, shape)` in design.py reads this table: the row for this brand, then this material, then any. Gap per side in mm; "upright" means the hole's axis is vertical as printed. "pin" says what goes in the hole: a printed part, or a real object measured with calipers. "tested" is the size and shape tried. `d.fit` marks a gap ASSUMED unless a row for this material was tested with the same shape, at between half and twice this size.

**Gaps differ by printer and filament, so measure yours.** The table starts with general figures only. Print `models/local-fit-gauge` once per material (a 6 mm peg and holes from 0.05 to 0.40 mm per side, upright and sideways) and add what you find as `tried-once` rows citing the print, for example:

`| PETG | slide | upright | printed | 6 round | <gap> | tried-once | peg slid freely (prints/<folder>) |`

A changed gap makes the designs that used it stale, so they get checked again before slicing.

| material | fit | hole | pin | tested | gap | tag | evidence |
|---|---|---|---|---|---|---|---|
| any | press | any | any | - | 0.05 | unverified | guides give 0.0 to 0.1; round press fits are unreliable (design-rules.md) |
| any | snug | any | any | - | 0.15 | unverified | guides give 0.1 to 0.2 |
| any | slide | any | any | - | 0.25 | practice | guides give 0.2 to 0.3 (see below) |
| any | loose | any | any | - | 0.40 | unverified | guides give 0.25 to 0.5 |
| any | print-in-place | any | any | - | 0.40 | practice | 0.3 to 0.5 (see below) |

## Starting points
- [practice] Typical clearances with a 0.4 nozzle: ~0.2–0.3 mm per side for parts that slide together, ~0.3–0.5 mm for print-in-place joints. Guides disagree on per-side vs. diameter, so check what the designer meant. ([hex-3d-gon hinges](https://hex-3d-gon.pages.dev/lessons/tolerance-005), [Sovol](https://www.sovol3d.com/blogs/news/fdm-3d-printing-tolerances-clearances-how-to-design-parts-that-fit), [Snapmaker](https://www.snapmaker.com/blog/3d-printing-tolerances), [OrcaSlicer](https://www.orcaslicer.com/wiki/calibration/tolerance_calib))
- [practice] For a new kind of fit, print a small piece cut from the real part (`coupon=True` in design.py) and correct the gap from that, one change per print. ([design-to-print case study](https://dominic-boettger.com/blog/3d-printed-case-with-claude-code-openscad/))

## Good to know
- [unverified] A printed pin and a real one need different gaps, because printed pins and holes both come out off their drawn size. Measure your gauge's peg with calipers and add the difference for real objects (`pin` = `real`).
- [unverified] PETG usually needs a wider gap than PLA for the same fit: guides run 0.3–0.5 mm for PETG against 0.2 mm for PLA. ([Prusa forum](https://forum.prusa3d.com/forum/english-forum-original-prusa-i3-mk4s-general-discussion-announcements-and-releases/dimensions-in-pla-vs-petg), [rigid-prints](https://rigid-prints.pages.dev/design-guide/tolerances-and-fits))

## Scaling
- [practice] Scaling a model scales its clearances, walls and holes too. Don't scale print-in-place or snap-fit designs; scaling down can fuse the joints and thin the walls below 2 perimeters. Scaling up keeps overhang angles, so a support-free design stays support-free, but check holes, channels and fittings, and reprint mating parts at the same scale.
