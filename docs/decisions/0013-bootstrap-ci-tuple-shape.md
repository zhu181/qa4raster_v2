---
status: ACCEPTED
date: 2025-02-20
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #6
---

# ADR-0013: Bootstrap CI tuple `(lower, upper)` shape

## Context

The bootstrap CI block produces a confidence interval per
metric. Two shape options:

1. **Tuple per metric** — every metric family gets a CI
   array with a trailing length-2 axis `(lower, upper)`:
   - `pairwise_<ci>_<metric>_ci` shape `(n_pixels, 2)`.
   - `tcol_<metric>_ci` shape `(n_pixels, 3, 2)`.
2. **Flat pair** — `pairwise_<ci>_<metric>_lower` and
   `pairwise_<ci>_<metric>_upper` as separate arrays, same
   shape.

Tuple shape is the convention xarray / numpy expect for
"this is a 2-element value per row". Flat pair is what
`pytesmo` and `neo_qa4raster` historically used.

Stability CIs are **not** emitted in v1 (per user scoping at
the Phase 2 checkpoint). When bootstrap is `None`, no `_ci`
arrays are written.

## Decision

When `config.bootstrap` is `Some`, every metric family gets a
CI array with a trailing length-2 axis `(lower, upper)`:

- `pairwise_<ci>_<metric>_ci` shape `(n_pixels, 2)`.
- `tcol_<metric>_ci` shape `(n_pixels, 3, 2)`.

Stability CIs are intentionally **not** emitted in v1. When
bootstrap is `None`, no `_ci` arrays are written.

The `(lower, upper)` tuple convention supersedes the
flat-pair alternative; it was confirmed at the Phase 2
checkpoint.

## Alternatives considered

### Flat pair (separate `_lower` / `_upper` arrays)

- Pros: matches historical `pytesmo` / `neo_qa4raster`
  naming; explicit in the array name.
- Cons: two arrays to track per metric; xarray concat needs
  an explicit dimension rename to combine them into a tuple;
  the `_ci` array's name already encodes the relationship.
- Rejected: tuple is the modern xarray convention; the
  savings on the user's side (one array per metric instead
  of two) outweigh the historical naming fidelity.

### Single-scalar CI (point estimate ± a fixed-width bound)

- Pros: scalar shape `(n_pixels,)`; no trailing axis.
- Cons: percentile / basic / BCa bootstrap methods produce
  *asymmetric* intervals — `(lower, upper)` is the honest
  shape.
- Rejected: loses information; not how bootstrap CIs work.

### Emit stability CIs too

- Pros: completeness; one less carve-out.
- Cons: stability is a Theil-Sen slope per decade; the
  bootstrap on slopes is expensive and the test corpus
  doesn't exercise it. Deferred per Phase 2 checkpoint
  decision.
- Rejected: out of scope for v1; revisit in v2.

## Consequences

- **Positive:** one array per metric; downstream xarray
  selection (`arr.sel(ci="lower")`) is straightforward.
- **Positive:** the `_ci` suffix is a single grep target for
  "everything that came from the bootstrap block".
- **Positive:** percentile / basic / BCa methods all fit the
  same shape; the choice of method is a config knob, not a
  shape change.
- **Negative:** consumers must learn the trailing-axis
  convention; the `analysis-reader` reader documents it
  (Task 17 Implementation Notes: "as_xarray ... stacks
  pairwise metrics × N comparisons into one DataArray").
- **Negative:** users who want the historical flat-pair
  shape have to split the array themselves.

## Cross-references

- `specs/SPEC-rust-core.md` Resolved Decisions #6.
- `specs/SPEC-rust-core.md` § Public Rust API — the
  `BootstrapConfig` enum.
- `crates/rust-core/src/metrics/bootstrap.rs` — the three CI
  methods.
- `crates/rust-core/src/output/writer.rs` — the trailing-axis
  emit.
- `src/next_qa4raster/analysis/reader.py` — the `as_numpy`
  / `as_xarray` consumer.