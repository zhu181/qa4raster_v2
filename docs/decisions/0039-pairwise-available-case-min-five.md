---
status: ACCEPTED
date: 2026-09-26
source-of-truth: specs/SPEC-rust-core.md § Missing-data (NaN) policy
---

# ADR-0039: the pairwise runner is available-case with a five-pair floor

## Context

ADR-0037 pinned **propagate** for the pairwise family: any NaN in either
operand yields NaN. At the time the aligned axis looked like a short,
mostly-complete `(T, N)` tensor — on the satellite × satellite window
`T = 7` and 41 232 of 1 608 531 land pixels carried metrics — so
"score a pixel only where both products observed it at every timestep"
read as a defensible, conservative rule. ADR-0037 explicitly rejected the
alternative, "omit", giving four reasons: that it silently changes what a
pixel *means*; that it contradicts scipy's `nan_policy='propagate'`
default; that applying it to `pearson_r` / `bias` / `rmsd` / `ubrmsd` too
would move every metric's values at once; and that the thin yield was
better fixed by improving window/compositing coverage in `convert`.

Two further runs falsified the premises of reasons (i), (ii) and (iv),
and left (iii) as the real constraint.

**Reason (iv) is not achievable for a point reference.** `align` is
reference-driven and keeps the *whole* reference time axis. On
satellite × ISMN that axis is 77 593 rows — **145** of them inside the
configured 2017-01-01..07 window (the window is inclusive at both ends
with the end at midnight, so it is 145 ISMN timesteps rather than the 168
a half-open reading suggests) — while the satellite contributes 7 daily
values and ISMN reports roughly hourly. Complete coverage would require a
satellite observation at every ISMN timestep, which **no** station can
satisfy on **any** window, and a longer window makes it strictly worse
because every added timestep is one more that must be covered. Measured
on the SMAP × ISMN run, the best-covered station held **84 of 145** valid
rows and the run produced **0** pixels from **771** co-valid pairs.
Compositing can raise the satellite × satellite yield; it cannot rescue
this rule.

**Reason (i) is answerable by construction.** The objection was that
available-case makes a pixel mean "whatever pairs happened to survive".
That is true of a *per-metric* drop and false of a runner-level one: the
runner compacts once per pixel × comparison and hands the *same* pair to
the metric and to its bootstrap CI, so every metric on that pixel is
computed from one identical, well-defined observation set. The finite
counts become equal by construction, not merely "comparable" — which is
strictly stronger than what propagate offered.

**Reason (ii) is now moot.** The metric functions stay bit-exact to
pytesmo/scipy on the pairs they are handed. The divergence lives in
*which pairs the runner supplies*, which is data preparation, not metric
semantics — so no metric moves from its pytesmo reference target to a
per-metric reference, and `specs/SCHEMA.md` needs no new divergence
entries. This is the decisive advantage of compacting centrally rather
than inside each metric: the alternative would have required 10 new
simpler-Python references (one per pytesmo-target metric) to carry a
divergence that is not actually about the metrics.

**Reason (iii) held, and shapes the fix.** Applying available-case
per-metric is what makes it dangerous. Applying it once, centrally, to
all 13 metrics together is what makes it safe.

The cost of the status quo is now measured on every shape:

| shape | under propagate | under available-case (`n >= 5`) |
|---|---|---|
| sat × sat pairwise | 42 430 px with any metric (2.6 %), **0** fully scorable | **543 623** px with any metric, 4 043 fully scorable |
| SMAP × ISMN pairwise | **0** px | **13** of 56 stations |
| FY-3B × ISMN pairwise | **0** px | **24** of 56 stations |
| sat × sat tcol | **0** px (fixed by ADR-0038) | 13 580 px |

Every figure above is **measured**, not projected. The two ISMN rows
are the acceptance evidence for Task 66.

> **Corrected by [ADR-0040](0040-bare-date-end-bound-is-end-of-day.md).**
> The ISMN figures above were measured while a bare-date end bound still
> truncated the final day, so the window held 145 rows rather than 168.
> With the window fixed the same runs give **14** of 56 SMAP stations
> (not 13), 24 of 56 FY-3B stations (unchanged), **107 of 168** valid rows
> for the best-covered station and **874** co-valid pairs. The decision
> itself is unaffected — the numbers were already decisive, and the
> truncation only made them smaller. The satellite × satellite figures
> are unchanged, because that axis is midnight-stamped. On the satellite × satellite
run the per-comparison counts are FY-3C 539 034 and SMAP 8 711 while the
run total is 543 623 — deliberately *not* the sum, because under
available-case a pixel with pairs from both comparisons is scored for
both, so the two sets overlap by 4 122. Under propagate they were
disjoint and the total was the sum. Only 4 043 pixels are fully
scorable, because that requires all five metrics finite and the
correlations are `0/0` on a constant series.

## Decision

**The streaming runner compacts each `(reference, comparison)` pixel pair
to the timesteps where both sides are finite, and scores the pixel only
if at least `MIN_VALID_TIMESTEPS = 5` pairs survive.**

- The compaction happens **once per pixel × comparison**, before the
  metric is dispatched, and the compacted pair is reused for the metric
  and for its bootstrap CI. No metric can be computed from a different
  observation set than its own confidence interval.
- Below 5 pairs every pairwise metric for that pixel/comparison is `NaN`,
  and `n_pixels_with_any_metric` reflects it — the pixel is simply
  unscored.
- The pairwise metric functions keep their propagate guards (Task 68) as a
  **defensive** contract for direct callers. They are no longer the
  product policy, but they remain load-bearing safety: nothing may rank a
  NaN, and a direct caller must not be able to obtain a bogus finite
  correlation.
- `tcol` is unchanged: it keeps its own in-metric drop and
  `TCOL_MIN_SAMPLES = 4` (ADR-0038), because a covariance estimator over
  three series cannot be expressed as a pair compaction.
- **5 is a constant, not a per-run option.** Two runs of the same config
  must not be silently incomparable.
- The stability family is **out of scope here** and explicitly
  un-audited: it consumes the reference column and a year axis rather
  than `(reference, comparison)` pairs, so this compaction does not reach
  it. `scope: "stability"` on gappy data should be treated as unverified
  until that audit is done (filed separately).

## Alternatives considered

### Keep propagate (ADR-0037's rule)

- Pros: no amendment to a fresher decision; one rule for the whole
  kernel; no divergence from pytesmo anywhere, not even in pair
  selection.
- Cons: shape (c) cannot produce a single metric, ever, by construction.
  A rule that no input can satisfy is not a conservative rule.
- Rejected: measured to yield 0 on a shape the project explicitly set out
  to support.

### Compact inside each metric function

- Pros: available-case semantics are visible at the site of the
  computation; a direct caller of `pearson_r` would get available-case
  behaviour automatically.
- Cons: it *is* reason (iii). Every metric would diverge from pytesmo on
  NaN-bearing input, requiring 10 new per-metric simpler-Python
  references under ADR-0029, and the bootstrap would silently see
  un-compacted input unless each metric's CI path were changed too.
- Rejected: large cost, and it relocates a data-preparation decision into
  10 places where it can drift apart.

### Floor of 2 (the old `n >= 2` degenerate guard)

- Pros: maximum yield—roughly 1.2 M pixels at `n >= 3`, and more at 2.
- Cons: `n = 2` defines a correlation but says nothing; and for the
  subset of metrics with a variance denominator it is near-degenerate.
  Reporting it as a metric invites exactly the over-reading that the
  ADR-0037/0038 story is about.
- Rejected: a metric that is technically defined is not automatically
  worth emitting.

### A per-run `min_valid_timesteps` option

- Pros: maximum flexibility; lets a caller trade yield against
  trustworthiness per run.
- Cons: adds public surface to `ValidationConfig`; makes two result sets
  easy to compare wrongly; and the honest default would still have to be
  chosen, so the constant is needed anyway.
- Rejected for now: the constant is sufficient, and a knob can be added
  later when there is a concrete case for one.

### Subset the aligned axis to matched rows before the kernel

- Pros: no metric-semantics change at all; the kernel would see a
  complete axis.
- Cons: does not work. The set of matched rows differs per station, so a
  shared `T` axis cannot be reduced to the complete cases of every pixel
  without inventing one row per pixel — i.e. a per-pixel sample rule,
  which is this decision.
- Rejected: it reduces to the chosen option with extra indirection.

## Consequences

- Positive: shape (c) can produce metrics at all, and the satellite ×
  satellite yield rises from 42 430 pixels with any metric (and 0 fully
  scorable) to **543 623** with any metric (4 043 fully scorable) — a
  12.8× increase at the chosen `n >= 5` floor.
- Positive: all 13 metrics share one observation set per pixel, so their
  finite counts agree **by construction** rather than merely being
  "comparable". The one legitimate exception is degenerate variance — a
  correlation is `0/0` when one operand is constant over the available
  pairs while `bias` / `rmsd` / `ubrmsd` stay defined (measured on
  SMAP × ISMN: 14 vs 17 of 56 stations, the extra 3 all having a constant
  comparison series). Any *other* divergence is now unambiguous evidence
  of a defect — a stronger invariant than propagate gave.
- Positive: no metric changes its reference target, no pinned reference
  value moves (every ref-test fixture is complete, where the two rules
  coincide), and no new per-metric reference is needed.
- Negative: a metric value no longer implies "both products were observed
  across the whole window". A pixel scored at 5 pairs and one scored at
  168 are both reported as a number, and the output does not record how
  many pairs were used. Comparing gappy runs requires knowing the window
  and the coverage; this is the most likely future "wait, why is this
  value like that?" moment, and it is why the floor is a documented
  constant rather than a silent default.
- Negative: a real divergence from pytesmo in *pair selection*, even
  though the metric functions remain bit-exact. Anyone reproducing a
  `next_qa4raster` number with pytesmo directly must apply the same
  finite-pair filter first or the values will differ.
- Negative: the runner does an extra pass plus a small allocation per
  pixel × comparison. `PixelResult` already allocates per pixel, so this
  is not a new cost class, but it is not free.
- Watch for: **the floor hides silent sample starvation.** A pixel with 5
  pairs passes and looks like any other, so a window that is far too
  short will produce a full-looking result set of very noisy numbers
  rather than an obvious emptiness. The failure mode has moved from
  "0 pixels" (loud) to "many weak pixels" (quiet).
- Watch for: stability metrics are not covered. Do not assume
  `scope: "all"` is uniformly available-case until that audit lands.
- Watch for: the bootstrap must consume the compacted pair. If a future
  change routes the bootstrap back to the raw columns, CIs will be
  computed from a different observation set than their point estimate —
  silently, and in the direction of narrower intervals.

## Cross-references

- `specs/SPEC-rust-core.md` § Missing-data (NaN) policy, and § Resolved
  Decisions #12 (amended by this ADR)
- `docs/decisions/0037-nan-policy-propagate.md` — refined for pairwise by
  this ADR; its `spearman_r` fix and its "never rank a NaN" rule stand
- `docs/decisions/0038-tcol-omits-incomplete-triples.md` — the `tcol`
  counterpart, unchanged
- `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md` — why
  keeping the divergence out of the metric functions matters
- `tasks/todo.md` — Tasks 66 and 71
- `crates/rust-core/src/stream/mod.rs` — `MIN_VALID_TIMESTEPS` and the
  compaction in the pairwise dispatch; also the bootstrap call, which
  must keep sharing the compacted pair
- `crates/rust-core/src/metrics/pairwise.rs` — the propagate guards, now
  defensive only
