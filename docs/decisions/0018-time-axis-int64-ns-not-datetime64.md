---
status: ACCEPTED
date: 2025-02-15
source-of-truth: specs/SPEC-convert.md Resolved Decisions #1 (OQ1 = A, rev B); specs/SPEC-rust-core.md Resolved Decisions #9
---

# ADR-0018: Time axis: `int64` ns, not `datetime64[ns]`

## Context

The time axis on every zarr store (per-dataset input +
pair-aligned input + result output) has to pick a dtype:

- **Plain `int64`** — nanoseconds since the Unix epoch. Raw
  integer array; no zarr extension registration.
- **zarr v3 `datetime64[ns]`** — the zarr v3 extension dtype
  for nanosecond-precision timestamps. Self-describing;
  requires extension registration on every reader.

`rust-core`'s `DatasetStore.time_ns: Vec<i64>` already reads
the plain `int64` dtype. The Phase-2 fixtures already write
plain `int64`. The original `SPEC-convert.md` draft (rev A)
approved `datetime64[ns]`; the Phase-2 rust-core contract
forced the revision.

Python consumers wrap with `pd.to_datetime(time, unit="ns")`
to get a `pandas.DatetimeIndex`. The unit is declared in the
`time` array's `units` attribute for self-description.

## Decision

`convert` writes the `time` array as a plain zarr `int64`
array (nanoseconds since the Unix epoch). The unit is
declared in the `units` attribute on the array. `rust-core`
reads the array as `Vec<i64>` and ignores the `units`
attribute.

`analysis-reader`'s `ResultReader.as_xarray` constructs
`xarray` `DatetimeIndex` coordinates via
`pd.to_datetime(time, unit="ns")`.

Do **not** write zarr v3 `datetime64[ns]` extension dtypes
into the input stores — `rust-core` reads `int64` and would
choke on the extension type.

## Alternatives considered

### zarr v3 `datetime64[ns]` extension dtype (original rev A)

- Pros: self-describing; downstream tools don't need to know
  the unit.
- Cons: requires extension registration on every reader;
  `rust-core` already reads `int64`; the Phase-2 fixtures
  already write `int64`.
- Rejected: the Phase-2 rust-core contract landed first; the
  `int64` representation was locked in before `convert` was
  specified.

### `int64` seconds (not nanoseconds)

- Pros: smaller numbers; longer fittable time range.
- Cons: sub-second resolution is lost; Theil-Sen, bootstrap,
  and matching all need finer resolution.
- Rejected: loses precision.

### `float64` Unix seconds

- Pros: human-readable.
- Cons: floating-point time arithmetic is a footgun (DST
  isn't even the issue; the integer / floating-point
  boundary at scale is).
- Rejected: precision loss; no upside.

### Per-dataset time axis (units in the array metadata, value
in `int64` of that unit)

- Pros: supports non-Unix epochs (e.g. Julian days for
  satellite missions).
- Cons: every metric kernel has to know the unit; the
  cross-dataset comparison becomes a unit-conversion step.
- Rejected: nanoseconds since the Unix epoch is universal;
  all our datasets are post-1970.

## Consequences

- **Positive:** byte-for-byte compatibility between `convert`
  output and `rust-core` input — `Vec<i64>` reads the bytes
  directly.
- **Positive:** no extension registration required; zarr v3
  reads the array as a plain typed array in both
  `zarr-python` and `zarrs`.
- **Positive:** the `units` attribute provides
  self-description for downstream consumers without
  coupling them to zarr extensions.
- **Negative:** Python consumers have to wrap
  (`pd.to_datetime(time, unit="ns")`); a one-line helper.
- **Negative:** a future user who wants `datetime64[ns]`
  round-tripping has to wrap on both sides; documented in
  `analysis-reader` reader as the convention.

## Cross-references

- `specs/SPEC-convert.md` Resolved Decisions #1 — the rev B
  revision.
- `specs/SPEC-convert.md` § Changelog — the rev A → rev B
  transition.
- `specs/SPEC-rust-core.md` Resolved Decisions #9 — the
  Rust-side contract.
- `crates/rust-core/src/dataset/reader.rs` — `time_ns:
  Vec<i64>` reads.
- `tools/convert/src/next_qa4raster_convert/writer.py` —
  `int64` writes.
- ADR-0005 — zarr v3 choice that pairs with this ADR.