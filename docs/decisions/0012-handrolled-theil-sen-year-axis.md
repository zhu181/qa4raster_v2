---
status: ACCEPTED
date: 2025-02-15
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #5
---

# ADR-0012: Hand-rolled Theil-Sen year axis (no `chrono` / `time` dep)

## Context

The stability metric family (`STABILITY_METRICS`) includes a
Theil-Sen slope per decade — the per-pixel trend slope
expressed in units per decade, computed from the regression
of the soil-moisture values against fractional calendar
years.

Fractional calendar years require converting an integer ns
timestamp into a `1970 + epoch_seconds / 31_557_600` value.
This is a Julian-year approximation; it's the convention
`pytesmo` and `neo_qa4raster` use.

The natural Rust answer is to add a date-time crate — `chrono`
or `time` — and ask for a `DateTime<Utc>`, then compute the
year fraction from there. Both crate's `rust-version`
requirements are compatible with our MSRV (1.91). Both are
well-maintained.

The cost: another dependency to track, another supply-chain
surface, another `Cargo audit` line. And we only need the
year fraction — not the full date-time API.

## Decision

The stability block uses `DatasetStore::decode_years` to map
the reference's nanosecond timestamps onto fractional
calendar years via `1970 + epoch_seconds / 31_557_600`. The
365.25-day Julian-year approximation drifts by ±12 hours
over any 50-year span, which is well within the metric's
tolerance for slopes expressed per decade.

This keeps `rust-core` free of `chrono` / `time` crates.

## Alternatives considered

### Add `chrono`

- Pros: full date-time API; well-maintained; handles every
  edge case (DST, leap years, historical calendar changes).
- Cons: large dep; supply-chain surface; we only need the
  year fraction.
- Rejected: the year fraction is the only thing on the
  critical path; the rest of the date-time API is unused.

### Add `time`

- Pros: smaller than `chrono`; well-maintained.
- Cons: same as `chrono`; we still don't need the full API.
- Rejected: same.

### Use `std::time::Duration` + a hand-rolled fraction

- Pros: zero new deps; no supply-chain surface.
- Cons: we have to write the fraction-by-Julian-year code; we
  do anyway.
- Rejected: same as the decision.

### Borrow the Julian-year formula from `pytesmo` via FFI

- Pros: zero Rust deps; 100% bit-for-bit with `pytesmo`.
- Cons: requires Python in the build / run path; defeats the
  point of the Rust kernel.
- Rejected: the kernel is supposed to be free of Python.

## Consequences

- **Positive:** zero new dependency; smaller build graph;
  fewer supply-chain targets.
- **Positive:** the formula is six lines of code, easy to
  audit, no edge cases beyond the documented ±12-hour drift.
- **Positive:** matches the `pytesmo` convention exactly
  (the same Julian-year approximation).
- **Negative:** if a future metric needs actual calendar
  awareness (e.g. timezone-aware grouping), the hand-rolled
  fraction won't suffice and we'll add `chrono` or `time`.
- **Negative:** the ±12-hour drift over a 50-year span is
  *not* documented in the formula; a future reader might be
  surprised. The `decode_years` docstring captures it.

## Cross-references

- `specs/SPEC-rust-core.md` Resolved Decisions #5.
- `crates/rust-core/src/dataset/reader.rs` — `decode_years`.
- `crates/rust-core/src/metrics/stability.rs` —
  `theil_sen_per_decade` consumer.
- `crates/ref-tests/src/tolerance.rs` — Theil-Sen is in the
  tight-tolerance band because the formula matches `pytesmo`
  exactly.
- AGENTS.md § "Ask first" — adding a new dependency; this
  decision is the answer for the specific case of the
  year-axis conversion.