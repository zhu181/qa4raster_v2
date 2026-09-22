---
status: ACCEPTED
date: 2025-03-15
source-of-truth: specs/SPEC-analysis-reader.md Resolved Decisions #3 (OQ3 = A)
---

# ADR-0019: `lat`/`lon` auxiliary coords alongside the `pixel` dim

## Context

The result zarr (Layer 2's output, consumed by Layer 3's
`ResultReader.as_xarray`) has shape `(N_pixels,)` per metric
plus the trailing `(2,)` axis for bootstrap CIs. The
`N_pixels` dimension is the index space of the reference
grid.

Downstream users want to:

- `result.sel(pixel=...)` — by raw index.
- `result.swap_dims({"pixel": "lat"}).sel(lat=...)` — by
  latitude.
- `result.sel(lat=slice(...), lon=slice(...))` — by
  bounding box.

The xarray pattern is to attach auxiliary coords to the
dimension. The result zarr must carry the `lat` / `lon`
arrays for the reader to attach them as coords.

The cost of carrying them is zero — the writer already has
them (the reference's spatial grid); the reader attaches
them as coords. The alternative is forcing every downstream
user to re-attach coords themselves.

## Decision

The result zarr carries `lat` and `lon` 1-D arrays of length
`N_pixels`, plus `gpi: Vec<i64>`. `ResultReader.as_xarray()`
attaches them as auxiliary coords on the `pixel` dim, so
`result.sel(pixel=...)` and
`result.swap_dims({"pixel": "lat"}, ...) → result.sel(lat=..., lon=...)`
both work.

The implementation is in `crates/rust-core/src/output/writer.rs`
(Task 17 Implementation Notes; cross-spec contract change
captured in `SPEC-rust-core.md` Changelog).

## Alternatives considered

### Drop the `pixel` dim; carry only `lat` / `lon`

- Pros: more direct; no `swap_dims` step.
- Cons: forces the user to know the grid layout; the
  `pixel` index is still useful for "which pixel in the
  input array"; mixing two coordinate systems.
- Rejected: xarray's `swap_dims` is the idiomatic pattern;
  the auxiliary-coord approach is the modern convention.

### Re-attach coords in `analysis-reader` by opening the
reference zarr

- Pros: zero on-disk footprint on the result.
- Cons: the result is no longer self-contained; the reader
  has to know where the reference zarr is; coupling between
  result and reference.
- Rejected: the result should be self-contained; spatial
  coords are part of the result contract.

### Carry the coords but only on a subset of metrics

- Pros: smaller result store.
- Cons: arbitrary subset rule; users see a difference
  between metrics that do and don't have coords;
  inconsistent.
- Rejected: the cost is negligible (three 1-D arrays of
  length `N_pixels`); all metrics get the same treatment.

## Consequences

- **Positive:** `result.swap_dims({"pixel": "lat"}).sel(lat=...)`
  is the documented spatial-selection pattern; downstream
  users don't need a separate coord-attaching step.
- **Positive:** the result zarr is self-contained — anyone
  who has the result can compute per-pixel geography
  without the reference zarr.
- **Positive:** the `gpi` array lets users cross-reference
  with the ISMN station IDs (the "GPIs" in `neo_qa4raster`).
- **Negative:** the result zarr's `zarr.json` group metadata
  has three more arrays; the schema-compat test
  (`crates/ref-tests/tests/schema_compatibility.rs`) had to
  extend its exact-set assertion.
- **Negative:** the `pixel` dim and the `lat` / `lon`
  non-index coords exist in the same `Dataset`; users have
  to remember which dimension name to use when.

## Cross-references

- `specs/SPEC-analysis-reader.md` Resolved Decisions #3.
- `specs/SPEC-rust-core.md` Changelog — the Task 17 change
  to the output writer.
- `src/next_qa4raster/analysis/reader.py` — the
  `as_xarray` coord-attaching step.
- ADR-0027 — the related change to the result store's
  auxiliary arrays (this ADR is the contract; that one is
  the implementation record).
- ADR-0010 — the streaming model that produces the per-pixel
  columns that the result records.