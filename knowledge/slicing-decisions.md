# Slicing decisions

How to set up a print, in the order the decisions matter. Orientation outweighs every setting, so settle it first.
Tools: `mesh.py render` / `mesh.py orient` before slicing, `review.py` after (judged with slicing-review.md). A MakerWorld or Bambu 3MF goes through `bambu3mf.py` first: other slicers' command lines may reject it, and an STL export loses its painted supports and modifiers.

## 1. Know the part
- [practice] Decide what the part is for before choosing anything: looks only, takes load (which direction?), must fit something, or moves (print-in-place). Each answer changes the orientation and settings below.
- [practice] Read the designer's description and the comments/makes, whatever the site. They list fit problems, fused joints, real-world performance and the designer's own orientation and support choices.
- [unverified] Look at the model with `mesh.py render` before slicing. Jointed or print-in-place designs aren't obvious from a photo. `mesh.py orient` reporting `clearance_gap_mm2` > 0 means print-in-place gaps.

## 2. Orientation
- [practice] Layer bonds are the weak direction: loads across layers (pulling layers apart, or bending that opens them) fail first. PLA across layers is often quoted at roughly 50–70 % of in-plane strength, but Prusa's datasheets come to about a third (design-rules.md), so plan on that. Long parts that bend or get gripped (handles, hooks, clips, pegs, brackets) lie down so the layers run along them. ([rigid-prints guide](https://rigid-prints.pages.dev/design-guide/orientation-and-strength), [JawsTec](https://www.jawstec.com/?p=75605))
- [practice] Put the largest flat face on the bed: best adhesion, no support under it.
- [practice] Surface finish ranks: top surfaces best, side walls show layer lines, supported undersides worst. Keep the face people see, or a face that must fit, off the supports.
- [practice] Holes along Z come out round (often slightly undersized). Holes lying horizontal droop at the top unless they're small or teardrop-shaped. Put holes that need to be round, such as pin and screw holes, along Z when you can. ([Hubs design guide](https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/), [Zbotic](https://zbotic.in/3d-printing-overhangs-without-supports-bridging-tricks-that-actually-work/))
- [practice] Print-in-place designs keep the designer's orientation. The clearances only work in the orientation they were designed for.
- [practice] Least support is a tie-breaker, not the goal. `mesh.py orient` and the slicer's own auto-orient both rank orientations only by support and contact. Strength, finish and fit are judgement calls on top of that. ([OrcaSlicer auto-orient](https://www.orcaslicer.com/wiki/print_prepare/prepare_auto_orient) says to review its pick)
- [unverified] Example: for a long handle, `mesh.py orient` may prefer standing it on end, because that needs less support. But that puts layer lines across the grip, where it would snap if levered. Standing is fine for display; for anything handled, lay it down.
- [unverified] Tall on a small footprint (`height_per_sqrt_contact` above ~3): the nozzle can knock it over late in the print. Add a brim, or lie it down.

## 3. Supports
- [practice] Overhangs up to ~45° from vertical print without support; flatter needs support. OrcaSlicer's `support_threshold_angle` is measured from horizontal: support is made where the slope is *below* it. 45 means the usual 45° rule, and 30 supports only the flatter faces (see supports.md). ([Wevolver](https://www.wevolver.com/article/3d-print-overhang), [Hubs](https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/))
- [practice] Bridges, meaning flat spans between two supports such as hole ceilings or slots: up to ~10 mm prints clean in most filaments without support. Longer works in PLA with full cooling but sags more with length, and PETG sags sooner. Check a long bridge in the slice, and support it if it matters. ([Ultimaker](https://ultimaker.com/?p=4519), [33D](https://www.33d.ch/en/blog/3d-printing-design-rules-for-beginners-fdm-basic-c))
- [practice] Tree supports suit curved, organic and figurine shapes: few contact points and easier removal. Normal (grid) supports suit large flat undersides on mechanical parts. ([OrcaSlicer support wiki](https://www.orcaslicer.com/wiki/print_settings/support/support_settings_support), [printpal](https://printpal.io/wiki/supports-guide))
- [practice] "Build plate only" stops supports landing on the model, which avoids scars and supports fused into gaps. Overhangs with model below them are then left unsupported: check `review.py` floating.
- [practice] Keep supports out of holes, channels, hinge knuckles and print-in-place clearances. Inside, they're hard or impossible to remove and fuse moving parts. Use build-plate-only, a narrow-enough bridge, or reorient.
- [unverified] When the designer supported a spot, keep that support unless review.py shows the spot is clean without it. Comments saying "no supports needed" are weaker evidence: they may come from another material or scale.
- [unverified] Support enforcers and blockers can only be painted in the slicer's window. The command line can only set global support options.
- [unverified] Tiny red specks in `mesh.py render` on fillets right at the bed are edge droop. They don't need support.
- [practice] Supported faces need 2–3 interface layers for a clean underside, and top Z distance controls release (material-specific: supports.md).

## 4. Strength settings
- [practice] Walls do more for strength than infill under bending and tension. Use 2 walls for decorative parts and 3–4 for functional ones (1.2–1.6 mm with a 0.4 nozzle). Add walls before infill. ([All3DP shells](https://all3dp.com/2/3d-printing-shells-all-you-need-to-know/), [hex-3d-gon](https://hex-3d-gon.pages.dev/lessons/strength-002))
- [practice] Infill: 10–15 % decorative, 15–25 % general functional, 30–40 % strong. Above ~50 % rarely adds useful strength, except for full stiffness or compression. Use gyroid or cubic as the general pattern, grid or rectilinear for speed, lightning only for display parts. ([printpal](https://printpal.io/wiki/infill-patterns-and-density), [Qidi](https://qidi3d.com/en-br/blogs/news/3d-printing-infill-patterns-and-density-guide))
- [practice] Screw holes, inserts and clamped areas: more walls (4+) give the screw solid plastic to bite into.
- [practice] Layer height barely changes strength. 0.20 mm is the default; use 0.12–0.16 for fine detail and gentle curved tops, and 0.28 for quick drafts.
- [unverified] For parts under clamping or stress, prefer the slicer's Strength profile over Standard at the same layer height.

## 5. Adhesion and first layer
- [practice] Brim: for small footprints, tall-and-narrow parts, sharp corners, and warp-prone material. If the brim doesn't join the part, elephant-foot compensation is too high. ([Prusa](https://help.prusa3d.com/article/elephant-foot-compensation_114492), [Bambu](https://wiki.bambulab.com/en/software/bambu-studio/parameter/elephant-foot), [OrcaSlicer brim](https://www.orcaslicer.com/wiki/print_settings/others/others_settings_brim))
- [unverified] PETG brims can weld to the part at a small `brim_object_gap` (0.1 mm in some presets). Forum reports put 0.15–0.2 mm as releasing cleanly while still holding; a larger gap comes off easier and holds less. ([OrcaSlicer brim](https://www.orcaslicer.com/wiki/print_settings/others/others_settings_brim), [Bambu forum](https://forum.bambulab.com/t/gap-between-object-and-brim/19694))
- [practice] `auto_brim` chooses the width from the part's height and footprint, speed and material, and assumes twice the brim for PETG. It can add one the part doesn't need, so look at the first layer and set `--set brim_type=no_brim` for a wide, low part. ([OrcaSlicer brim](https://www.orcaslicer.com/wiki/print_settings/others/others_settings_brim))
- [practice] Elephant foot (a squashed, widened first layer) can fuse print-in-place gaps that sit right at the bed. Clearances on layer 1 are the most likely to fuse.

## 6. Fit and moving parts
Clearances, what has fitted in which material, and scaling: fits.md.

## 7. Material and surface finish
- [practice] PLA softens around 55–60 °C, so not for hot cars or near heat. It's stiff, but creeps under constant load. PETG is good to ~70–80 °C and tougher, but it strings, bridges worse and bonds hard to its supports. For loaded parts in a hot car, use ASA/ABS, with proper ventilation. ([All3DP Tg](https://all3dp.com/2/pla-petg-glass-transition-temperature-3d-printing/), [JLC PETG](https://jlc3dp.com/blog/petg-temperature-resistance))
- [practice] Parts that taper to a small top (a point, a thin spire) can come out rough there: each layer has too little time to cool before the next one lands. If the top matters, print two copies at once so the nozzle leaves each layer, raise the minimum layer time, or use more fan in PLA. In PETG more fan weakens layer bonds, so prefer the second copy. ([Polymaker](https://wiki.polymaker.com/printing-tips/common-printing-issues/ugly-tops-of-prints-or-ugly-thin-prints))
- [practice] Smooth round walls show the Z seam as a line, since there's no corner to hide it in. Options: `seam_position=back` to put it on the less-seen side, or a scarf seam, which is made for smooth curved walls (`seam_slope_type=external`). ([OrcaSlicer seam wiki](https://www.orcaslicer.com/wiki/print_settings/quality/quality_settings_seam))
See materials.md for temperatures, drying and chamber heat, and supports.md for PETG support release.
