---
status: SUPERSEDED
date: 2025-02-05
superseded-by: 0029
source-of-truth: AGENTS.md § "Pin to pytesmo semantics"; specs/SPEC-align.md
---

> **Superseded by [ADR-0029](0029-pytesmo-pinned-with-per-metric-references.md).**
> The verbatim-port rationale no longer applies: per ADR-0029, `next_qa4raster` is
> the canonical pytesmo-pinned implementation, and the matching algorithm's
> per-metric simpler-Python reference *is* `src/next_qa4raster/align/_nearest_indices.py`.
> This ADR is retained as historical record per AGENTS.md "Do not delete old ADRs."

# ADR-0024: `nearest_indices` is a verbatim port of the `neo_qa4raster` algorithm

## Context

The `align` module's temporal-matching algorithm
(`src/next_qa4raster/align/_nearest_indices.py`) takes a
reference's time axis (nanoseconds, monotonically increasing)
and a comparison's time axis (same dtype, same convention)
and returns, per reference timestamp, the index of the
closest comparison timestamp within `window_hours`.

The same algorithm exists in
`neo_qa4raster.adjustments.temporal_match._nearest_indices`.
The numerical results must be identical — any drift breaks
the matching equivalence tests in `ref-tests` and the
`AGENTS.md` "Pin to pytesmo semantics" rule.

The risk is implementation drift: a re-implementation that
"looks the same" produces different results on edge cases
(empty other, all out-of-window, exact match, ties, negative
drift, positive drift).

## Decision

`src/next_qa4raster/align/_nearest_indices.py` is a
byte-equivalent port of
`neo_qa4raster.adjustments.temporal_match._nearest_indices`.
The file's docstring (the "comment header" noted in
`tasks/todo.md` Task 12) cites the source.

The 10 parametrized equivalence tests in
`tests/align/test_nearest_indices.py` import the original
and assert the local port returns identical results on every
case. The import is gated by a `_HAS_NEO` default of `False`
+ skip when the package is unavailable, so CI on a venv
without `neo_qa4raster` still passes (the equivalence check
is opt-in coverage, not a blocking gate).

## Alternatives considered

### Re-implement from scratch with equivalent semantics

- Pros: cleaner code; no copy-paste; no
  `neo_qa4raster` import in tests.
- Cons: implementation drift risk; "looks the same" is not
  the same; the cross-language equivalence test has to be
  written from scratch.
- Rejected: the cost of getting it wrong (matching
  equivalence fails) is higher than the cost of a
  copy-paste-with-citation.

### Re-implement and run the cross-language equivalence test in CI

- Pros: the equivalence test catches drift; the implementation
  is cleaner.
- Cons: the cross-language test is a slow CI step; CI must
  install `neo_qa4raster`; the failure mode is "tests are
  red" not "algorithm is wrong".
- Rejected: the verbatim port is cheaper and the test
  catches drift on demand, not as a CI cost.

### Vendor the `neo_qa4raster` source file wholesale

- Pros: zero implementation drift risk.
- Cons: pulls the entire `neo_qa4raster` reader tree in as a
  vendored dep; creates two copies to update on upstream
  changes; licensing ambiguity.
- Rejected: too heavy.

## Consequences

- **Positive:** matching equivalence is guaranteed on the
  local port; the cross-language test catches any silent
  drift.
- **Positive:** the algorithm is one place to read — either
  `neo_qa4raster`'s source or our verbatim copy.
- **Positive:** the comment header + the cite-to-source
  pattern make the provenance visible to future readers.
- **Negative:** if `neo_qa4raster`'s algorithm changes
  upstream, the local port has to be updated. Acceptable:
  `neo_qa4raster` is pinned via `D:/1_Sources/neo_qa4raster/`
  for the duration of active development (per
  `SPEC-ref-tests.md` Resolved Decisions #1); the drift
  signal is loud (cross-language test fails).
- **Negative:** the verbatim port is "uglier" than a fresh
  re-implementation (e.g. `numpy.searchsorted` instead of
  the original bisect); the cleanup is a v2+ follow-up if
  anyone wants to do it.

## Cross-references

- `AGENTS.md` § "Pin to pytesmo semantics" — the rule this
  ADR is the working-out of.
- `src/next_qa4raster/align/_nearest_indices.py` — the
  verbatim port (comment header cites the source).
- `tests/align/test_nearest_indices.py` — the 10
  parametrized equivalence tests.
- `crates/ref-tests/python/test_matching_equivalence.py` —
  the `ref-tests` cross-language test.
- `specs/SPEC-ref-tests.md` Resolved Decisions #1 — the
  local `neo_qa4raster` checkout rule for active
  development.