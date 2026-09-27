---
status: ACCEPTED
date: 2026-09-27
source-of-truth: specs/SPEC-rust-core.md § Missing-data (NaN) policy (Window semantics); specs/SPEC-pyo3-bindings.md § Time-range validation
---

# ADR-0040: a bare-date `time_range` end bound means the end of that day

## Context

`time_range` is `tuple[date, date]`, rendered to ISO strings by
`run_validation._time_range_tuple` via `date.isoformat()`, so it reaches
the binding as a bare `YYYY-MM-DD`. The binding's `iso_to_unix_ns`
parses such a string as **midnight**, and
`DatasetStore::time_row_indices` then applies

```rust
if t >= start_ns && t <= end_ns
```

So `["2017-01-01", "2017-01-07"]` selected
`2017-01-01T00:00:00` through `2017-01-07T00:00:00` — six entire days
plus a single instant of the seventh. A user asking for a 7-day window
got 6 days.

This was found sideways, while verifying Task 66: a stored metric value
could not be reproduced with NumPy until the row set was restricted to
the *inclusive-midnight* interpretation (145 rows) rather than the
half-open one (168 rows). The kernel was right; the reading of the
config was wrong. Confirmed by reproducing the kernel's `pearson_r` on
56 of 56 stations under the inclusive filter and only 51 of 56 under the
half-open one.

**Why it survived.** Every satellite store's time axis is exactly one
midnight stamp per day, so the inclusive-midnight window selected
precisely the intended rows and every satellite × satellite result was
correct. The defect is only observable on an axis with sub-daily
resolution, and the only such axis in the project is ISMN — which, until
Task 66, had never produced a metric at all. A wrong `N` here was
therefore indistinguishable from the then-current "produces nothing"
state.

The blast radius is asymmetric and worth stating precisely: this is a
**real data-loss bug for point references and a no-op for rasters**.

## Decision

**When the end bound is a bare date, expand it to the last nanosecond of
that day.** A bound that carries a time component keeps its exact-instant
meaning.

- `["2017-01-01", "2017-01-07"]` → `[2017-01-01T00:00:00.000000000,
  2017-01-07T23:59:59.999999999]`, i.e. the seven whole days.
- `["2017-01-01T06:00:00", "2017-01-07T18:00:00"]` → unchanged
  exact instants, for callers who need a precise boundary.
- The **start** bound is *not* expanded. Midnight is already the
  beginning of the day, and expanding it backwards would silently pull in
  the previous day — not what "from this date" means.
- The expansion happens in `parse_time_range` (the binding's ISO parser),
  so the kernel's `[start_ns, end_ns]` contract stays purely
  instant-based and `SPEC-rust-core.md` decision #8 is untouched.
- `["2017-01-01", "2017-01-01"]` therefore now means the whole of
  2017-01-01 rather than one instant. This is the single most likely
  surprise for an existing caller, and it is the intended reading of a
  single-day range.

## Alternatives considered

### Keep inclusive-at-midnight and document it loudly

- Pros: zero behaviour change; no risk to any existing pinned value; the
  kernel contract stays maximally literal.
- Cons: the footgun stays loaded. A 7-day request on any sub-daily axis
  silently returns 6 days and a point, and the only defence is that a
  user read the docs. Documentation does not fail a test.
- Rejected: the correct answer for date-range semantics is not in
  genuine doubt, and this is exactly the class of silent, plausible-looking
  data loss that the rest of this phase has been about.

### Require an explicit timestamp for exact-instant bounds

- Pros: every boundary is unambiguous; no normalisation rules to
  remember.
- Cons: requires rewriting every config in the repo and every downstream
  config, and the pydantic schema types the field as `date`, so it would
  need a type change too. It also makes the common case (whole days)
  verbose.
- Rejected: it taxes the common case to protect a rare one, and the
  optional-timestamp rule already covers the rare one.

### Normalise the start bound too, for symmetry

- Pros: one rule for both bounds.
- Cons: a symmetric rule is tempting but wrong — expanding a start bound
  backwards pulls in data from before the requested date.
- Rejected: "from this date" already means midnight; only "to this date"
  was ambiguous, and in the direction that loses data.

### Expand in the kernel rather than the binding

- Pros: would also protect a direct Rust caller that builds `TimeRange`
  by hand.
- Cons: `TimeRange` is `{start_ns, end_ns}` — plain instants with no
  record of whether either came from a bare date, so the kernel cannot
  tell an intentional midnight boundary from a defaulted one. The
  information only exists in the binding, at parse time.
- Rejected: not implementable at that layer without a schema change that
  would be larger than the fix.

## Consequences

- Positive: a date range means the days named. `["2017-01-01",
  "2017-01-07"]` is 7 days everywhere.
- Positive: **no satellite × satellite pinned value moves.** Every
  satellite axis is midnight-stamped, and all 7 midnights were already
  inside the old window, so the selected row set is identical. This was
  verified rather than assumed.
- Positive: the fix is confined to one function in the binding, with the
  kernel contract unchanged.
- Negative: **ISMN results change and improve.** The 2017-01-01..07 runs
  recover the truncated part of the 7th, so the in-window row count goes
  from 145 to 168 and the co-valid pair count rises accordingly. The
  station counts recorded in Task 66/67 are the pre-ADR-0040 values and
  move upward; they were re-measured and the docs updated in the same
  change rather than left to drift.
- Negative: `["2017-01-01", "2017-01-01"]` changes meaning from one
  instant to one whole day. Anything relying on the old behaviour to
  select a single timestamp must now pass a full timestamp.
- Negative: the rule is implicit — a bare date is not the same as the
  midnight timestamp it parses to. That asymmetry is the price of
  matching user expectation, and it is pinned by a test using both a
  midnight-stamped and an hourly axis so it cannot regress silently.
- Watch for: a boundary exactly at `23:59:59.999999999` is now included,
  so a dataset stamped at nanosecond resolution at that instant is in
  range. Nothing in the project produces such a stamp, but a future
  reader might.
- Watch for: this does **not** fix the underlying mismatch that an hourly
  reference and a daily comparison still only co-occur on the timesteps
  where both exist. That is a coverage question (Task 71), not a window
  question.

## Cross-references

- `specs/SPEC-rust-core.md` § Missing-data (NaN) policy (Window
  semantics) and Resolved Decisions #8
- `specs/SPEC-pyo3-bindings.md` § Time-range validation
- `crates/pyo3-bindings/src/config.rs` — `parse_time_range`, the sole
  implementation site
- `crates/rust-core/src/dataset/mod.rs` — `time_row_indices`, the
  unchanged inclusive-instants contract
- `tasks/todo.md` — Task 74 (this decision), Tasks 66 and 71
