# Design rules

How to design a part of our own so it does its job. General rules only: a model's dimensions, their sources and its decisions live in its folder (`files/design.py`, `model.md`).
Orientation, supports, walls and infill: slicing-decisions.md. Gaps: fits.md. Library traps: cad-pitfalls.md.
This comes from other people's work and general engineering. Update the tags as your prints confirm or contradict it.

## What it must do
- [unverified] Start from use, for your own designs and downloads alike: how does each part go in, what holds it there (also upside down and knocked), how do you reach what's inside, what load does it take, how hot or wet does it get? A print can come out perfect and still be useless. In design.py each answer is a `need`.
- [unverified] Check how the real object behaves in use, not only its size: soft things squash, cables bend, batteries need taking out.
- [unverified] Looking right isn't working. In a 2026 benchmark, agents given only the requirements solved 1–3 of 46 mechanisms; with tools to test the behaviour, 19–22. ([FunCADBench](https://arxiv.org/html/2610.26861v1))
- [unverified] Passing every check isn't enough either. In another, about two thirds of the best agents' failed parts passed all the checks they could see and broke on loads they weren't shown, with almost nothing in reserve. Leave margin, and ask what hasn't been checked. ([CADAgentBench](https://arxiv.org/html/2612.06015))

## Measuring the real thing
- [practice] Ask the user only for sizes that change the design, as a numbered list that says exactly from where to where. Hole spacing measured edge to edge but used centre to centre has ruined a part. ([lessons](https://raw.githubusercontent.com/tamer-afifi/3d-print-design-skill/main/functional-3dprint-design/references/lessons-learned.md))
- [practice] Critical sizes: three readings. Use the largest for what goes inside the print, the smallest for what the print goes into. Measure at the thickest point, cables and bulges included. Re-measure if it's over 0.5 mm from the datasheet. ([protocol](https://raw.githubusercontent.com/tamer-afifi/3d-print-design-skill/main/functional-3dprint-design/references/measurement.md))
- [unverified] Calipers give size, photos give shape. For a curved or odd outline, take straight-on photos with a ruler in the same plane as the surface (off-plane read ~10 % wrong), trace them, then scale to the caliper sizes. A clip built from numbers alone had the wrong shape; the traced one fitted on the second print. ([digitaldias, Nov 2026](https://www.digitaldias.com/blog/2026-11-08-3d-print-replacement-part-from-photos/))
- [practice] Never invent a dimension. Every number is measured, from a spec, or a stated choice; a missing one is a question for the user. ([survey](https://github.com/luisg0nc/torno/issues/42))

## Strength
- [practice] Printed PLA yields at ~51 MPa along the layers and parts at ~17 MPa between them; PETG 47 and 18. So a load that pulls layers apart has about a third of the strength. PETG is softer (1.5 vs 2.3 GPa) but stretches further before it yields (5.1 % vs 2.9 %), so it suits snaps and clips. ([Prusament PLA](https://www.prusa3d.com/file/808277/prusament-pla-technical-data-sheet.pdf), [PETG](https://storage.googleapis.com/prusa3d-content-prod-14e8-wordpress-prusament-prod/2023/10/9f8d2165-tds_prusament-petg_n_en.pdf) datasheets; other brands differ)
- [practice] Lay loads along the layers. If one orientation can't suit every load, split the part. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] Thick sections and more walls beat ribs and infill, and cost little. Round inside corners where force turns: they concentrate stress. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] A snap arm strains by 1.5 × thickness × bend ÷ length². Allow ~70 % of the yield strain once, 60 % of that if opened often. Longer or thinner arms help most. `arm()` in design.py does this sum and the one for a loaded hook, on the exported shape. ([Bayer snap-fit guide](https://cdn.sparkfun.com/assets/home_page_posts/1/4/1/0/Plastic_Snap_fit_design.pdf))
- [practice] Print snap arms lying down; across the layers they break. Keep their travel small, add a stop, and leave a way to release them. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))

## Shape for printing
- [practice] Walls: at least 0.8 mm (two lines), 1.2 as a normal minimum, 1.6 or more where it carries load. ([additive-cad](https://github.com/AdditiveCraftsman/additive-cad))
- [unverified] A flat floor or roof is built from layers, not lines: two layers (0.4 mm) is the least, and it will be flexible and may show light. `cad.py check` allows it. ([text-to-cad](https://github.com/earthtojake/text-to-cad), its own figure)
- [practice] Chamfer edges that face the bed; fillet the upright ones. A fillet at the bed starts as a steep overhang. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] Sideways holes sag at the top: give large ones a teardrop or flat roof, or more clearance. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] The first layer spreads, so chamfer the rim of a hole that starts on the bed. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [unverified] Engraved 4, 6 and 8 leave islands too thin to print at small sizes. Letters: strokes of at least 0.6 mm. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [unverified] Chamfer both ends of a thread; otherwise it runs out in a feather edge.

## Holding parts together
- [unverified] A close fit holds nothing. Use a lip, snap, screw or trapped shape.
- [unverified] A round thing with a switch or knob needs something to stop it turning and no room to lift. Check it with `wont_turn`.
- [practice] Round press fits are unforgiving, since a round wall must stretch. Square or hex holes and crush ribs give way instead. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] If a size can't be trusted, make it adjustable: a slotted hole, a screw, a shim. ([Rahix](https://blog.rahix.de/design-for-3d-printing/))
- [practice] Screws: threaded inserts for joints opened often, a nut in a pocket for strength, screws straight into plastic for joints opened rarely. Insert holes differ by maker, so use its datasheet; the boss should be at least twice the insert's width. ([Embedded Computing](https://embeddedcomputing.com/application/industrial/machine-vision/3d-printed-fasteners-part-1-inserts))

## Getting it right in plastic
- [practice] Print the smallest piece that answers the riskiest question first, change one thing per print, and write the answer in fits.md so the next design starts from it. (Every workflow we found does this: [additive-cad](https://github.com/AdditiveCraftsman/additive-cad), [3d-print-design-skill](https://github.com/tamer-afifi/3d-print-design-skill), [Classmethod](https://dev.classmethod.jp/en/articles/summer-project-2026-claude-code-openscad-3dprint/))
- [practice] Test a fit in the same orientation as the final part: a hole that worked upright didn't when the part was turned on its side. ([Classmethod](https://dev.classmethod.jp/en/articles/summer-project-2026-claude-code-openscad-3dprint/))
- [practice] Trust measurements over pictures: in one test, renders caught none of the faults that would have ruined prints. ([ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/))
- [unverified] The checks can't see sag, warping, shrinkage, creep or wear. A part that passes is "checked, not printed".
