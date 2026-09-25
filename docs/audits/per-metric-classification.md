# Per-metric classification audit

> Generated for Task 20 of the Phase 6 deprecation cleanup plan.
> Records the per-metric reference target for every metric in
> `specs/SCHEMA.md` per
> [`ADR-0029`](../decisions/0029-pytesmo-pinned-with-per-metric-references.md).

> Date: 2026-09-22
> Source: `docs/intent/deprecate-neo_qa4raster.md` § Success criteria 3.

## Summary

- Total metrics classified: **19**
  - Pairwise: **13** (`pearson_r`, `spearman_r`, `kendall_tau`, `bias`,
    `rmsd`, `ubrmsd`, `mse_decomposition`, `nrmsd`, `aad`, `mad`, `msd`,
    `nash_sutcliffe`, `index_of_agreement`)
  - Tcol: **3** (`snr`, `err_std`, `beta`)
  - Stability: **3** (`bulk|slopeR`, `bulk|slopeBIAS`, `bulk|slopeurmsd`)
- Reference target, counted **per metric** (this is what the
  § Classification table below shows, and what `specs/SCHEMA.md`'s
  Reference column mirrors):
  - `pytesmo`: **10**
  - per-metric simpler-Python ref: **9** — 3 pairwise (ADR-0014),
    3 tcol (ADR-0030), 3 stability (ADR-0012)
- Implementations backing those 9 metrics: **5 modules** under
  `crates/ref-tests/references/` — `spearman_r.py`, `kendall_tau.py`,
  `mad.py`, `tcol.py` (all 3 tcol rows), `theil_sen_per_decade.py`
  (all 3 stability rows).
- cross-cutting: **1** (the bootstrap CI `(lower, upper)` tuple shape is
  not a standalone metric, so it has no Reference row; it is encoded in
  the per-metric outputs of every pairwise and tcol metric whenever
  `config.bootstrap` is `Some` — ADR-0013).
- Flagged for new ADR: **1** (a single bundled ADR for the tcol
  `err_std * beta` scaling convention — filed as ADR-0030, ACCEPTED).
- TBD (couldn't classify without further info): **0**.

> **Correction (2026-09-25).** The first three counts above previously
> read "pytesmo target: **14** / per-metric simpler-Python ref: **5** /
> cross-cutting: **0** / Flagged for new ADR: **1**". Those numbers did
> not reconcile with the § Classification table in this same document,
> which labels 10 metrics `pytesmo` and 9 `per-metric simpler-Python
> ref`: the 14 was derived by subtracting the *module* count (5) from
> the *metric* count (19), and the divergence tally omitted ADR-0012
> (the stability family) while counting the tcol family as 2 rather than
> 3. Corrected to count per metric, with the module count stated
> separately. The table below was always the accurate reading — no
> classification changed.

## Classification table

| Metric                  | Family    | Reference                                | ADR / Note                                              |
|-------------------------|-----------|------------------------------------------|---------------------------------------------------------|
| `pearson_r`             | pairwise  | `pytesmo`                                | Standard Pearson correlation; pytesmo and Rust agree.   |
| `spearman_r`            | pairwise  | `per-metric simpler-Python ref`          | ADR-0014 (tie-handling: scipy-style average ranks)      |
| `kendall_tau`           | pairwise  | `per-metric simpler-Python ref`          | ADR-0014 (tie-handling: scipy-style τ-b)                |
| `bias`                  | pairwise  | `pytesmo`                                | `mean(x - y)`; pytesmo's `bias` matches.                |
| `rmsd`                  | pairwise  | `pytesmo`                                | Standard RMSD; matches pytesmo's `rmsd`.                |
| `ubrmsd`                | pairwise  | `pytesmo`                                | Unbiased RMSD; matches pytesmo's `ubrmsd`.             |
| `mse_decomposition`     | pairwise  | `pytesmo`                                | Reference target is pytesmo. Component **order** was wrong in the first pass of this audit and is corrected by ADR-0033: the tuple is `(mse, mse_corr, mse_bias, mse_var)`, pytesmo's documented order — not the historical `(mse, bias, var, corr)`. See § `mse_decomposition` below. |
| `nrmsd`                 | pairwise  | `pytesmo`                                | Normalised RMSD; matches pytesmo's `nrmsd`.             |
| `aad`                   | pairwise  | `pytesmo`                                | Average absolute deviation; matches pytesmo.           |
| `mad`                   | pairwise  | `per-metric simpler-Python ref`          | ADR-0014 (R-type-7 median, not lower-middle)            |
| `msd`                   | pairwise  | `pytesmo`                                | `mean((x - y)²)`; matches pytesmo's `msd`.             |
| `nash_sutcliffe`        | pairwise  | `pytesmo`                                | Nash–Sutcliffe efficiency; matches pytesmo.            |
| `index_of_agreement`    | pairwise  | `pytesmo`                                | Willmott's index; matches pytesmo.                      |
| `snr`                   | tcol      | `per-metric simpler-Python ref`          | NEW ADR (tcol `err_std * beta` scaling convention; see "Flagged for new ADR" below). The SNR formula itself matches pytesmo, but the per-metric ref is required because the Rust kernel emits `err_std_scaled` and the per-metric ref must encode the same scaling convention. |
| `err_std`               | tcol      | `per-metric simpler-Python ref`          | NEW ADR (tcol `err_std * beta` scaling convention; the metric column name is `err_std` but the Rust kernel emits the scaled value `err_std * beta`, matching pytesmo's `err_std` output for the named column). |
| `beta`                  | tcol      | `per-metric simpler-Python ref`          | NEW ADR (tcol `err_std * beta` scaling convention; `beta[ref_ind] == 1.0` by definition, matching pytesmo). |
| `bulk\|slopeR`          | stability | `per-metric simpler-Python ref`          | ADR-0012 (hand-rolled Julian-year axis)                 |
| `bulk\|slopeBIAS`       | stability | `per-metric simpler-Python ref`          | ADR-0012 (hand-rolled Julian-year axis); same Theil-Sen kernel as `bulk\|slopeR`, so the divergence and ref apply uniformly. |
| `bulk\|slopeurmsd`      | stability | `per-metric simpler-Python ref`          | ADR-0012 (hand-rolled Julian-year axis); same Theil-Sen kernel as `bulk\|slopeR`, so the divergence and ref apply uniformly. |

> Note on the bootstrap CI cross-cutting concern: ADR-0013's `(lower, upper)`
> tuple shape is a *shape* convention, not a metric. It is encoded in the
> per-metric outputs for every pairwise and tcol metric whenever
> `config.bootstrap` is `Some`. It is therefore covered by the
> per-metric simpler-Python refs above; it does not need its own row.

## Per-metric rationale

The bulk of the metrics are `pytesmo` because they are textbook definitions
(`bias`, `rmsd`, `ubrmsd`, `nrmsd`, `aad`, `msd`, `nash_sutcliffe`,
`index_of_agreement`) or because the Rust kernel's docstring traces the
formula to a specific `pytesmo.metrics.*` function (`pearson_r`,
`mse_decomposition`). Each is a faithful port with a docstring that names
the pytesmo contract; the ref-tests pin against pytesmo on a documented
fixture. No further notes are needed for those.

The non-obvious classifications follow.

### `spearman_r` / `kendall_tau` / `mad`

**Reference:** `per-metric simpler-Python ref` (ADR-0014)
**Rationale:** pytesmo uses scipy-style average ranks for Spearman and
Kendall, and R-type-7 quantile (interpolated median) for MAD. The Rust
kernel matches this (per ADR-0014). The per-metric ref in
`crates/ref-tests/references/` (TBD until Phase 6b lands) encodes the same
scipy-style average ranks / R-type-7 median as the kernel; the relaxed
tolerance rows in `crates/ref-tests/src/tolerance.rs` (`spearman_r`
`5e-3`, `kendall_tau` `2e-2`, `mad` `1e-2`) are a belt-and-braces guard
against floating-point drift between Rust and the simpler-Python ref, not
against a divergence from pytesmo.

The Rust implementation comments support this classification:

- `pairwise.rs::spearman_r` calls `ranks(x)` and the `ranks` helper has
  an explicit comment "fractional-rank averaging for ties. Matches
  `scipy.stats.rankdata(method='average')`" — direct match to pytesmo's
  scipy-style rank averaging.
- `pairwise.rs::kendall_tau` delegates to `stats::kendall_tau`, whose
  docstring says "Matches `scipy.stats.kendalltau` (Kendall's τ-b)".
- `pairwise.rs::mad` delegates to `stats::median`, which uses
  `quantile(0.5)` with the comment "R type 7 — `numpy.quantile`'s
  default (`method='linear'`)".

### `snr` / `err_std` / `beta`

**Reference:** `per-metric simpler-Python ref` (NEW ADR — tcol
`err_std * beta` scaling convention; flagged below).

**Rationale:** The Rust kernel's docstring in `tcol.rs::tcol` is explicit:
"matches `pytesmo.metrics.tcol` as implemented in
`neo_qa4raster.indicators.tcol.tcol`. Returns three 3-tuples
`(snr, err_std * beta, beta)`. `beta[ref_ind]` is always `1.0`." The
`TcolResult` struct has a field named `err_std_scaled` with a comment
"Scaled error std (`err_std * beta`) per dataset", and the Rust kernel
emits the scaled value to the `err_std` output array.

This is a **deliberate divergence from a naive reading of pytesmo**:
pytesmo exposes both `err_std` (unscaled) and `err_std_scaled` (or
`err_std * beta`) as separate outputs in some versions, but the
`neo_qa4raster` schema (and this repo's `TCOL_METRICS` inventory) calls
the second column `err_std` and stores the *scaled* value. The Rust
kernel matches `neo_qa4raster`'s convention because that is what
`specs/SCHEMA.md` documents in the Notes column ("Error standard
deviation per dataset") and because the deprecated sibling is what the
historical output schema was built around. Under ADR-0029's stance, the
scaling convention is a "documented divergence from pytesmo" and needs
its own per-metric simpler-Python ref to encode the convention.

The SNR formula itself is `pytesmo`-faithful (the
`10 * (1 / absdiff).log10()` expression is taken straight from
pytesmo's `metrics.tcol`), and `beta[ref_ind] == 1.0` matches pytesmo's
"reference series has beta = 1 by definition" contract. So the
per-metric ref is short — it just needs to encode
"emit `err_std_scaled` to the `err_std` column".

### `bulk|slopeR` / `bulk|slopeBIAS` / `bulk|slopeurmsd`

**Reference:** `per-metric simpler-Python ref` (ADR-0012)
**Rationale:** All three stability metrics share the same Theil-Sen
kernel (`stats::theil_sen_per_decade`), which computes the median of
pairwise slopes `(y_j - y_i) / (x_j - x_i)`. The Rust kernel hand-rolls
the year axis via `1970 + epoch_seconds / 31_557_600` (the Julian-year
approximation) rather than depending on `chrono` / `time`. ADR-0012
records this choice; the formula is documented to match pytesmo
"exactly" (per ADR-0012 § "Consequences" bullet "matches the pytesmo
convention exactly"). The per-metric ref in `crates/ref-tests/references/`
is the canonical reference target because the ref-tests cannot assume
that the simpler-Python ref has access to the same `decode_years`
helper — it must reproduce the Julian-year approximation in Python.

The docstring of `stats::theil_sen_per_decade` supports this: "Returns
`slope * 10` (the 'per-decade' convention used by
`neo_qa4raster.indicators.stability.theil_sen_per_decade`)." The
formula matches `scipy.stats.theilslopes` and the year axis matches
pytesmo's convention. The classification applies uniformly to all three
stability rows because they share one kernel.

### `mse_decomposition`

**Reference:** `pytesmo`
**Rationale:** The formula is a textbook identity —
`mse == mse_corr + mse_bias + mse_var` — and the unit test
`mse_decomposition_invariant` confirms it. The **component order**,
however, is part of the contract, and the first pass of this audit
verified only the identity: it concluded "matches pytesmo's
`mse_decomposition`; no divergence from pytesmo; no ADR needed"
without comparing component positions.

That conclusion was wrong. pytesmo 0.18.1's
`pytesmo.metrics.pairwise.mse_decomposition` documents and returns
`(mse, mse_corr, mse_bias, mse_var)`. The kernel emitted
`(mse, mse_bias, mse_var, mse_corr)`, inherited from the historical
`neo_qa4raster` schema. The values agree to ~1e-15; only their
positions differed, and index 0 (the MSE) is identical in both
orders — which is why the pipeline, which reads slot 0 only, never
noticed.

Resolved by **ADR-0033**: the kernel now emits pytesmo's order. No
per-metric simpler-Python reference is needed for this metric. The
regression is pinned by
`mse_decomposition_component_order_matches_pytesmo` in
`crates/rust-core/src/metrics/pairwise.rs` and by the slot-by-slot
comparison against `fixtures/expected/mse_decomposition.npy` in
`crates/ref-tests/tests/metric_equivalence.rs`.

**Lesson recorded for future audits:** verifying a decomposition's
algebraic identity says nothing about the order of its tuple. Compare
the *shape and position* of each returned element against the
reference, not just the arithmetic relationship between them.

## Flagged for new ADR

One ADR is needed by this audit:

- **Tcol `err_std * beta` scaling convention (ADR-0030, ACCEPTED —
  see the caveat below).**
  Reason: the `err_std` column in the tcol output schema stores the
  *scaled* error standard deviation (`err_std[i] * beta[i]`), matching
  `neo_qa4raster`'s historical convention. pytesmo exposes `err_std` and
  `err_std_scaled` as semantically distinct outputs in some versions;
  the per-metric simpler-Python ref needs to encode which one is emitted
  to which column. A new ADR would document the convention and the
  rationale ("`neo_qa4raster`'s schema names the scaled column
  `err_std`; `next_qa4raster` keeps that naming for downstream
  compatibility"). The user should decide whether to write this ADR.

## TBD items

None. Every metric in `specs/SCHEMA.md` is classified.

(If a future audit wants to pin pytesmo *versions* — e.g. "tested against
pytesmo 0.15.x" — that is a separate audit and is out of scope here.)

## Cross-references

- `specs/SCHEMA.md` — the metric inventory this audit classifies. The
  Reference column for every TBD row is replaced by the values above.
- `docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md` —
  the correctness stance.
- `docs/decisions/0012-handrolled-theil-sen-year-axis.md` — stability
  metrics.
- `docs/decisions/0013-bootstrap-ci-tuple-shape.md` — bootstrap CI shape
  (cross-cutting, not a metric).
- `docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md` —
  Spearman / Kendall / MAD.
- `crates/rust-core/src/metrics/{pairwise,tcol,stability,bootstrap,stats}.rs`
  — Rust implementations; docstrings inform the classification.
- `docs/intent/deprecate-neo_qa4raster.md` § Success criteria 3 — the
  upstream requirement this audit satisfies.
