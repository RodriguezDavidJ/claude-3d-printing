# CAD pitfalls

Traps in build123d and its geometry engine (OpenCascade), and how to avoid them. Check syntax against the installed version with `tools/.cad-env/Scripts/python -c "import build123d, inspect; ..."`, not memory. Docs: https://build123d.readthedocs.io

## Silent faults (`cad.py check` catches these)
- [practice] Surfaces that only just touch can make a union drop a whole body and still report one solid. Let solids overlap by a few tenths instead. Threads are the classic case: sink the thread's root into the core. ([ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/); reproduced here, where the core vanished)
- [practice] Hollowing in one call (`offset` with an opening) can leave the lid on: a sealed box that is valid, one solid and the right size outside. Older Claude models handed one in as finished in 13 of 15 tries. The `void` check fails it; a hollow you do want is `voids=1`. ([252-part test](https://techdrawai.com/blog/claude-code-for-cad); reproduced here)
- [practice] `Box` and `Cylinder` are centred on the origin, so a bore as long as the part can cut only half of it. No automatic check sees this: declare a `line()` through every hole that matters. ([same test](https://techdrawai.com/blog/claude-code-for-cad); reproduced here)
- [practice] Cut well past the surface, not flush with it: flush cuts leave zero-thickness skins, and on a curved wall 0.1 mm past the middle still leaves one at the sides. ([ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/))
- [unverified] build123d's own `export_stl` makes round holes undersized at coarse settings: its tolerance is relative, and it reuses an older, coarser mesh. Let `cad.py check` write the files.

## Choosing the engine
- [unverified] Use build123d for anything that has to fit (seats, threads, holes, snaps), and mesh sculpting for fluted, twisted or blended surfaces: a fluted ball made as a spline loft took over 100 s to mesh, and warping a sphere took 0.01 s (our trial). Sculpted parts get no STEP file and can't be filleted afterwards, so cut the exact features last.
- [unverified] Hollow a sculpted shape by warping the inside with the same formula. A plain inner sphere left a 0.3 mm wall under the flutes (our trial).
- [unverified] Cut many holes in one go (`body - [a, b, c]`), not in a loop: each separate cut is checked on its own.

## Errors
- [practice] A fillet or chamfer that fails ("command not done") is usually too big for the wall or meets another one: two 3 mm fillets don't fit a 4 mm wall. `part.max_fillet(edges, 0.1, 20)` finds the limit to 0.1 mm (the default 10 tries can give up). Don't shrink it silently if the size was asked for. ([ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/))
- [practice] Select edges and faces by position, direction or size, never by index: the order changes when the model does. ([build123d docs](https://build123d.readthedocs.io/en/latest/how_to/topology_selection.html))
- [practice] Use one style per file. We use algebra mode (`a + b`, `a - b`, `Pos(...) * shape`), which can't be used inside a builder `with` block. ([build123d docs](https://build123d.readthedocs.io/en/latest/explanation/key_concepts_builder.html))
- [unverified] `fillet` and `chamfer` return a new object, so assign the result.
