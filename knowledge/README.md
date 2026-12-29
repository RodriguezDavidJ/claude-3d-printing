# Knowledge

Conclusions only. Each claim is a bullet (or a table row in `fits.md`) with one tag:
- `[verified]`: confirmed by more than one of your prints. Cite them (`prints/<folder>`).
- `[tried-once]`: seen on one of your prints. Cite it.
- `[practice]`: widely documented good practice, with a source link.
- `[unverified]`: a single source, an anecdote or a judgement call.

`tools/status.py` flags claims with no tag, `[verified]`/`[tried-once]` claims that cite no print folder, and citations of folders that don't exist.

Everything here to begin with comes from published guides or is a judgement call, because results from someone else's printer and filament may not hold for yours. When one of your prints confirms or contradicts a claim, change its tag and cite the print. Your own result beats a guide. Delete claims that turn out wrong; don't keep them as history.

Keep it general. Anything about one model (sizes, decisions, what's left to try) goes in that model's folder.

Preparing a print: `slicing-decisions.md`, then `slicing-review.md` after slicing. Designing a part: `design-rules.md`, `fits.md`, `cad-pitfalls.md`. Your printer: `printers/<adapter>.md`.
