---
source: "local"
source_id: null
url: null
title: "Dust cyclone (slice check example)"
added: "2026-12-29"
files: ["design.py", "cyclone.stl"]
---

# Dust cyclone

Goes between a hose and a vacuum, on top of a bucket. Air spins round the inside, dust drops into the bucket, and the air leaves through the tube in the middle.

It shows why orientation matters. The STL is the right way up for printing, on its lid. To see the wrong way, turn it over with `mesh.py rotate cyclone.stl --up 0,0,-1 upright.stl`, slice it with and without supports, and run `review.py FILE.gcode --cut 0` on each.

| 0.20 mm preset, Centauri Carbon | Time | Plastic | Slice check |
|---|---|---|---|
| Upright | 2 h 45 min | 125 g | 475 mm² in mid-air |
| Upright, with supports | 5 h 44 min | 267 g | 49 % of the path is support, 54 % of it shut in |
| On its lid | 2 h 43 min | 126 g | Nothing |

## Notes
- Not printed or tested with a vacuum.
- Made for a 32 mm hose end. Measure yours and change `HOSE`. The inlet's roof is pointed so that it prints without support, so tape over the gap it leaves above the hose.
- The collar goes through a 36 mm hole in the bucket's lid and the foot rests on it. Seal it with hot glue or tape. Use a stiff bucket: a blocked hose can crush a soft one.
- The design check still warns about 5 cm³ of support. That's 45° faces right at its limit; the slice check finds nothing to support.
