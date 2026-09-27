---
status: ACCEPTED
date: 2026-09-26
source-of-truth: specs/SPEC-rust-core.md § Missing-data (NaN) policy
---

# ADR-0038: `tcol` omits incomplete triples; a covariance estimator cannot propagate NaN

## Context

ADR-0037 pinned a single NaN policy for the kernel — **propagate** (any
NaN in any operand yields NaN) — and, for coherence, applied it to
triple collocation as well as the pairwise family. Applying it to `tcol`
was a mistake, and the real 2017-01-01..07 run showed why.

`tcol` receives the same raw aligned columns as the pairwise metrics, so
"propagate" means a pixel is scored only where **all three** satellites
are valid at **all** timesteps. Measured directly from the aligned
stores, the per-pixel triple co-valid count over that window tops out at
**6 of 7** and **no pixel reaches 7**:

| co-valid timesteps | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| pixels | 573 625 | 530 407 | 389 435 | 101 226 | 11 313 | 2 418 | 107 | **0** |

So `tcol` returned **zero** finite values for all 1 608 531 land pixels.
That is not a bug report, it is the policy working as written — and it
means propagate makes `tcol` unusable on satellite data, because the
requirement gets *strictly harder* as the window lengthens: every added
timestep is one more that must be 100 % covered.

The deeper problem is categorical. `tcol` is not a correlation; it is a
**covariance estimator** over a sample. Its inputs are three time series
and its output is a property of the *distribution* they were drawn from,
estimated from however many complete triples exist. Requiring complete
coverage is not a conservative reading of that estimator — it is a
different, and in practice empty, question. The 3×3 sample covariance
with `ddof = 1` has rank at most `m − 1`, so `m ≥ 4` is precisely the
point at which the matrix can be full rank and the estimator well-posed;
`m < 4` cannot produce a meaningful answer no matter how it is computed.

The status quo ante was worse than either policy: before ADR-0037,
`tcol` had **no** NaN guard at all (its only check was
`n < 2 || ref_ind > 2`), so a length-`T` all-NaN triple passed the length
test and the arithmetic ran on NaN, yielding `beta == 1.0`,
`err_std_scaled == 0.0` and `snr == +inf` for every pixel — including the
573 625 with zero triple observations.

## Decision

**`tcol` drops the timesteps where any of the three operands is NaN, and
computes on the surviving triples; fewer than `TCOL_MIN_SAMPLES = 4`
survivors yields an all-NaN result.**

- The pairwise family keeps ADR-0037's propagate policy unchanged. The
  carve-out is specific to `tcol`.
- `TCOL_MIN_SAMPLES = 4` is the mathematical floor, not a tuning knob:
  it is the smallest `m` for which a 3×3 sample covariance with
  `ddof = 1` can be full rank.
- Estimates at `m = 4` are legitimate but very noisy; the floor bounds
  well-posedness, it does not promise precision.
- The `+inf` SNR branch for a genuinely *answered* but degenerate input
  (constant series, where pytesmo's 0/0 gives `+inf`) is **unchanged**.
  That is a pytesmo contract about degenerate *values*, categorically
  different from missing data, and ADR-0030 governs it.
- This is a deliberate divergence from pytesmo, whose
  `pytesmo.metrics.tcol` runs `np.cov` and therefore propagates NaN. Per
  ADR-0029 the divergence is carried by a per-metric simpler-Python
  reference — `crates/ref-tests/references/next_qa4raster_refs/tcol.py`,
  which already existed and now implements this rule — and recorded in
  the `specs/SCHEMA.md` tcol rows.

## Alternatives considered

### Keep uniform propagate (the ADR-0037 status quo)

- Pros: one policy for every metric; no divergence from pytesmo; no new
  reference semantics to maintain.
- Cons: `tcol` yields exactly zero on the only real data available, and
  monotonically less as the window grows. A metric that cannot produce a
  value is not a stricter metric, it is an absent one.
- Rejected: uniformity is not worth an estimator that can never answer.

### Keep propagate, and fix it on the data side

- Pros: leaves metric semantics alone; the "real" problem is that
  coverage is thin.
- Cons: it does not work. Even a denser composite cannot make three
  independent sun-synchronous satellites co-valid on *every* timestep
  without discarding the timesteps that make the sample informative —
  and the requirement scales with the window, so more data makes it
  worse. Coverage is also a separate, real problem (Task 71) that
  deserves its own fix.
- Rejected: it asks the data to satisfy a constraint the estimator never
  needed.

### Drop NaN but keep `m >= 2` (mirror the old degenerate guard)

- Pros: smallest change; the existing `n < 2` guard already reads that
  way.
- Cons: at `m = 2` the covariance matrix is rank 1 and at `m = 3` it is
  rank ≤ 2, so `cov[j][k]` is zero and the SNR/`err_std` ratios are 0/0 —
  exactly the `err_std == 0` / `+inf` degeneracy that made the pre-fix
  output look populated while being meaningless. It would admit 504 499
  pixels, 497 061 of them from `m ∈ {2, 3}`, i.e. almost entirely
  garbage.
- Rejected: it re-creates the original defect in a smaller form.

### A statistically motivated floor well above 4 (e.g. `m >= 10` or `m >= 30`)

- Pros: SNR estimates from a handful of triples are extremely noisy, so a
  larger floor gives more trustworthy numbers.
- Cons: any such number is arbitrary and data-dependent; it would become
  an undocumented tuning knob, and it cannot be justified from the
  estimator's algebra the way `m ≥ 4` can.
- Rejected for now: `4` is the defensible floor. If a precision
  threshold is ever needed it should be an explicit, per-run,
  documented option — not a silently chosen constant.

## Consequences

- Positive: `tcol` produces values from the data it actually has.
  Applying the rule to the measured distribution admits the 13 838
  pixels with `m ≥ 4` instead of zero.
- Positive: the `m ≥ 4` floor removes the `m ∈ {2, 3}` population that
  was structurally incapable of a well-posed covariance — the same
  degenerate `err_std == 0` / `snr == +inf` output that previously
  masqueraded as a result.
- Negative: a real, documented divergence from pytesmo. `specs/SCHEMA.md`
  must keep the tcol Reference column pointed at the per-metric ref and
  never at pytesmo, and the ref implementation must track the kernel
  exactly or the divergence silently becomes a bug.
- Negative: `tcol` values now depend on the *window*, because the sample
  is "whatever triples survived". A pixel scored at `m = 4` and the same
  pixel at `m = 30` are not comparable without knowing `m`, which the
  output does not currently record. Anyone comparing tcol across windows
  must be aware of this.
- Negative: `tcol` runs a NaN scan and a compaction over every pixel, so
  it is slower per pixel than the propagate path.
- Watch for: `err_std == 0` is still reachable for a genuine constant
  series and still yields `snr == +inf`. That is pytesmo's documented
  contract, but it can now appear at `m ≥ 4`, so a `+inf` in the output
  should be read as "answered, but degenerate values" rather than "no
  data".
- Watch for: this decision is about `tcol` only. If a *fourth* family is
  ever added, do not assume either policy applies to it — decide it on
  the estimator's algebra, as was done here.

## Cross-references

- `specs/SPEC-rust-core.md` § Missing-data (NaN) policy (the carve-out and
  `TCOL_MIN_SAMPLES`), and § Changelog Task 70
- `specs/SCHEMA.md` — the tcol rows and the divergence discussion
- `docs/decisions/0037-nan-policy-propagate.md` — the policy this refines
- `docs/decisions/0030-tcol-err-std-beta-scaling.md` — the `err_std * beta`
  convention and the degenerate `+inf` contract, both unchanged
- `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md` — why
  a divergence needs a per-metric simpler-Python reference
- `tasks/todo.md` — Task 70
- `crates/rust-core/src/metrics/tcol.rs` —
  `TCOL_MIN_SAMPLES`, the drop-and-compact path
- `crates/ref-tests/references/next_qa4raster_refs/tcol.py` — the
  per-metric reference that must stay in lockstep
