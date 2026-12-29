# Supports

Support settings by material. Orientation and when to support at all: slicing-decisions.md §2–3.

- [unverified] 45–50° is a typical effective threshold. 30° is permissive and can leave moderate overhangs unsupported, especially in PETG, which sags more than PLA.
- [unverified] Top Z distance (gap between the support top and the part above it) is what controls how cleanly supports release. Bottom Z distance only matters for supports resting on the model, not the bed.
- [unverified] PLA at 0.2 mm layers: top Z distance 0.2–0.4 mm. 0.2 is adequate; 0.4 removes more easily.
- [practice] PETG top Z distance: 0.2–0.3 mm. PETG bonds hard to its supports, so start at the high end for large flat contacts, and go higher (at some cost to the underside) if they won't release. ([Flashforge PETG guide](https://wiki.flashforge.com/resource/pictures/filament/petg_usage_guide.pdf))
- [unverified] Think of top Z distance as a multiple of layer height: about 1.2–1.6×, where the low end supports better and the high end releases easier. Mostly PLA reports. A solid top interface (spacing 0) plus a low gap glued tree supports on for several users. ([r/OrcaSlicer thread](https://www.reddit.com/r/OrcaSlicer/comments/15yjz2a/best_tree_support_settings_ive_used/), community)
- [unverified] Some slicers round tree-support Z distances to whole layers.
- [unverified] The strongest fix for PETG supports is a PLA support interface: the two don't bond, so with 0 mm top Z, a solid interface and 2+ interface layers, supports pop off and undersides come out clean. It needs multi-material printing and adds 30 %–3× print time from swaps. ([Core Electronics test](https://core-electronics.com.au/guides/3d-printing/how-to-get-cleaner-3d-print-supports-with-pla-and-petg/))
