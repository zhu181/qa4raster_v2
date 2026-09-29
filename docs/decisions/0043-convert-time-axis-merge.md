---
status: ACCEPTED
date: 2026-09-27
source-of-truth: specs/SPEC-convert.md § Resolved Decisions #11 and rev I
---

# ADR-0043: `convert` gains a time-axis merge so archives can be built in slices

## Context

`convert` materialises one whole `(T, N)` array per variable before it
writes anything. `write_dataset_zarr` receives fully-realised arrays
(`tools/convert/src/next_qa4raster_convert/writer.py:69`), and the
readers hold a full `(T, H, W)` source cube *plus* every decoded
timestep while they build it. Peak RSS is therefore linear in `T` and
independent of how much disk is free.

Measured on the campaign machine at `N = 1 608 531` land pixels
(`docs/intent/full-archive-validation-campaign.md`):

| product | `peak ≈ intercept + slope·T` MB | at `T = 365` |
|---|---|---|
| NSMC (`envi_bsq`) | `936 + 74.2·T` | 28.0 GB |
| FY-3 (`geotiff_strip`) | `397 + 62.7·T` | 23.3 GB |
| SMAP (`hdf5_smap`) | `539 + 132.6·T` | 48.9 GB |

> **Correction (Task 104, 2026-09-30).** The SMAP row does not hold at
> `T = 365` and the "yearly SMAP convert does not fit" conclusion drawn
> from it below is **wrong**. The fit is sound at small `T` — it predicts
> 1 202 MB at `T = 5` against 1 207.2 MB observed — but a full year
> converts and publishes. The measured figures, the method, and the
> corrections log are in
> [`docs/performance-envelope.md`](../performance-envelope.md); read that
> rather than this table for planning. The NSMC and FY-3 rows have not
> been re-measured and stand, with NSMC's model ~15% conservative
> against the 14-year campaign's 24 304.9 MB peak. **The decision below
> is unaffected** — `merge` is still what lets the campaign span an
> archive, and a yearly convert that fits is not the same as one that
> can span fifteen years.

Against ~25 GB usable on a 32 GB machine, a plain **yearly** NSMC or SMAP
convert does not fit — let alone a multi-year one.

There is no escape hatch. `write_dataset_zarr` begins with
`rmtree` + `mkdir` on `<output>.tmp` (`writer.py:112-124`) and
`write_sparse_dataset_zarr` does the same (`writer.py:275-278`), so a
second convert into the same output *replaces* rather than extends. The
CLI registers exactly one subcommand, `convert` (`cli.py:30-32`). There
is no concat utility anywhere in the repo.

The consequence is a hard ceiling on the science: the four campaign
shapes need windows from 3 to 15 years, and intervals that long cannot be
converted at all on this hardware. That ceiling — not the metric kernel,
which is already fast — is what blocks multi-year validation.

## Decision

**Add a `merge` subcommand to `convert` that concatenates two or more
stores of the same dataset along the time axis, and rely on it to build
archive-spanning stores out of memory-bounded slices.**

- **Surface:** `next_qa4raster_convert merge --config <merge.json>`,
  registering as a sibling subparser to `convert` in `cli.py`, with the
  same `--dry-run` contract and an `--overwrite` guard on the output. The
  config envelope is versioned and minimal:

  ```json
  {
    "version": 1,
    "inputs": [".../nsmc_2017q1.zarr", ".../nsmc_2017q2.zarr",
               ".../nsmc_2017q3.zarr", ".../nsmc_2017q4.zarr"],
    "output": ".../nsmc_2017.zarr",
    "chunk_hint_pixels": 256
  }
  ```

  `inputs` requires **two or more** paths (one is a copy, not a merge);
  `chunk_hint_pixels` is optional and defaults to the inputs' common
  `.q4r/chunk_hint.json` value, erroring if they disagree. **Input list
  order is not significant** — the merged axis is the sorted
  concatenation of timestamps either way, so a mis-ordered list cannot
  produce a mis-ordered store.
- **Slices are the unit of work.** The campaign converts in ~90-day
  windows (peak 6–13 GB, see the table above) and merges four of them
  into a yearly store. `merge` is what makes the slice size a *free
  parameter*: it can be chosen purely to bound memory, with no effect on
  the final store.
- **Enforced preconditions**, each an error rather than a silent repair:
  all inputs belonging to one dataset (same `dataset.short_name` in
  `.q4r/source.json`); identical spatial axis across inputs
  (`land_pixel_id`, `lat`, `lon`, `gpi` element-wise equal); strictly
  disjoint, individually sorted time axes; identical variables and
  `dtype`; all inputs the same output form (dense or sparse, never
  mixed).
- **A copy, not a recompute.** Values are bit-identical to a single
  convert of the same window, and the merged store's chunk shape is
  recomputed from the *merged* `n_t` — which is what a direct convert
  would have chosen. This is the property that lets every downstream
  stage treat a merged store as if it had been produced in one shot.
- **Atomic publish**, reusing writer.py's `_publish` discipline
  (`writer.py:447`): `<output>.tmp` then rename, with the `*.old`
  shuffle that restores the previous store if the second rename fails.
  An existing `output` is an **error unless `--overwrite`**, matching
  `validate`'s refusal to clobber a result store; `output` must also
  differ from every input, and may not nest inside one.
- **Streaming, so memory is not the point of the operation.** One data
  chunk is `365 × 256 × 8 B ≈ 0.75 MiB` (`writer.py:43,135,296`), so a
  merge streams chunk tiles and peaks at roughly that plus the `O(N)`
  coordinate arrays.
- **`convert` itself is untouched.** Its single-window behaviour, the
  on-disk layout, and every existing sidecar contract stay as they are.
  A store produced by `convert` alone remains valid; `merge` is purely
  additive.

## Alternatives considered

### Make the readers stream, and drop the merge step entirely

- Pros: removes the ceiling at its source rather than working around it;
  no extra CLI surface, no intermediate stores, no new failure mode. The
  merged store would also be produced in a single pass.
- Cons: it is a refactor of **all four** readers (`envi_bsq`,
  `geotiff_strip`, `hdf5_smap`, `ismn_stm`), each of which currently
  decodes a whole window into a list before pivoting. It also
  **serialises** a product's multi-year convert into one process, where
  slicing runs 8 slices concurrently on 8 cores. The campaign's goal is
  moderate speed on one machine, so losing that parallelism is a real
  cost, not a theoretical one.
- **Rejected by the user in favour of merge.** It is the better end
  state and may still happen later; it is not the cheapest way to
  unblock the campaign, and it is strictly more code.

### Convert fewer, larger slices and accept the memory

- Pros: no new code at all.
- Cons: does not fit. A single year of NSMC (28.0 GB) and SMAP
  (48.9 GB) already exceed usable RAM; a 2010–2024 NSMC store is
  ~275 GB. No slice size makes a 15-year store fit.
- Rejected: physically impossible on this hardware.

### Validate slice-by-slice and never build a multi-year store

- Pros: needs no merge; each 90-day validate fits easily.
- Cons: **the result would be wrong for the question being asked.**
  Metrics are not decomposable over time — one cannot average four
  quarterly Pearson correlations into an annual one, and Theil-Sen
  stability, bias and RMSD all depend on the full series. Reporting
  per-quarter figures as if they were annual ones would be a silent
  scientific error, which is worse than a missing feature.
- Rejected. Per-slice validation stays available for diagnostics, but it
  cannot substitute for the annual store.

### Append in place: let `convert` extend an existing output

- Pros: one store, no intermediate files, no merge CLI.
- Cons: requires `convert` to know the existing store's time axis and
  spatial axis, to seek and rewrite the `time` array, and to extend N
  arrays in place — and zarr arrays are not cheaply resizable along a
  dimension once written. It also converts an atomic "write a new store"
  operation into a mutating one, so a failed append corrupts a store that
  was previously good. The `rmtree` + `mkdir` + atomic publish design
  exists precisely to avoid that class of failure.
- Rejected: mutating reads far worse than an additive separate verb.

### Delegate to `xarray` / `dask` concatenation

- Pros: `xr.concat` over the time dimension is one line and well tested.
- Cons: a new dependency (`AGENTS.md` "Ask first") for a job that is a
  chunk copy; it would also have to re-establish the atomic-publish and
  sidecar contracts that `convert` already owns, and zarr v3 support
  across those libraries is a moving target.
- Rejected: the operations are a chunk copy and an equality check. The
  dependency is not earned.

## Consequences

- Positive: **the campaign becomes possible.** Windows of 3–15 years can
  now be converted on a 32 GB machine, because slice size — not total
  `T` — sets peak memory.
- Positive: **slicing keeps the parallelism.** Slices are independent
  processes, so the machine's 8 cores stay busy; a streaming-reader
  rewrite would have made each product's multi-year convert serial.
- Positive: it is the small change. No reader is touched, no on-disk
  contract moves, and `convert`'s tests continue to pin exactly what they
  pinned before.
- Positive: the same verb serves every product, because the contract is
  stated in terms of the store shape rather than a format.
- Negative: **the merged time axis is not the same as a continuous
  composite.** For `geotiff_strip` (FY-3), the composite window is a
  ±1-day half-width (SPEC-convert #9), so each slice's first and last day
  lose the neighbour lying outside that slice. Merge restores the time
  axis, not those samples. A merged FY-3 year therefore has a thin day at
  every internal slice boundary — 8 days per year at 4 quarterly slices.
  Callers must either use long slices or accept the thinning. NSMC
  (`envi_bsq`) and SMAP (`hdf5_smap`) have no composite step and are
  unaffected.
- Negative: **disk doubles during a merge.** The slices and the merged
  store coexist until the slices are pruned, and pruning is manual. For
  shape ③ that is ~66 GiB of intermediates.
- Negative: **a new failure mode — spatial-axis mismatch.** Two slices
  converted from configs that differ anywhere that reaches regridding
  (bbox, grid, land-mask source) will fail the equality check. This is
  the intended behaviour, but it means a config edited between slices
  surfaces at merge time rather than at convert time.
- Negative: `merge` cannot fix a slice that was converted badly; it
  propagates whatever the slices hold. Merging four wrong slices yields a
  wrong year, faithfully.
- Watch for: overlapping time axes must stay an **error**, not a
  deduplication. Two slices sharing a timestamp means the caller's
  windows were not disjoint, and silently keeping one copy would hide a
  doubled observation in the input data.
- Watch for: `--dense` exists for legacy support (`writer.py` docstring).
  Dense and sparse stores must not be mixed in one merge; the spatial
  arrays differ in extent and the sparse form carries `land_pixel_id`
  that the dense form does not.
- Watch for: this decision does not remove the `(T, N)` allocation from
  the **readers**. A single slice must still fit; `merge` only removes
  the requirement that the *whole window* fit at once.

## Cross-references

- `specs/SPEC-convert.md` § Resolved Decisions #11, and rev I
- `docs/intent/full-archive-validation-campaign.md` — the campaign whose
  memory budget forced this
- `tools/convert/src/next_qa4raster_convert/writer.py` — `VARIABLE_TIME_CHUNK`
  (line 43), `var_chunks` (135, 296), the `rmtree` + `mkdir` start
  (112-124, 275-278), and `_publish` (447)
- `tools/convert/src/next_qa4raster_convert/cli.py:30-32` — where the
  `merge` subparser is registered beside `convert`
- `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`
  — the sparse form and its sidecar contracts that merge must preserve
- `docs/decisions/0041-widen-composite-window-for-coverage.md` — the
  composite half-width whose slice-edge effect merge cannot undo
- `src/next_qa4raster/align/writer.py` — the `(T, N)` allocation that
  makes yearly validation affordable once `T` is bounded to a year
