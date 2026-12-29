---
source: "local"
source_id: null
url: null
title: "Fit gauge (peg and holes)"
added: "2026-12-20"
files: ["design.py", "gauge.stl", "peg.stl"]
---

# Fit gauge

Shows which gap gives which fit with your printer and filament: a 6.0 mm peg and eight holes with 0.05 to 0.40 mm of gap per side, once upright and once sideways. The gap is the hole number × 0.05 mm; 1, 3, 5 and 7 are marked. Print one per filament.

It also shows how our own designs are written: every size has a source, and the checks at the end prove what the part must do. It comes with this project, so it's the one model that git doesn't ignore.

## Notes
- Print both parts as exported, with 3 walls and no supports. The sideways holes are meant to sag, since that is part of what they measure, so the support warning is expected.
- About 15 g of filament. It's low and wide, so it needs no brim (`--set brim_type=no_brim`).
- For each row, record the first hole the peg enters at all, the first it slides through freely, and the first that feels loose. With calipers, also the peg's diameter and one hole that slid.
- Put the results in the table in knowledge/fits.md, citing the print.
- It only tests a 6 mm round fit. Other sizes, square pins and snaps need their own test piece.
