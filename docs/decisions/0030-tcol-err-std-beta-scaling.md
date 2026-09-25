---
status: ACCEPTED
date: 2026-09-22
source-of-truth: docs/intent/deprecate-neo_qa4raster.md; docs/audits/per-metric-classification.md
---

# ADR-0030: Tcol `err_std` column carries the scaled value (`err_std * beta`)

## Context

The tcol (triple collocation) metric family returns three values per
pixel: `(snr, err_std, beta)`. Output shape is `(N, 3)` — one row per
pixel, three columns per row.

The Rust kernel's `tcol` function in
[`crates/rust-core/src/metrics/tcol.rs`](../../crates/rust-core/src/metrics/tcol.rs)
is documented (and implemented) to return `(snr, err_std * beta, beta)`,
not `(snr, err_std, beta)`. The internal `TcolResult` struct exposes
the scaled value through a field named `err_std_scaled`, with a
comment "Scaled error std (`err_std * beta`) per dataset", and the
kernel emits that scaled value to the `err_std` output array. The
docstring on `tcol.rs::tcol` makes the contract explicit: "matches
`pytesmo.metrics.tcol` as implemented in
`neo_qa4raster.indicators.tcol.tcol`. Returns three 3-tuples
`(snr, err_std * beta, beta)`. `beta[ref_ind]` is always `1.0`."

The historical `neo_qa4raster` schema's `TCOL_METRICS` table names
the second column `err_std` but stores the *scaled* value
(`err_std[i] * beta[i]`). `next_qa4raster`'s
[`specs/SCHEMA.md`](../../specs/SCHEMA.md) mirrors that schema (the
Notes column for `err_std` currently says "Error standard deviation
per dataset" without distinguishing scaled vs. unscaled). A naive
reader of the kernel against pytesmo's API would expect `err_std` to
be the unscaled value.

What actually diverges is the **shape and naming**, not the arithmetic.
pytesmo's `tcol_metrics` returns a 3-vector per metric — one entry per
dataset — with `err_std` already scaled by `beta`; its implementation
ends in `return snr, np.sqrt(err_var) * beta, beta`. The historical
`neo_qa4raster` schema instead stores a *single* column named `err_std`
holding the scaled value for one chosen reference dataset, and
`next_qa4raster`'s [`specs/SCHEMA.md`](../../specs/SCHEMA.md) mirrors that
schema. The Rust kernel therefore merges pytesmo's per-dataset triple
into one column called `err_std` that carries the scaled value, and the
per-metric simpler-Python reference returns the scalar `ref_ind = 0`
projection of it. This is a deliberate convention, not an implementation
accident — but until the per-metric classification audit surfaced it
(commit `e8d096e`,
[`docs/audits/per-metric-classification.md`](../audits/per-metric-classification.md)
§ "`snr` / `err_std` / `beta`" rationale and § "Flagged for new ADR"),
the rationale was documented only in the Rust kernel's docstring, and the
audit's recommendation was that `snr`, `err_std`, and `beta` be
classified as `per-metric simpler-Python ref + ADR-0030 (proposed)`
until this ADR was filed.

> **Verification note (2026-09-25).** Earlier revisions of this section
> claimed pytesmo "exposes `err_std` (unscaled) and `err_std_scaled` as
> semantically distinct outputs in some versions", which framed the
> kernel's scaled column as a divergence from pytesmo. Checked against
> the pinned pytesmo **0.18.1**, that framing is wrong and has been
> replaced above: `pytesmo.metrics.tcol.tcol_metrics` returns the
> **scaled** value and offers no separate unscaled output, so on the
> value the kernel *agrees* with pytesmo. Two consequences:
>
> - The divergence that justifies a per-metric reference is the
>   **scalar `ref_ind = 0` projection** — pytesmo emits a 3-vector, the
>   schema and goldens need one number per pixel — which is exactly what
>   the ref supplies (and why Task 27 collapsed the tcol goldens from
>   `(N, 3)` to `(N,)`). The scaling convention itself is *unobservable*
>   through the ref: `beta[ref_ind] == 1.0` by definition, so scaled and
>   unscaled coincide at the only index the ref returns.
> - **The classification is unchanged** (Task 56, decided 2026-09-25):
>   `snr` / `err_std` / `beta` stay `per-metric simpler-Python ref +
>   ADR-0030` in `specs/SCHEMA.md` and the audit. ADR-0029 routes metrics
>   to a per-metric ref when there is a documented divergence from
>   pytesmo, and the shape/naming divergence above is one; pytesmo's
>   3-vector output cannot serve as the golden's target without a
>   projection layer. Only this ADR's *rationale* was corrected, not its
>   Decision or the classification.

This ADR is one specific instance of the general stance in
[ADR-0029](0029-pytesmo-pinned-with-per-metric-references.md) —
documented divergences from pytesmo get their own per-metric
simpler-Python reference implementation, encoded next to the kernel
and documented in an ADR. The existing per-metric-divergence
precedent for shape/contract divergences is
[ADR-0014](0014-tie-handling-rust-averages-pytorch-does-not.md)
(tie-handling for Spearman, Kendall, MAD); this ADR follows the same
pattern for the tcol scaling convention.

## Decision

The tcol `err_std` output column carries the **scaled** error
standard deviation (`err_std[i] * beta[i]`), matching the historical
`neo_qa4raster` schema and `next_qa4raster`'s `specs/SCHEMA.md`
Notes column. The naming is preserved (the column is called
`err_std`, not `err_std_scaled`) because downstream consumers
(`qa4sm-reader`, plotting tools, prior research outputs) read from
`err_std` and expect the scaled value. Changing the column name or
unscaling the output would be a breaking change to the result-store
schema. The per-metric simpler-Python reference in
`crates/ref-tests/references/tcol.py` (Task 24 of the Phase 6b
plan) encodes this convention: it emits `err_std * beta` to the
`err_std` column and `beta` to the `beta` column, with
`beta[ref_ind] == 1.0` by definition.

## Alternatives considered

### Unscaled `err_std`, separate `err_std_scaled` column

- Pros: matches a naive reading of pytesmo's API; semantically
  clean separation between the unscaled and scaled quantities.
- Cons: breaking change to the result-store schema (column rename
  or addition); downstream consumers (`qa4sm-reader`, plotting
  tools, prior research outputs) break; the historical
  `neo_qa4raster` config schema names this column `err_std` and
  stores the scaled value, so the unscaled split requires touching
  every layer of the toolchain that reads the result store.
- Rejected: backward compatibility with the historical schema is
  load-bearing; the schema rename would propagate into every
  consumer.

### Scaled `err_std` with a clear `err_std_scaled` alias in the schema

- Pros: backward-compatible (the historical `err_std` column is
  preserved) AND self-documenting (the alias names the scaled
  quantity for future readers); the schema could carry both names
  on the same column.
- Cons: dual naming is confusing (which one is authoritative?);
  the Rust enum would need an extra variant for the alias; the
  Python reader and `qa4sm-reader` would need to handle the
  alias rather than the single historical column name; the
  contract is no longer the single historical contract.
- Rejected: the per-metric simpler-Python ref + this ADR achieve
  the same documentation goal without schema churn.

### Match pytesmo exactly (scaled or unscaled depending on pytesmo's API version)

- Pros: cross-language equivalence with pytesmo; the kernel
  becomes a "drop-in port of pytesmo's tcol" with no layering
  convention on top.
- Cons: the kernel currently emits scaled `err_std`; switching to
  unscaled would require touching `tcol.rs` and re-deriving the
  golden values in the ref-tests; downstream consumers break;
  pytesmo's API for this metric is not stable across versions
  (the audit notes that `err_std` and `err_std_scaled` appear in
  some versions and not others), so "match pytesmo exactly" is
  not a well-defined target.
- Rejected: pytesmo's API is not a stable contract for this
  metric; the historical `neo_qa4raster` convention is the
  durable contract that downstream consumers depend on.

## Consequences

- **Positive:** the per-metric simpler-Python ref for tcol encodes
  the convention explicitly (`err_std * beta` is emitted to the
  `err_std` column), so future readers can't mistake the column's
  semantics.

- **Positive:** the rationale ("matches historical `neo_qa4raster`
  schema; downstream consumers expect the scaled value when they
  read `err_std`") is recorded for future maintainers who might be
  tempted to "fix" the apparent bug by either renaming the column
  or unscaling the output.

- **Positive:** `specs/SCHEMA.md` can be updated to clarify the
  Notes column for `snr` / `err_std` / `beta` (e.g., "Error
  standard deviation per dataset, emitted as `err_std * beta` per
  ADR-0030"). This is a follow-up doc-refresh task, not part of
  this ADR — the ADR records the decision and the follow-up task
  updates the schema spec's notes.

- **Negative:** the Rust kernel is no longer a "drop-in port of
  pytesmo's tcol" — it carries a deliberate convention on top of
  pytesmo's math. This is now visible in the spec / audit / ADR
  chain (this ADR, the audit's classification, and the per-metric
  simpler-Python ref), but a reader who comes at `tcol.rs` cold
  without reading the ADR will see `err_std * beta` in the
  docstring and may not understand why the convention exists.

- **Negative:** if a future contributor reads pytesmo's API and
  "fixes" the kernel to emit unscaled `err_std`, they will
  silently break downstream consumers (the column name still says
  `err_std`, but the value is now the unscaled quantity). The
  per-metric simpler-Python ref catches this regression on the
  next CI run — the Rust kernel and the ref will disagree on
  `err_std`, the ref-tests will fail, and the contributor is
  forced to read this ADR or `docs/audits/per-metric-classification.md`
  before landing the change.

- **Negative:** `docs/audits/per-metric-classification.md`
  classified `snr`, `err_std`, and `beta` as
  `per-metric simpler-Python ref + ADR-0030 (proposed)`. The
  `(proposed)` qualifier was dropped on 2026-09-25, when this ADR
  moved to ACCEPTED and the audit's summary counts were corrected; the
  follow-up audit refresh named here has therefore landed.

## Cross-references

- [`docs/audits/per-metric-classification.md`](../audits/per-metric-classification.md)
  § "`snr` / `err_std` / `beta`" rationale and § "Flagged for new
  ADR" — the audit's findings (committed in `e8d096e`) that
  surfaced the undocumented convention and recommended this ADR.

- [`docs/decisions/0029-pytesmo-pinned-with-per-metric-references.md`](0029-pytesmo-pinned-with-per-metric-references.md)
  — the general stance this ADR is one specific instance of.
  Per-metric simpler-Python references encode documented
  divergences from pytesmo; this ADR documents one such
  divergence.

- [`docs/decisions/0014-tie-handling-rust-averages-pytorch-does-not.md`](0014-tie-handling-rust-averages-pytorch-does-not.md)
  — the existing per-metric-divergence ADR precedent (Spearman,
  Kendall, MAD tie-handling). The structure and tone of this ADR
  follow the same pattern.

- `tasks/plan.md` § Phase 6b — the per-metric simpler-Python ref for
  tcol that encodes this convention. It landed at
  `crates/ref-tests/references/tcol.py` (module `compute`), with its
  tests at `crates/ref-tests/references/tests/test_tcol.py`; the
  implementing commit is `f54224e`, labelled "Task 24". Note that
  `tasks/todo.md` `Task 24` is a *different* task (the bootstrap CI ref,
  superseded) — see `Task 24b` there for the record of this work.

- [`specs/SCHEMA.md`](../../specs/SCHEMA.md) § Tcol metrics — the
  metric inventory; the tcol rows were updated to
  `per-metric simpler-Python ref + ADR-0030` (the `(proposed)`
  qualifier dropped on 2026-09-25) as the follow-up doc-refresh this
  ADR asked for.

- [`crates/rust-core/src/metrics/tcol.rs`](../../crates/rust-core/src/metrics/tcol.rs)
  — the Rust implementation; emits scaled `err_std` to the
  `err_std` column. The `TcolResult` struct exposes the same
  value through a field named `err_std_scaled` for internal
  clarity.

- [`docs/intent/deprecate-neo_qa4raster.md`](../intent/deprecate-neo_qa4raster.md)
  — the cleanup workstream that produced the stance change in
  ADR-0029, under which this ADR is the per-metric working-out for
  the tcol scaling convention.
