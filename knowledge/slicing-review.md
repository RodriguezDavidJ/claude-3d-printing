# Slice review

How to judge `tools/review.py` output. Run it on every slice, then look at `side_xz.png`, `side_yz.png`, `issues.png` and the flagged `layer_NNN.png` images yourself before showing the user the slice. `--view` and `--cut 0` show what a number means: pink hangs in mid-air, yellow is support shut in by the part.

The thresholds are starting points, not measurements. Tune them with your own outcomes.

## Reading the numbers (all in mm² of 1 mm cells)
- [unverified] **floating** (walls printed over air): more than ~10 mm² in one spot needs support or a different orientation.
- [unverified] Up to ~10 mm² right at the edge of a support area is the support's XY gap. Ignore it.
- [unverified] **thin_gap** is a 1–4 layer air gap above a solid surface: a print-in-place clearance (handle, hinge). Expected in print-in-place designs. Check the layer image to confirm no support sits in it, because support there fuses the part.
- [unverified] **on_support** is part surface resting on support: it will be scarred and need removal. See supports.md.
- [unverified] Support above ~20 % of the extrusion path: try reorienting first.
- [unverified] **support.shut_in_pct** (support with the part all round it) above ~10 %: it can only come out through the ends, so look at it with `--cut 0` and try another orientation. `models/local-dust-cyclone` shows a bad case (54 %).
- [unverified] **air_skin**: a bottom surface printed over air above layer 1. Expect sag. Support it unless it's tiny.
- [unverified] **support_on_part**: support standing on the model instead of the bed. Expect scars and hard removal, and it's never OK inside a print-in-place gap.
- [unverified] **steep_overhang**: walls that step more than ~0.5 mm past the layer below (steeper than ~70°) with no support. They droop and look rough underneath. A few mm² at a chamfer near the bed is normal. Tens of mm² per layer needs support, even right at the bed edge.
- [unverified] **bridges.open_ended**: bridge lines whose end lands on nothing. That's a cantilevered shelf, not a bridge, and it will droop or fail. Any real amount needs support.
- [unverified] **bridges.longest_unsupported_span_mm** is the true span over air; `longest_lines_mm` is just line length. Judge spans with the bridge rule in slicing-decisions.md §3. A long span at the same z as a thin_gap is a print-in-place part lying over its clearance.
- [unverified] **floating** plus **steep_overhang** at the same layers, with `bridges` showing span 0, can be perimeter bridges across a window between posts, not a cantilever. Check the issues image for magenta along the rail between posts, and judge the span as a bridge.
- [unverified] **first_layer:** if `height_per_sqrt_area` is above ~3, the part is tall on a small footprint, with a risk of wobble or knock-off. Use a brim, or reorient.
- [unverified] `part_starts_z` above the first layer means the part sits entirely on supports.
- [unverified] `bounds_ok: false` means something prints off the bed (`printer.bed_mm` in config.json).

## What the review can't see
- [unverified] Print quality problems that aren't geometry: stringing, layer shifts, under-extrusion, warping, heat creep. A clean review means the slice is sound, not that the print will be perfect.
- [unverified] Whether the orientation suits the part's use (strength direction, visible faces). That's slicing-decisions.md.
- [unverified] The slicer refuses a part with no bed contact, sometimes with an error that gives no reason. If a slice fails that way, check `mesh.py info` for `bed_contact_mm2: 0`.
- [unverified] Cooling. Look at `side_xz.png` for a part that tapers to a small top: those layers get little time to cool and can come out rough (slicing-decisions.md §7).

## After the print
- [unverified] `review/report.json` is the prediction. When the user reports the outcome, compare: ask about anything it flagged (support removal, undersides, moving parts, fit), then raise or correct the matching claim here and cite the print.

## Also check
- [unverified] Settings the slice should show: PETG with supports, top Z 0.2–0.3 (supports.md); PETG with a brim, `brim_object_gap` 0.15–0.2 (slicing-decisions.md §5); on an enclosed printer, chamber heat for long PLA prints (materials.md).
- [unverified] That a designer's modifier really applied: compare filament weight with and without it, and look at a `review.py --layers` image inside its region.
