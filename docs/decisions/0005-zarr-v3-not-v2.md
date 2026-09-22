---
status: ACCEPTED
date: 2025-01-20
source-of-truth: specs/SPEC-convert.md Resolved Decisions #4 (OQ4 = B)
---

# ADR-0005: zarr v3, not v2

## Context

`zarr-python` 3.x and `zarrs` 0.23 both support v2 and v3. The
choice is forward-looking: v3 is the current major version, v2
is the legacy format. Three options:

- **v2 only.** Easiest to produce; broadest existing tooling
  support; the previous-generation `neo_qa4raster` writes v2.
- **v3 only.** Forward-looking; smaller per-chunk file count
  (metadata consolidated into one `zarr.json` per group +
  array instead of one `.zarray` + one `.zgroup` per array).
- **Both.** Detect on read; choose on write. Doubles the
  surface area to test.

The `rust-core` Phase-2 fixtures write v3 (the
`zarrs`-native writer produces v3 by default). `zarrs` 0.23
auto-detects v2/v3 on read. `convert` and `rust-core` must
agree on the wire format for the on-disk contract to hold.

## Decision

The whole pipeline is on **zarr v3**:

- `convert` writes zarr v3.
- `align` reads zarr v3 and writes zarr v3.
- `rust-core` reads zarr v3 and writes zarr v3.
- `analysis-reader` reads zarr v3.
- `qa4sm-reader` (the downstream plotting / analysis tool)
  reads zarr v3.

Required dependencies: `zarr-python>=3`, `zarrs>=0.23`.

## Alternatives considered

### zarr v2 only

- Pros: most-mature tooling; matches `neo_qa4raster` v2
  output; broadest compatibility with existing reader
  libraries.
- Cons: doubles per-chunk file count; v3 is the current major
  version; `zarrs` 0.23's v3 writer is the path the Phase-2
  fixtures already use.
- Rejected: doubles the on-disk cost for no v2-specific need;
  the entire pipeline is greenfield.

### Both v2 and v3

- Pros: forward-compatibility + backward-compatibility.
- Cons: doubles the test surface; on-disk contract has two
  flavours; the `ref-tests` schema-compatibility test would
  have to cover both.
- Rejected: the greenfield pipeline doesn't need v2; adding it
  is deferred to v2 of `next_qa4raster` if a downstream user
  needs to ingest `neo_qa4raster`'s existing v2 stores.

### v3 with v2 fallback for reading only

- Pros: produces v3 going forward; can ingest existing v2
  stores without a re-conversion.
- Cons: still doubles the read-side surface; no v2 input in
  scope for v1.
- Rejected: defer to v2 if the need materialises.

## Consequences

- **Positive:** the per-dataset zarr's on-disk footprint is
  roughly half of the equivalent v2 store (one `zarr.json` per
  array vs `.zarray` + `.zgroup` + chunks).
- **Positive:** the whole pipeline is on one format — no v2/v3
  branching in any code path.
- **Positive:** `zarrs` 0.23's v3 API is the path the rust-core
  fixtures already use, so the rewrite landed on the modern
  stack from day one.
- **Negative:** anyone with existing v2 zarr stores (e.g.
  `neo_qa4raster` outputs) must re-run them through `convert`
  (or a future v2-compat ingest tool). Acceptable — the v1
  contract is zarr v3.
- **Negative:** tooling that hasn't caught up with zarr v3
  may need workarounds. The committed fixture set is small
  enough that the path is well-tested; larger stores are
  covered by the `cross_format_smoke` test in
  `crates/rust-core/tests/cross_format_smoke.rs`.

## Cross-references

- `specs/SPEC-convert.md` Resolved Decisions #4 (OQ4 = B).
- `specs/SPEC-convert.md` § On-Disk Layout of the Output Zarr.
- `crates/rust-core/tests/cross_format_smoke.rs` — proves
  v3 round-trips through both `zarr-python` and `zarrs`.
- ADR-0018 — the `int64`-ns time-axis choice is what makes
  v3 avoid `datetime64[ns]` extension dtype registration.