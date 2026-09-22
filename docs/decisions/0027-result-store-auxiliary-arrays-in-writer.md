---
status: ACCEPTED
date: 2025-03-20
source-of-truth: specs/SPEC-rust-core.md Changelog (Task 17); tasks/todo.md — Task 17 Implementation Notes
---

# ADR-0027: Result store carries auxiliary `lat` / `lon` / `gpi` arrays

## Context

Task 17 implemented `ResultReader.as_xarray()` per
`SPEC-analysis-reader.md` § Public Python Surface. The reader
attaches `lat` / `lon` as auxiliary coords on the `pixel`
dim (ADR-0019).

The contract change is that the *result zarr itself* must
carry the `lat` / `lon` / `gpi` arrays — not just the reader
look them up from a side reference. The result zarr has to
be self-contained.

`crates/rust-core/src/output/writer.rs` is the only place
that writes the result zarr. The change:

- `RunOutputs` gained `lat: Vec<f64>`, `lon: Vec<f64>`,
  `gpi: Vec<i64>`.
- `output::writer::write` emits the three arrays alongside
  the metric arrays.
- The ref-tests `test_schema_compat.py` exact-set assertion
  was extended to include the aux arrays (additive change,
  no science drift).

This is a *cross-spec* change: `SPEC-analysis-reader.md`
OQ3 = A asserted the contract; `SPEC-rust-core.md` Changelog
captures the implementation. This ADR records the design
intent (the contract) — the implementation record is in the
specs and the task log.

## Decision

The result zarr carries the following 1-D arrays of length
`N_pixels` alongside the metric arrays:

- `lat: float64`
- `lon: float64`
- `gpi: int64`

`ResultReader.as_xarray()` attaches `lat` and `lon` as
auxiliary coords on the `pixel` dim; `gpi` is also attached
as a non-index coord so users can cross-reference with
`neo_qa4raster`'s station IDs.

## Alternatives considered

### Look up `lat` / `lon` from the reference zarr in the reader

- Pros: zero on-disk footprint on the result.
- Cons: the result is no longer self-contained; the reader
  has to know where the reference zarr is.
- Rejected: see ADR-0019. The result must be self-contained.

### Carry the auxiliary arrays only on a subset of metrics

- Pros: smaller result store.
- Cons: arbitrary subset rule; users see a difference
  between metrics that do and don't have coords.
- Rejected: see ADR-0019. All metrics get the same treatment.

### Carry the auxiliary arrays as a single stacked `coords`
array

- Pros: one array instead of three.
- Cons: xarray's coord-attaching is per-array; a stacked
  array would need an extra dim.
- Rejected: three plain 1-D arrays is the idiomatic xarray
  pattern.

## Consequences

- **Positive:** the result zarr is self-contained; a user
  with the result can compute per-pixel geography without
  the reference zarr.
- **Positive:** `gpi` lets users cross-reference with ISMN
  station IDs (the "GPIs" in `neo_qa4raster`).
- **Positive:** the implementation is additive — no science
  drift, just three more arrays.
- **Negative:** the result zarr's `zarr.json` group metadata
  has three more arrays; the schema-compat test
  (`crates/ref-tests/tests/schema_compatibility.rs`) had to
  extend its exact-set assertion.
- **Negative:** every consumer of the result zarr (downstream
  plotting, custom sweeps) sees the three arrays; downstream
  tools that filter on `array_name in [...]` have to know
  to skip them.

## Cross-references

- `specs/SPEC-rust-core.md` Changelog (Task 17 entry) —
  the cross-spec change record.
- `tasks/todo.md` Task 17 Implementation Notes — the
  `RunOutputs` and `output::writer::write` changes.
- `crates/rust-core/src/output/writer.rs` — the writer
  side.
- `src/next_qa4raster/analysis/reader.py` — the reader
  side.
- ADR-0019 — the contract ADR this implementation record
  mirrors.
- `crates/ref-tests/tests/schema_compatibility.rs` — the
  extended exact-set assertion.