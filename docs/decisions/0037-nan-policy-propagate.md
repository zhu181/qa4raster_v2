---
status: ACCEPTED
date: 2026-09-26
source-of-truth: specs/SPEC-rust-core.md § Missing-data (NaN) policy
---

# ADR-0037: NaN propagates through every pairwise metric

> **Refined by [ADR-0038](0038-tcol-omits-incomplete-triples.md) and
> [ADR-0039](0039-pairwise-available-case-min-five.md).** This ADR's
> reasoning fixed the `spearman_r` defect and established that **no
> metric may ever rank a NaN**, which stands. Its propagate *policy* is no
> longer the product behaviour for either family: `tcol` omits incomplete
> triples with a minimum sample (ADR-0038), and the pairwise runner now
> compacts to finite pairs with a five-pair floor (ADR-0039). The
> propagate guards in the metric functions remain as a defensive contract
> for direct callers.

## Context

`convert` and `align` write `NaN` to mean "no observation at this
timestep" (`SPEC-align.md` § Aligned Zarr Shape). The Rust kernel is
handed those columns raw — `stream/mod.rs` calls
`pairwise_kernel(metric, ref_col, comp_col)` and
`tcol(ref_col, a, b, 0)` with no NaN filtering — so each metric decides
for itself what a gap means.

Nothing in the spec system said what that decision should be. Three
different answers were live in the kernel at once:

- `pearson_r`, `bias`, `rmsd`, `ubrmsd` **propagated** — NaN arithmetic
  contaminates the result on its own.
- `stats::kendall_tau` **omitted** — it explicitly filtered
  `!a.is_nan() && !b.is_nan()` and then required `m >= 2`, citing
  "matches scipy: `nan_policy='omit'` default".
- `pairwise::spearman_r` did **neither**. `ranks()` detects ties with
  `x[idx[j + 1]] == x[idx[i]]`; since `NaN == NaN` is `false`, every NaN
  became its own singleton "tie group" and was given a distinct rank. An
  all-NaN column therefore ranked to `[1, 2, …, n]` on **both** operands,
  and `pearson_r` on those ranks returned exactly **`1.0`** — a perfect
  correlation computed from nothing.

The failure was invisible to every gate. The ref-tests pin `spearman_r`
against `neo_qa4raster` on fixtures that contain **no NaN**, where
propagate and omit are indistinguishable. It surfaced only on the first
real cross-validation run (NSMC × FY-3C, 2017-01-01..07), where
`spearman_r` came back finite for **1 604 274 of 1 608 531** pixels
(99.7 %) — including **287 409** pixels whose reference and comparison
columns were entirely NaN, reporting exactly `1.0` — while `pearson_r`
correctly returned NaN on all of them.

Re-running the same week's **triple collocation** then exposed the same
defect in a second family. `tcol()`'s guard was `n < 2 || ref_ind > 2`
with no NaN check at all, so an all-NaN length-`T` triple passed the
length test and the arithmetic ran on NaN. The result was
`beta == 1.0`, `err_std_scaled == 0.0` and `snr == +inf` for **every one
of 1 608 531 pixels**, including the **573 625** with zero triple
observations — and because `snr` was `+inf` the run reported
`n_pixels_with_any_metric: 0`, i.e. a run that looked like it had
produced nothing at all while its output arrays looked fully populated
with confident numbers.

Separately, `stats::kendall_tau`'s cited justification was simply
wrong: scipy defaults to `nan_policy='propagate'` for **both**
`spearmanr` and `kendalltau` (verified against scipy 1.17.1; all-NaN
input returns `NaN` in both). Dropping NaNs was itself the divergence.

## Decision

**Every metric propagates NaN: if any element of any operand is NaN, the
metric returns `NaN`, and the guard runs before any ranking or
sorting.** This covers the pairwise family and triple collocation alike.

Specifically:

1. A shared `stats::any_nan(x, y)` helper implements the check, and each
   entry point consults it *before* doing work. `tcol` checks all three
   operands (`any_nan(x, y) || any_nan(x, z)`).
2. The guard is mandatory for order-based metrics even though NaN
   arithmetic propagates for free. `spearman_r` (ranks) and `mad`
   (median) both hide NaN — a sort places NaN arbitrarily and never
   selects it as the median. `mad` was the second leak found, by the new
   test, after `spearman_r`.
3. `stats::kendall_tau`'s NaN-dropping filter is **removed**; it now
   propagates like everything else, which is also what scipy does.
4. Consequently a pixel is scored only where **every** operand is valid
   at **every** timestep in the window. On sparse real data most pixels
   are therefore unscored, and that is the intended answer: a pixel whose
   slot is NaN is a pixel that cannot be used downstream.

## Alternatives considered

### Omit — drop NaN pairs, then require ≥ 2 valid pairs

- Pros: the common convention in some tooling; already implemented in
  `kendall_tau`; on the NSMC × FY-3C run it would have raised the scored
  pixel count from 41 230 to roughly 1.6 M.
- Cons: it silently changes what a pixel *means* — no longer "both
  products observed at the same times" but "whatever pairs happened to
  survive" — so a highly gappy pixel scores as confidently as a complete
  one. It contradicts scipy's default for `spearmanr`/`kendalltau`. To be
  coherent it must also be applied to `pearson_r`/`bias`/`rmsd`/`ubrmsd`,
  moving every metric's values and finite counts at once.
- Rejected: the low yield it "fixes" is a property of the data
  (window and compositing coverage in `convert`), not of the metric — and
  scoring on thinner data to make a number look better is precisely the
  wrong trade. If omit is ever wanted it belongs behind an explicit
  per-run option with its own ADR, never as an implicit per-metric
  default.

### Leave each metric to decide (the status quo)

- Pros: no change; each metric's choice was locally defensible.
- Cons: this is exactly what produced the defect. Four metrics
  propagated, one omitted, one did neither, and no document stated which
  was correct — so a reviewer had nothing to check `spearman_r` against.
- Rejected: incoherence at a module boundary is not a design.

### Propagate by dropping NaN before the kernel sees it

- Pros: one guard in `stream/mod.rs` instead of per-metric checks.
- Cons: `pearson_r` and the deviation metrics need *aligned* pairs;
  pre-filtering per metric would require the stream layer to know each
  metric's semantics, which is a dependency inversion. It would also
  break the `NaN` slot contract in the output zarr, which downstream
  readers use to mean "not scored".
- Rejected: the policy belongs at the metric, where the contract is
  documented and testable in isolation.

## Consequences

- Positive: the kernel has one stated NaN policy, checkable by one test
  per metric. `spearman_r` can no longer invent a correlation. The
  policy agrees with scipy, so it adds **no** divergence to
  `specs/SCHEMA.md`. Per-metric finite counts on a sparse store are now
  comparable rather than differing by orders of magnitude — a grossly
  larger count for one metric is now legible as a bug.
- Positive: `kendall_tau`'s wrong comment ("scipy's default is `omit`")
  is gone, removing a trap for the next reader.
- Negative: `kendall_tau`'s values change on NaN-bearing input (it
  previously scored on surviving pairs). No pinned reference value moves,
  because the ref-test fixtures are NaN-free — which is also why nothing
  caught this, so a NaN-bearing fixture had to be **added**.
- Negative: `mad` and `spearman_r` now pay an extra O(n) pass per pixel.
  Measured cost is negligible (n is the timestep count, typically < 100,
  and the check short-circuits only on NaN), but it is a real extra pass.
- Negative: a metric could still hide NaN by some path not covered by
  the guard — e.g. a new order-based metric added later without the
  check. Mitigated by `every_pairwise_metric_propagates_nan`, which
  enumerates all 13 metrics and fails on any new one that leaks.
- Watch for: the finite-count cliff between "all timesteps valid" and
  "some missing" is steep on real data (41 230 vs ~1.6 M pixels here).
  That is the policy working as intended, but it makes window/compositing
  coverage in `convert` the binding constraint on useful output.

## Cross-references

- `specs/SPEC-rust-core.md` § Missing-data (NaN) policy, and
  § Resolved Decisions #12 (which records this same decision, appended so
  that existing `decision #N` references stay valid)
- `specs/SCHEMA.md` — `spearman_r` / `kendall_tau` / `mad` rows
- `tasks/todo.md` — Task 68
- `crates/rust-core/src/metrics/pairwise.rs` — `spearman_r`, `mad`, and
  the `every_pairwise_metric_propagates_nan` test; `ranks()` is the
  helper whose `==` tie test caused the defect
- `crates/rust-core/src/metrics/stats.rs` — `any_nan`, `kendall_tau`
- `crates/ref-tests/python/test_pipeline_e2e.py` —
  `test_nan_policy_is_propagate_end_to_end`
