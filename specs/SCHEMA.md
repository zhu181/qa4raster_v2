# Metric Schema — `next_qa4raster`

> Authoritative metric inventory for `next_qa4raster`. This spec owns
> the list of metrics + their shapes; both the Rust kernel and the
> Python readers consume it. Replaces the cross-reference to
> `D:/1_Sources/neo_qa4raster/src/neo_qa4raster/io/schema.py` that
> was used in earlier versions of this repo.

> Per-metric correctness stance: see
> [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md).
> This spec records each metric's *reference target* (pytesmo default,
> or per-metric simpler-Python ref for documented divergences). The
> per-metric classification audit has landed — see
> [`docs/audits/per-metric-classification.md`](../docs/audits/per-metric-classification.md)
> — so every Reference cell below is concrete and no `TBD` markers
> remain.

## Status

**APPROVED.** Source of truth for the metric inventory. Per-metric
classification (which metrics need per-metric simpler-Python refs)
is complete; the audit is
[`docs/audits/per-metric-classification.md`](../docs/audits/per-metric-classification.md).
The inventory itself (names + shapes) mirrors
`crates/rust-core/src/dataset/schema.rs` and was originally
transcribed from the deprecated sibling's
`D:/1_Sources/neo_qa4raster/src/neo_qa4raster/io/schema.py`
(`PAIRWISE_METRICS`, `TCOL_METRICS`, `STABILITY_METRICS`).

Consumers must not treat the sibling's schema file as a contract:
where this spec and the sibling disagree, this spec wins.

## Overview

The Rust kernel implements three metric families, each with a
distinct (input shape, output shape) contract:

| Family    | Input shape                  | Output shape         |
|-----------|------------------------------|----------------------|
| Pairwise  | `(T, N)` aligned timeseries  | `(N,)` per-metric    |
| Tcol      | `(T, N)` aligned timeseries  | `(N, 3)` triple      |
| Stability | `(T, N)` aligned timeseries  | `(N,)` per-decade    |

Where:

- `T` = number of timestamps after alignment (= reference's time
  axis length, per `specs/SPEC-align.md`).
- `N` = number of pixels (per `specs/SPEC-rust-core.md` per-pixel-
  batch streaming model, ADR-0010-style).

The three families' input shape is identical by construction — every
family operates on the same `(T, N)` aligned timeseries produced by
the `align` step. The families differ only in what they compute per
pixel and how the result is laid out.

### Output shape kinds

The Rust schema names the output shape with three string tags that
match the value column in the deprecated sibling's `schema.py`
("scalar", "vec3", "tuple4"). Mapping to the pixel-batch convention
above:

| Tag      | Pixel-batch shape     | Used by                                |
|----------|-----------------------|---------------------------------------|
| `scalar` | `(N,)`                | All pairwise (except mse_decomposition); all stability |
| `vec3`   | `(N, 3)`              | All tcol                              |
| `tuple4` | `(N, 4)`              | `mse_decomposition` only              |

`tcol` payload ships the three metrics as separate arrays (each
`(N, 3)`), not as a single `(N, 3, 3)` array; this matches the
deprecated sibling's `vec3` convention.

## Reference stance per metric

For each metric, the **Reference** column in the tables below points
at one of:

- **pytesmo** — when the metric's pytesmo-documented output is the
  reference target. Default per ADR-0029.
- **per-metric simpler-Python ref + ADR-NNNN** — when the metric has
  a documented divergence from pytesmo. The per-metric reference
  implementation in `crates/ref-tests/references/` is the target. The
  relevant ADR explains the divergence.

There is no longer a `TBD` state: the Layer-1 classification audit
has landed and every cell is filled in.

The divergence ADRs at the time of writing:

- ADR-0012 (hand-rolled Theil-Sen year axis; no `chrono` / `time`
  dep).
- ADR-0013 (bootstrap CI tuple shape `(lower, upper)`).
- ADR-0014 (tie-handling: Rust averages ranks; `neo_qa4raster` does
  not — affects Spearman, Kendall, MAD).
- ADR-0030 (`err_std` column carries the *scaled*
  `err_std * beta` value for tcol).
- ADR-0033 (`mse_decomposition` emits pytesmo's component order).

These are reflected in the tables below. Every other metric's
**Reference** is `pytesmo`.

Independently of those divergences, **NaN handling is uniform across
every metric in the pairwise family**, and it is a *runner-level*
available-case rule: the streaming kernel compacts each `(reference,
comparison)` pixel pair to its mutually-finite timesteps and requires at
least 5 surviving pairs, else every pairwise metric on that pixel is NaN
(ADR-0039, which amends ADR-0037's propagate policy). The metric
functions themselves still return NaN when handed a NaN, so that no
direct caller — and in particular no rank helper — can manufacture a
finite correlation from missing data (ADR-0037; Task 68).

This does **not** move the pairwise rows off `pytesmo` as their Reference:
the metric functions remain bit-exact to pytesmo/scipy on the pairs they
are given, and the divergence is in *which pairs the runner supplies*.
Every ref-test fixture is complete, where available-case and propagate
coincide, so no pinned reference value moves and no new per-metric
reference is required. Reproducing a `next_qa4raster` number with
pytesmo directly therefore requires applying the same finite-pair filter
first.

The **tcol family is a real divergence at the metric level**: it drops the
timesteps where any of the three operands is non-finite and requires at
least 4 surviving triples, where pytesmo's `tcol` runs `np.cov` and
therefore propagates NaN (ADR-0038). Treat the tcol rows' Reference as
the per-metric simpler-Python ref, not pytesmo.

## Pairwise metrics

The pairwise family computes one value per (pixel, comparison) pair
for each metric. Input is the aligned `(T, N)` timeseries; output is
`(N,)` per metric (with `mse_decomposition` producing `(N, 4)`
instead).

The shape tags below match the deprecated sibling's `PAIRWISE_METRICS`
value column byte-for-byte.

| Name                 | Shape tag | Pixel-batch shape | Reference                                        | Notes |
|----------------------|-----------|-------------------|--------------------------------------------------|-------|
| `pearson_r`          | `scalar`  | `(N,)`            | pytesmo                                         |       |
| `spearman_r`         | `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0014         | Tie-handling: scipy-style average ranks; `neo_qa4raster`'s PyTorch path uses ordinal ranks and diverges from pytesmo on tied data. NaN: **available-case, min 5 pairs** (runner) per ADR-0039; propagate inside the metric per ADR-0037. |
| `kendall_tau`        | `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0014         | Tie-handling: scipy-style τ-b; `neo_qa4raster` uses hand-rolled O(N²) concordance that diverges on tied ranks. NaN: **available-case, min 5 pairs** (runner) per ADR-0039; propagate inside the metric per ADR-0037, which this metric previously got wrong by dropping NaN pairs itself. |
| `bias`               | `scalar`  | `(N,)`            | pytesmo                                         | Mean error (comparison − reference). NaN: **available-case, min 5 pairs** (runner) per ADR-0039. |
| `rmsd`               | `scalar`  | `(N,)`            | pytesmo                                         | Root-mean-square deviation. |
| `ubrmsd`             | `scalar`  | `(N,)`            | pytesmo                                         | Unbiased RMSD (after bias removal). |
| `mse_decomposition`  | `tuple4`  | `(N, 4)`          | pytesmo                                         | The 4-tuple is `(mse, mse_corr, mse_bias, mse_var)` — pytesmo's **documented return order** (ADR-0033). The only pairwise metric that is not a scalar. Index 0 is the MSE itself; index 0 is also the only component the result zarr stores (the streaming runner reads slot 0 only). |
| `nrmsd`              | `scalar`  | `(N,)`            | pytesmo                                         | Normalised RMSD (RMSD / range of reference). |
| `aad`                | `scalar`  | `(N,)`            | pytesmo                                         | Average absolute deviation. |
| `mad`                | `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0014         | Tie-handling: R-type-7 quantile (interpolates between the two middle values for even-sized inputs); `neo_qa4raster`'s `tensor.median()` returns the lower middle value. |
| `msd`                | `scalar`  | `(N,)`            | pytesmo                                         | Median signed deviation. |
| `nash_sutcliffe`     | `scalar`  | `(N,)`            | pytesmo                                         | Nash–Sutcliffe model efficiency. |
| `index_of_agreement` | `scalar`  | `(N,)`            | pytesmo                                         | Willmott's index of agreement. |

When bootstrap is `Some`, every pairwise metric also produces a CI
array. See [Bootstrap CI shape (cross-cutting)](#bootstrap-ci-shape-cross-cutting)
below.

## Tcol metrics

The tcol (triple collocation) family computes a triple of values per
pixel per metric: `(snr, err_std, beta)`, one element per dataset in
the triple. Output shape `(N, 3)` per metric.

The three tcol metrics share the `vec3` shape tag; each is emitted as
a separate array (not as a `(N, 3, 3)` bundle) to match the deprecated
sibling's `TCOL_METRICS` value column.

| Name      | Shape tag | Pixel-batch shape | Reference | Notes |
|-----------|-----------|-------------------|-----------|-------|
| `snr`     | `vec3`    | `(N, 3)`          | per-metric simpler-Python ref + ADR-0030 + ADR-0038 | Signal-to-noise ratio per dataset of the triple. The per-metric ref encodes the `err_std * beta` scaling convention; see `docs/audits/per-metric-classification.md`. NaN: **omit incomplete triples, min sample 4** per ADR-0038 — diverges from pytesmo, which propagates via `np.cov`. Also NaN when the estimated error variance fraction `|ratio − 1|` is `≥ 1`, i.e. the estimated error is at least as large as the whole signal and no valid three-way decomposition exists (Task 108; pytesmo would return a negative dB value). |
| `err_std` | `vec3`    | `(N, 3)`          | per-metric simpler-Python ref + ADR-0030 + ADR-0038 | Error standard deviation per dataset, emitted as `err_std * beta` per the historical `neo_qa4raster` schema (the `err_std` column carries the *scaled* value); see `docs/audits/per-metric-classification.md`. NaN: **omit incomplete triples, min sample 4** per ADR-0038 — diverges from pytesmo, which propagates via `np.cov`. Also NaN when `beta < 0`, since `err_std * beta` would be a negative standard deviation (Task 108). |
| `beta`    | `vec3`    | `(N, 3)`          | per-metric simpler-Python ref + ADR-0030 + ADR-0038 | Sensitivity (β) per dataset; `beta[ref_ind] == 1.0` by definition — confirmed as the reference's pinned scale, not an artefact. Per-metric ref encodes the `err_std * beta` scaling convention used by the kernel; see `docs/audits/per-metric-classification.md`. NaN: **omit incomplete triples, min sample 4** per ADR-0038 — diverges from pytesmo, which propagates via `np.cov`. |

When bootstrap is `Some`, every tcol metric also produces a CI array.
See [Bootstrap CI shape (cross-cutting)](#bootstrap-ci-shape-cross-cutting)
below.

## Stability metrics

The stability family computes per-decade trend slopes. Output shape
`(N,)` for the point estimate; CIs are intentionally **not** emitted
in v1 (per ADR-0013).

Stability metric names carry a `bulk|` prefix per the deprecated
sibling's `STABILITY_METRICS` keys. The Rust enum variants
(`StabilityMetric::*`) are bare; the `metric_name()` method returns
the full prefixed key.

| Name             | Shape tag | Pixel-batch shape | Reference                                          | Notes |
|------------------|-----------|-------------------|--------------------------------------------------|-------|
| `bulk|slopeR`    | `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0012         | Slope of the reference itself. The per-metric simpler-Python ref is the canonical reference target because the Rust hand-rolls the year axis (Julian-year approximation) rather than depending on `chrono` / `time`; ADR-0012 documents the formula. |
| `bulk|slopeBIAS` | `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0012         | Slope of the bias series. Same Theil-Sen kernel as `bulk|slopeR`; the per-metric ref encodes the hand-rolled Julian-year axis (ADR-0012). |
| `bulk|slopeurmsd`| `scalar`  | `(N,)`            | per-metric simpler-Python ref + ADR-0012         | Slope of the unbiased RMSD series. Same Theil-Sen kernel as `bulk|slopeR`; the per-metric ref encodes the hand-rolled Julian-year axis (ADR-0012). |

Stability CIs are intentionally **not** emitted in v1. See
[Bootstrap CI shape (cross-cutting)](#bootstrap-ci-shape-cross-cutting)
below for the cross-cutting rule.

## Bootstrap CI shape (cross-cutting)

When `config.bootstrap` is `Some`, every metric family that emits CIs
in v1 gets a CI array with a trailing length-2 axis `(lower, upper)`.
Per [ADR-0013](../docs/decisions/0013-bootstrap-ci-tuple-shape.md):

- `pairwise_<ci>_<metric>_ci` shape `(N, 2)`.
- `tcol_<metric>_ci` shape `(N, 3, 2)`.
- Stability CIs are intentionally **not** emitted in v1.

When `config.bootstrap` is `None`, no `_ci` arrays are written.

The `(lower, upper)` tuple convention was confirmed at the Phase 2
checkpoint and supersedes the flat-pair alternative (separate
`_lower` / `_upper` arrays) that the deprecated sibling's historical
output used.

## Migrating from `neo_qa4raster` cross-reference

Previously this spec was a cross-reference to
`D:/1_Sources/neo_qa4raster/src/neo_qa4raster/io/schema.py` (the
`PAIRWISE_METRICS`, `TCOL_METRICS`, `STABILITY_METRICS` dicts). The
inventory above was transcribed from that file and from
`crates/rust-core/src/dataset/schema.rs`. The sibling is now
deprecated and frozen (per
[`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md));
future metric additions land here first, then in the Rust schema,
then in the Python reader.

The cross-reference in `crates/rust-core/tests/schema_smoke.rs`
(filesystem walk to the sibling) is removed in a separate task; that
test was the live enforcement of "Rust ↔ Python schema parity" while
the Python schema was authoritative, and becomes a no-op once this
spec is the source of truth.

## Inventory shape summary

For convenience, the full inventory in `(family, name, shape_tag)`
form (19 metrics total: 13 pairwise + 3 tcol + 3 stability):

| Name                | Family    | Shape tag |
|---------------------|-----------|-----------|
| `pearson_r`         | pairwise  | `scalar`  |
| `spearman_r`        | pairwise  | `scalar`  |
| `kendall_tau`       | pairwise  | `scalar`  |
| `bias`              | pairwise  | `scalar`  |
| `rmsd`              | pairwise  | `scalar`  |
| `ubrmsd`            | pairwise  | `scalar`  |
| `mse_decomposition` | pairwise  | `tuple4`  |
| `nrmsd`             | pairwise  | `scalar`  |
| `aad`               | pairwise  | `scalar`  |
| `mad`               | pairwise  | `scalar`  |
| `msd`               | pairwise  | `scalar`  |
| `nash_sutcliffe`    | pairwise  | `scalar`  |
| `index_of_agreement`| pairwise  | `scalar`  |
| `snr`               | tcol      | `vec3`    |
| `err_std`           | tcol      | `vec3`    |
| `beta`              | tcol      | `vec3`    |
| `bulk|slopeR`       | stability | `scalar`  |
| `bulk|slopeBIAS`    | stability | `scalar`  |
| `bulk|slopeurmsd`   | stability | `scalar`  |

Counts: 13 pairwise / 3 tcol / 3 stability / 19 total.

## Classification provenance

Every `Reference` cell above resolves to one of:

- `pytesmo` — the audit confirmed pytesmo's output is the reference
  target.
- `per-metric simpler-Python ref` + ADR-NNNN — the audit identified a
  divergence from pytesmo for that metric, with the ADR that documents
  the divergence.

The audit is
[`docs/audits/per-metric-classification.md`](../docs/audits/per-metric-classification.md).
The per-metric simpler-Python references live in
`crates/ref-tests/references/`.

## Changelog

- **2026-09-25 — Layer-1 classification audit backfilled into the
  Changelog (Task 20).** The Reference column was populated by the audit
  on 2026-09-22 (`docs/audits/per-metric-classification.md`, commit
  `e8d096e`), but the Changelog entry Task 20 called for was never
  written — the findings lived only in the audit file. Backfilled here,
  and the `(proposed)` qualifier dropped from the three tcol rows now
  that [ADR-0030](../docs/decisions/0030-tcol-err-std-beta-scaling.md)
  is ACCEPTED. The partition of the 19 metrics, per the audit's own
  classification table:
  - **`pytesmo` target — 10 metrics:** `pearson_r`, `bias`, `rmsd`,
    `ubrmsd`, `mse_decomposition`, `nrmsd`, `aad`, `msd`,
    `nash_sutcliffe`, `index_of_agreement`.
  - **per-metric simpler-Python ref — 9 metrics**, implemented by **5
    modules** under `crates/ref-tests/references/`: `spearman_r` /
    `kendall_tau` / `mad` (ADR-0014, tie-handling), `snr` / `err_std` /
    `beta` (ADR-0030, tcol `err_std * beta` scaling + the scalar
    `ref_ind = 0` projection), and `bulk|slopeR` / `bulk|slopeBIAS` /
    `bulk|slopeurmsd` (ADR-0012, Theil-Sen Julian-year axis — one
    module, `theil_sen_per_decade.py`, covers all three rows).
  - **cross-cutting, no row — the bootstrap CI `(lower, upper)` shape**
    (ADR-0013). It is a shape convention, not a metric, so it has no
    Reference cell.
  - Note: the audit's § Summary states "pytesmo target: 14 /
    per-metric ref: 5 / cross-cutting: 0", which does not reconcile with
    its own table (10 / 9) — it subtracts the *module* count from the
    *metric* count and omits ADR-0012 from the divergence tally. The
    table above is the accurate reading; the audit's Summary was
    corrected on 2026-09-25.
- **2026-09-23 — `mse_decomposition` component order pinned to
  pytesmo's.** The Reference cell already said `pytesmo`; the *order*
  of the 4-tuple was wrong (the spec and the kernel emitted
  `(mse, bias², variance, correlation²)`, pytesmo returns
  `(mse, mse_corr, mse_bias, mse_var)`). Corrected per ADR-0033, which
  also reorders `rust-core`'s kernel to match. No shape change:
  `(N, 4)` either way, and index 0 is the MSE in both orders.
- **2026-09-23 — stale classification prose removed.** The Status
  block, § Reference stance, and the former § TBD markers all claimed
  the per-metric classification was still pending the Layer-1 audit,
  contradicting the tables — every cell had been filled in by Task 20.
  Replaced with § Classification provenance. The § Inventory shape
  summary blurb also claimed "16 metrics total … stability rows are in
  the stability table above" while the very table below it listed all
  19; corrected to 19.

## Cross-references

- [`docs/intent/deprecate-neo_qa4raster.md`](../docs/intent/deprecate-neo_qa4raster.md)
  — upstream intent (Layer 0 / 1 / 2 / 3 / 4 sequencing note).
- [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](../docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md)
  — correctness stance: pytesmo default + per-metric simpler-Python
  ref for documented divergences.
- [`docs/decisions/0012-handrolled-theil-sen-year-axis.md`](../docs/decisions/0012-handrolled-theil-sen-year-axis.md)
  — Theil-Sen year axis divergence (hand-rolled Julian-year
  approximation, no `chrono` / `time` dep).
- [`docs/decisions/0013-bootstrap-ci-tuple-shape.md`](../docs/decisions/0013-bootstrap-ci-tuple-shape.md)
  — bootstrap CI `(lower, upper)` tuple shape.
- [`specs/SPEC-rust-core.md`](SPEC-rust-core.md) — Rust kernel spec;
  this document is its metric inventory.
- [`specs/SPEC-ref-tests.md`](SPEC-ref-tests.md) — ref-test harness;
  consumes this spec for its reference targets.
- [`crates/rust-core/src/dataset/schema.rs`](../crates/rust-core/src/dataset/schema.rs)
  — Rust schema (mirrors this spec).