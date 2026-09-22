---
status: ACCEPTED
date: 2025-01-20
supersedes: OQ3 in original SPEC-rust-core.md draft (alignment lived in rust-core)
source-of-truth: specs/SPEC.md Changelog v2; specs/SPEC-rust-core.md Resolved Decisions #3
---

# ADR-0003: Temporal matching lives in `align`, not `rust-core`

## Context

The original SPEC-rust-core draft (v1, OQ3 still open) put
temporal matching inside `rust-core`: each metric kernel would
take the reference's time axis and the comparison's time axis
and apply pytesmo's closest-pair semantics within a configurable
`window_hours` per pixel. The matching step was part of the
streaming loop.

Two problems surfaced during the rust-core implementation phase:

1. **`convert` outputs were already self-contained per-dataset
   zarr stores.** Reusing a converted SMAP zarr across many
   validation runs (different comparisons, different metric
   sets, different windows) meant each run re-did the matching
   work even though the inputs hadn't changed.
2. **Pair-aligned output is a stable asset.** Once a
   `(reference, comparison)` pair has been aligned and
   committed to disk, the metric kernel can stream it without
   ever thinking about window semantics, time-axis handling,
   or partial overlap.

The `ref-tests` harness needed a way to commit fixtures that
were pair-aligned (so the metric kernels could see a stable
input shape) without re-running `convert` every time.

## Decision

A new module, `align`, owns temporal matching:

- `convert` produces self-contained per-dataset zarr with each
  dataset's native time axis. These zarr are reusable across
  many validation runs.
- `align` takes one reference zarr + one or more comparison
  zarr and produces pair-aligned zarr stores, shape
  `(T_reference, N_pixels)`, with provenance metadata
  (`.q4r/alignment.json` + `.q4r/inherits-from/{ref,cmp}.txt`).
- `rust-core` consumes the aligned zarr and does **not**
  perform temporal matching. The contract at the `rust-core`
  input boundary is:

  > **input zarr from `align` is pair-aligned; `T` is the
  > reference's time axis; `rust-core` does not perform
  > temporal matching.**

The capability map was revised from v1 (6 modules) to v2
(7 modules) to add `align` at build order position 4 of 7.

The `align` algorithm (`src/next_qa4raster/align/_nearest_indices.py`)
is a **byte-equivalent port** of
`neo_qa4raster.adjustments.temporal_match._nearest_indices`; see
ADR-0024.

## Alternatives considered

### Keep matching in `rust-core` (original draft)

- Pros: one fewer module; smaller surface area.
- Cons: each run re-does the matching work; pair-aligned output
  is not a reusable asset; the streaming kernel carries
  matching semantics it shouldn't own.
- Rejected: the matching work is the dominant setup cost on
  short runs and a meaningful fraction on long runs; caching
  it is a real win.

### Put matching in `convert` (per-dataset zarr is pair-aligned)

- Pros: each per-dataset zarr is already aligned; no `align`
  module needed.
- Cons: the same reference zarr would have to be re-converted
  against every comparison; "per-dataset" stops being a
  reusable concept; the pair-aligned output is no longer a
  separate asset.
- Rejected: confuses two responsibilities (format conversion
  + temporal matching); breaks the reusability property.

### Put matching in the Python analysis-reader (Layer 3)

- Pros: keeps `rust-core` small; analysis surface already
  orchestrates everything.
- Cons: the matching step would happen in Python at runtime,
  defeating the bounded-memory guarantee; the analysis
  surface is downstream of the result, not the input.
- Rejected: wrong layer; the matching cost is too high to do
  in Python on every run.

## Consequences

- **Positive:** each layer now has a single responsibility —
  `convert` does format conversion, `align` does temporal
  matching, `rust-core` does metric compute.
- **Positive:** pair-aligned output is a reusable asset; the
  cost of a single matching pass amortises across many metric
  sweeps.
- **Positive:** the per-dataset zarr contract is simpler (each
  store has its own native time axis); the pair-aligned
  contract is separate (time axis = reference's time axis).
- **Negative:** two zarr contracts to test against (per-dataset
  input + pair-aligned input); the `ref-tests` module's
  schema-compat test category covers both (see
  `crates/ref-tests/tests/schema_compatibility.rs`).
- **Negative:** the algorithm must be pinned exactly to
  `neo_qa4raster`'s matching to keep cross-language
  equivalence — handled by ADR-0024 (verbatim port).

## Cross-references

- `specs/SPEC.md` Changelog v2 — capability map revision that
  added `align`.
- `specs/SPEC-rust-core.md` Resolved Decisions #3 — the
  original OQ3 wording and the v2 revision.
- `specs/SPEC-align.md` — `align` module spec.
- `tasks/plan.md` § Dependency Graph — the layer-arrow update.
- ADR-0024 — verbatim-port constraint that keeps the matching
  semantics aligned across the rewrite.
- ADR-0010 — the streaming model that becomes correct *because*
  matching no longer lives in the kernel.