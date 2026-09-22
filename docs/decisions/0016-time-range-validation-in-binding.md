---
status: ACCEPTED
date: 2025-01-25
source-of-truth: specs/SPEC-pyo3-bindings.md Resolved Decisions #1 (OQ1 = A)
---

# ADR-0016: `time_range` validation in the binding

## Context

The `ValidationConfig.time_range: Option<(date, date)>`
field takes ISO date strings on the Python side. Three places
the validation could live:

1. **Rust (`rust-core`)** — accept strings, parse with
   `chrono` or `time`, return a `CoreError::InvalidTimeRange`
   on failure.
2. **Binding (`pyo3-bindings`)** — parse strings in the
   binding, raise `ValueError` on failure, convert to a
   `(start_unix_day, end_unix_day)` integer pair that
   `rust-core` consumes.
3. **Python (Pydantic)** — parse strings in the Pydantic
   schema layer.

Rust-side parsing adds `chrono` or `time` as a dep (already
excluded by ADR-0012 for the year-axis formula — adding it
back just for parsing is asymmetric). Binding-side parsing
keeps the error message closest to the user's call site;
Pydantic-side parsing already handles it but pushes the
validation down to where it's least informative.

## Decision

The binding parses ISO date strings into `datetime.date`
objects and raises `ValueError` on parse failure *before*
crossing the FFI boundary. The binding converts the validated
dates to a `(start_unix_day, end_unix_day)` integer pair that
`rust-core` consumes (and that `DatasetStore::read_pixel_column`
uses as an inclusive `[start_ns, end_ns]` window on the
monotonic time axis).

This fails fast at the FFI boundary and gives Python callers
the clearest error messages.

## Alternatives considered

### Rust-side parsing

- Pros: one parser; matches the existing `DatasetStore`
  internal time handling.
- Cons: requires a `chrono` / `time` dep that the rest of the
  kernel doesn't use; error messages are Rust strings that
  have to round-trip back to Python.
- Rejected: pulls in a new dependency for a job the binding
  can already do.

### Pydantic-only validation

- Pros: Pydantic v2 has first-class ISO date support; the
  deprecation adapter path is unified.
- Cons: the Pydantic layer is downstream of the binding; a
  `from next_qa4raster._native import ValidationConfig`
  caller can bypass Pydantic entirely and pass an unvalidated
  string. The binding is the boundary the FFI trusts.
- Rejected: defence-in-depth — both layers validate, but
  the binding is the one that has to be right because the
  binding is the last barrier before the kernel.

## Consequences

- **Positive:** Rust's contract is "give me two `i64` Unix
  days and I trust them"; no string parsing in `rust-core`.
- **Positive:** `ValueError` raises carry the user's input
  string in the error message (Python's default for ISO
  date parsing), so debugging is straightforward.
- **Positive:** the FFI boundary is the validation boundary;
  future kernel ports to a different binding (PyO3 → Rust
  CLI, PyO3 → ctypes, etc.) keep the same parser.
- **Negative:** two layers of validation (Pydantic + binding)
  exist; the binding's parser is a thin re-implementation of
  what Pydantic already does. Tested by
  `crates/pyo3-bindings/tests/test_error_mapping.py`.

## Cross-references

- `specs/SPEC-pyo3-bindings.md` Resolved Decisions #1.
- `src/next_qa4raster/_native.pyi` — `time_range: tuple[date,
  date] | None`.
- `crates/pyo3-bindings/src/config.rs` — the parse step.
- ADR-0018 — the `(start_ns, end_ns)` int64 ns that
  `rust-core` consumes.
- ADR-0006 — the binding is JSON-blind; this ADR is the
  validation counterpart for the FFI surface.