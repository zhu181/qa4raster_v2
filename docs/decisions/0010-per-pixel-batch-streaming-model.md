---
status: ACCEPTED
date: 2025-02-10
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #4
---

# ADR-0010: Per-pixel-batch streaming model

## Context

The streaming runner has to choose how to slice the input
data. Two natural axes:

1. **Time** — read one time-chunk of the `(T, N)` matrix,
   compute every per-pixel metric on that chunk, move to the
   next time-chunk.
2. **Pixels** — read the full `T` row per pixel in batches,
   compute every metric on each batch's columns, move to the
   next batch of pixels.

The time-chunk model is the natural shape for a streaming
read of chunked zarr (chunks are time-axis chunks in the
current zarr layout). The pixel-batch model is the natural
shape for parallelism on the per-pixel metric kernel (each
pixel is independent).

Some metrics need the full per-pixel time series — Spearman's
ρ, Kendall's τ, Theil-Sen slope, NRMSD-range, AAD/MAD, the
bootstrap CIs. The time-chunk model sees only the last chunk's
rows on multi-chunk series and produces wrong values for those
metrics.

The intent doc's "Memory: bounded peak RSS" criterion depends
on which axis is batched.

## Decision

The streaming runner processes pixels in `num_cpus`-sized
batches:

- For each batch, read the full `T_total` time column from the
  reference and from every comparison for each pixel in the
  batch.
- Dispatch the metric kernels in parallel across the batch via
  rayon.

Peak RSS is therefore
`O(num_cpus × (n_comparisons + 1) × T_total × 8)` bytes — the
constant factor of `num_cpus` is the rayon thread pool size,
**independent of `N_pixels`**.

The chunk-hint sidecar (ADR-0011) governs the pixel-batch
size, not the per-pixel time slice. Default pixel-batch size
when no hint is present: `rayon::current_num_threads()`.

This supersedes the original "chunk-in" wording in
`SPEC-rust-core.md` § Objective. It is implemented in
`crates/rust-core/src/stream/mod.rs` and verified by
`crates/rust-core/tests/streaming_smoke.rs` (peak RSS ≤
`1.5×` chunk size on the standard fixture).

## Alternatives considered

### Time-chunk model (original draft)

- Pros: simple; one chunk of `T × N` fits comfortably on most
  machines.
- Cons: wrong results for rank-based metrics on multi-chunk
  series; the chunked-time-slice is not a unit of work that
  matches the metric semantics.
- Rejected: produces wrong metric values; cannot be salvaged
  without keeping the full per-pixel column anyway.

### Materialise the full tensor

- Pros: simplest code; every metric trivially correct.
- Cons: fails the bounded-RSS criterion on every real dataset
  that prompted the rewrite.
- Rejected: the whole reason for the streaming kernel is to
  avoid materialising the full tensor.

### Sort-and-stream (sort pixels by some criterion, process one at a time)

- Pros: peak RSS is one pixel's column.
- Cons: serialises the compute; loses the rayon parallelism
  the kernel was built to exploit; the cost dominates on
  per-pixel kernels that are already cheap.
- Rejected: the goal is parallel compute with bounded RSS, not
  the tightest possible RSS.

## Consequences

- **Positive:** bounded RSS independently of N_pixels —
  `N_pixels = 1M` and `N_pixels = 100M` cost the same peak RSS.
- **Positive:** correct metric values on multi-chunk series
  for every rank-based and slope-based metric.
- **Positive:** the rayon thread pool sees one batch per
  parallel unit; cache locality is good because each thread
  processes its slice of pixels' columns contiguously.
- **Negative:** all per-pixel columns must fit in one batch's
  worth of memory (`O(num_cpus × (n_comparisons + 1) × T_total
  × 8)`). For `T_total = 365` days × every-other-day sampling
  and one reference + two comparisons, that's roughly 9 KiB
  per pixel — comfortable; for a decade-long every-15-minute
  reference + two comparisons, it could be tens of MiB per
  pixel and would force smaller batches (lower throughput, not
  memory pressure — the worker holds row indices, not
  columns).
- **Negative:** the time-range filter (ADR-0016) must be
  applied *before* the metric kernels see the data so that
  rank-based metrics operate on the filtered series — handled
  by `DatasetStore::read_pixel_column(pixel, time_range)`
  returning the filtered contiguous run.

## Cross-references

- `docs/intent/next-qa4raster.md` § Success — Memory.
- `specs/SPEC-rust-core.md` Resolved Decisions #4 — the
  per-pixel-batch decision.
- `specs/SPEC-rust-core.md` Resolved Decisions #8 — time-range
  filter wiring that pairs with this model.
- ADR-0003 — the move of temporal matching out of the kernel
  that made this model possible.
- ADR-0011 — the sidecar hint that governs the pixel-batch
  size.
- `crates/rust-core/src/stream/mod.rs`,
  `crates/rust-core/tests/streaming_smoke.rs` —
  implementation and bounded-memory verification.