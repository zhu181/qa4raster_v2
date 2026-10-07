# Architecture Decision Records

This directory holds the architecture decision records (ADRs) for
`next_qa4raster`. Each ADR captures the **why** behind a single
architectural choice — the context, the alternatives that were
considered, the decision, and the consequences — in a form that
survives the relevant spec being read out of context.

The specs in `specs/SPEC-<module-id>.md` remain the source of truth
for the **what** (the contract, the API, the on-disk shape). The
ADRs explain the **why** (why this contract, why this API, why this
shape). They reference each other.

## How to read these ADRs

If you are a human or agent arriving at this repo cold and trying
to understand **why the project is shaped this way**, read in order:

1. [ADR-0001: Three-layer architecture (intent)](0001-three-layer-architecture.md)
2. [ADR-0002: Rust kernel with a pyo3 surface](0002-rust-kernel-with-pyo3-surface.md)
3. [ADR-0003: Temporal matching lives in `align`, not `rust-core`](0003-temporal-matching-lives-in-align.md)
4. [ADR-0005: zarr v3, not v2](0005-zarr-v3-not-v2.md)
5. [ADR-0007: Trusted publishing from day one](0007-trusted-publishing-from-day-one.md)
6. [ADR-0010: Per-pixel-batch streaming model](0010-per-pixel-batch-streaming-model.md)

That covers the load-bearing design decisions. The rest are
narrower (specific shape choices, specific policy choices) and can be
read on demand.

## How to add a new ADR

1. Pick the next available `NNNN-` number (look at the last entry
   in the table below; gaps are fine).
2. Copy the **ADR template** at the bottom of this file.
3. State the **Context** precisely — what constraint forced the
   decision? What's the cost of the obvious alternative?
4. State the **Decision** as one paragraph. Avoid hedging; the
   decision is what was committed to.
5. List 2–4 **Alternatives considered**, each with a one-line reason
   it was rejected. This is the most-skipped section and the
   highest-value for future readers; do not skip it.
6. State the **Consequences** — both positive (what this buys us)
   and negative (what we give up). Negative consequences are the
   ones future agents are most likely to want to reverse.
7. Add **Cross-references** — the spec section that owns the
   contract, the task in `tasks/todo.md` that implemented it, and
   any code paths that will surface as a "wait, why?" moment.
8. Add an entry to the index table below.
9. Commit with a message of the form
   `docs: add ADR-NNNN <short title>`. Per AGENTS.md "Always":
   every commit references the spec section it implements — for
   ADRs, the reference is to the matching `Resolved Decisions`
   block in the relevant `SPEC-<module-id>.md`.

## ADR lifecycle

```
PROPOSED → ACCEPTED → (SUPERSEDED or DEPRECATED)
```

Status in the YAML front matter at the top of the ADR is the
authoritative state. **Do not delete old ADRs.** They capture
historical context — if a decision changes, write a new ADR that
references and supersedes the old one (use the `Supersedes` /
`Superseded by` fields).

## Index

| ADR  | Title                                                                                       | Source spec / section                     |
|------|---------------------------------------------------------------------------------------------|-------------------------------------------|
| 0001 | [Three-layer architecture](0001-three-layer-architecture.md)                                | `docs/intent/next-qa4raster.md` § Architecture |
| 0002 | [Rust kernel with a pyo3 surface](0002-rust-kernel-with-pyo3-surface.md)                    | `docs/intent/next-qa4raster.md` § Constraints |
| 0003 | [Temporal matching lives in `align`, not `rust-core`](0003-temporal-matching-lives-in-align.md) | `specs/SPEC.md` Changelog v2; `specs/SPEC-rust-core.md` Resolved Decisions #3 |
| 0005 | [zarr v3, not v2](0005-zarr-v3-not-v2.md)                                                   | `specs/SPEC-convert.md` Resolved Decisions #4 |
| 0006 | [No JSON in `rust-core`; binding is JSON-blind](0006-no-json-in-rust-core.md)               | `specs/SPEC-pyo3-bindings.md` Resolved Decisions #4 |
| 0007 | [Trusted publishing from day one](0007-trusted-publishing-from-day-one.md)                 | `specs/SPEC-dist.md` Resolved Decisions #1 |
| 0008 | [`abi3-py311`; Python 3.11-only CI matrix in v1](0008-abi3-py311-python-3-11-only.md)       | `specs/SPEC-dist.md` Resolved Decisions #3 |
| 0009 | [No `unsafe` in library code](0009-no-unsafe-in-library-code.md)                           | `AGENTS.md` § Rules — Never |
| 0010 | [Per-pixel-batch streaming model](0010-per-pixel-batch-streaming-model.md)                 | `specs/SPEC-rust-core.md` Resolved Decisions #4 |
| 0011 | [Sidecar `chunk_hint.json`, not a built-in default](0011-sidecar-chunk-hint-not-builtin.md) | `specs/SPEC-rust-core.md` Resolved Decisions #1 |
| 0012 | [Hand-rolled Theil-Sen year axis (no `chrono`/`time` dep)](0012-handrolled-theil-sen-year-axis.md) | `specs/SPEC-rust-core.md` Resolved Decisions #5 |
| 0013 | [Bootstrap CI tuple `(lower, upper)` shape](0013-bootstrap-ci-tuple-shape.md)               | `specs/SPEC-rust-core.md` Resolved Decisions #6 |
| 0014 | [Tie-handling: Rust averages ranks, PyTorch does not](0014-tie-handling-rust-averages-pytorch-does-not.md) | `specs/SPEC-rust-core.md` Resolved Decisions #7 |
| 0015 | [`bbox` is `(south, west, north, east)`](0015-bbox-south-west-north-east.md)                | `specs/SPEC-pyo3-bindings.md` Resolved Decisions #2 |
| 0016 | [`time_range` validation in the binding](0016-time-range-validation-in-binding.md)         | `specs/SPEC-pyo3-bindings.md` Resolved Decisions #1 |
| 0017 | [`BootstrapConfig.seed: Option<u64>` with `0xC0FFEE` default](0017-bootstrap-seed-optional-with-default.md) | `specs/SPEC-rust-core.md` Resolved Decisions #2 |
| 0018 | [Time axis: `int64` ns, not `datetime64[ns]`](0018-time-axis-int64-ns-not-datetime64.md)   | `specs/SPEC-convert.md` Resolved Decisions #1; `specs/SPEC-rust-core.md` Resolved Decisions #9 |
| 0019 | [`lat`/`lon` auxiliary coords alongside the `pixel` dim](0019-lat-lon-auxiliary-coords-on-pixel-dim.md) | `specs/SPEC-analysis-reader.md` Resolved Decisions #3 |
| 0020 | [One `DeprecationWarning` per legacy field per session](0020-deprecation-warnings-one-per-field.md) | `specs/SPEC-analysis-reader.md` Resolved Decisions #2 |
| 0021 | [Single `validate` subcommand in v1](0021-validate-subcommand-only.md)                     | `specs/SPEC-analysis-reader.md` Resolved Decisions #1 |
| 0022 | [No pre-commit hooks in v1](0022-no-precommit-hooks-in-v1.md)                               | `specs/SPEC-dist.md` Resolved Decisions #2 |
| 0023 | [`ref-tests` fixtures are committed, not cached](0023-ref-tests-fixtures-committed-not-cached.md) | `specs/SPEC-ref-tests.md` Resolved Decisions #2 |
| 0024 | [`nearest_indices` is a verbatim port of the `neo_qa4raster` algorithm](0024-nearest-indices-verbatim-port.md) | `specs/SPEC-align.md`; AGENTS.md "Pin to pytesmo semantics" |
| 0025 | [`extra="forbid"` on every pydantic config model](0025-extra-forbid-on-pydantic-config.md)  | `specs/SPEC-analysis-reader.md` § Code Style; Task 16 Implementation Notes |
| 0026 | [Legacy deprecation warnings, not hard errors](0026-legacy-deprecation-warnings-no-hard-errors.md) | `specs/SPEC-analysis-reader.md` § v1 backwards-compatibility; Task 16 Implementation Notes |
| 0027 | [Result store carries auxiliary `lat`/`lon`/`gpi` arrays](0027-result-store-auxiliary-arrays-in-writer.md) | `specs/SPEC-rust-core.md` Changelog Task 17; Task 17 Implementation Notes |
| 0028 | [`netCDF4` is an unconditional runtime dependency](0028-netcdf-as-unconditional-runtime-dep.md) | `specs/SPEC-analysis-reader.md` § Tech Stack; Task 17 Implementation Notes |
| 0029 | [Pytesmo-pinned, with per-metric simpler-Python references for documented divergences](0029-pytesmo-pinned-with-per-metric-references.md) | `docs/intent/deprecate-neo_qa4raster.md`; `specs/SCHEMA.md` |
| 0030 | [Tcol `err_std` column carries the scaled value (`err_std * beta`)](0030-tcol-err-std-beta-scaling.md) | `docs/audits/per-metric-classification.md`; `specs/SCHEMA.md` § Tcol metrics |
| 0031 | [Regrid lives in `convert`; sparse land-pixel default; new `preprocess` module for run-time CDF / anomaly; ISMN stays flat 2-D](0031-regrid-in-convert-sparse-default-and-preprocess-module.md) | `specs/SPEC-convert.md` Resolved Decisions (rev D) #6-#8; `specs/SPEC-preprocess.md` (new); `specs/SPEC-align.md` / `SPEC-rust-core.md` / `SPEC-analysis-reader.md` revisions |
| 0032 | [The result zarr carries `inherits-from` pointers so the ISMN station table stays reachable for re-bucketing](0032-ismn-station-provenance-through-the-pipeline.md) | `specs/SPEC-analysis-reader.md` § Public Python Surface (`aggregate_by_*`) and § ISMN re-bucketing config; `specs/SPEC-align.md` § Aligned Zarr Shape |
| 0033 | [`mse_decomposition` emits pytesmo's component order](0033-mse-decomposition-component-order.md) | `specs/SCHEMA.md` § Pairwise metrics; `docs/audits/per-metric-classification.md` § `mse_decomposition` |
| 0034 | [Vendoring `geo_raster_file` and adding an ISMN STM-direct reader close the SMAP / FY-3 / NSMC / ISMN gaps in `convert` v1](0034-vendoring-geo-raster-and-ismn-readers.md) | `docs/intent/deprecate-neo_qa4raster.md`; `specs/SPEC-convert.md` Resolved Decisions #5 |

| 0035 | [The M09 land grid is a frozen, SMAP-derived committed asset rather than a per-run derivation or a synthetic placeholder](0035-frozen-m09-land-grid-asset.md) | `specs/SPEC-convert.md` rev F § The frozen land asset + § `.q4r/land_mask.json`, Resolved Decisions #7; ADR-0031 #7 |

| 0036 | [`align` owns spatial identity resolution, keyed on `land_pixel_id`, so a point reference can pair with a raster comparison](0036-align-spatial-identity-resolution.md) | `specs/SPEC-align.md` rev C § Spatial identity resolution + Resolved Decisions #4; `specs/SPEC.md` `align` capability row |

| 0037 | [NaN propagates through every metric](0037-nan-policy-propagate.md) | `specs/SPEC-rust-core.md` § Missing-data (NaN) policy + Resolved Decisions #12; `specs/SCHEMA.md` `spearman_r` / `kendall_tau` / `mad` rows |

| 0038 | [`tcol` omits incomplete triples; a covariance estimator cannot propagate NaN](0038-tcol-omits-incomplete-triples.md) | `specs/SPEC-rust-core.md` § Missing-data (NaN) policy (`TCOL_MIN_SAMPLES`); `specs/SCHEMA.md` tcol rows; refines ADR-0037 |

| 0039 | [the pairwise runner is available-case with a five-pair floor](0039-pairwise-available-case-min-five.md) | `specs/SPEC-rust-core.md` § Missing-data (NaN) policy (`MIN_VALID_TIMESTEPS`) + Resolved Decisions #12; refines ADR-0037 |

| 0040 | [a bare-date `time_range` end bound means the end of that day](0040-bare-date-end-bound-is-end-of-day.md) | `specs/SPEC-rust-core.md` § Missing-data (NaN) policy (Window semantics) + Resolved Decisions #8; `specs/SPEC-pyo3-bindings.md` § Time-range validation |

| 0041 | [widen the FY-3 composite window to raise usable overlap](0041-widen-composite-window-for-coverage.md) | `specs/SPEC-convert.md` § Resolved Decisions #9 and rev G |

| 0042 | [the ISMN convert keeps only quality-`G` observations](0042-ismn-convert-quality-g-only.md) | `specs/SPEC-convert.md` § Resolved Decisions #10 and rev H |

| 0043 | [`convert` gains a time-axis merge so archives can be built in slices](0043-convert-time-axis-merge.md) | `specs/SPEC-convert.md` § Resolved Decisions #11 and rev I |

| 0044 | [the ISMN sidecar identifies the sensor, not the station](0044-ismn-sensor-level-metadata.md) | `specs/SPEC-convert.md` § Resolved Decisions #12 and rev I |

| 0045 | [`convert` reads the archive by schema, not by code](0045-convert-reads-archive-by-schema-not-code.md) | `specs/SPEC-convert.md` rev T § The `archive` reader; `specs/SPEC-archive.md`; `docs/intent/next-qa4raster-archive.md` |

| 0046 | [`convert` writes `float32` data arrays, and `rust-core` learns to read them](0046-convert-source-precision-and-rust-core-f32.md) | `specs/SPEC-convert.md` rev U Resolved Decisions #13, #14, #17, #18; `specs/SPEC-rust-core.md` rev per ADR-0046 (#12, § Data-array dtype acceptance); `docs/intent/smap-qa-stores.md` — **ACCEPTED** 2026-09-26, both spec gates closed; implementation outstanding |
| 0047 | [SMAP is out of scope for `tools/archive`, permanently](0047-smap-is-out-of-scope-for-archive.md) | `specs/SPEC-archive.md` § 639 (adding a product beyond NSMC and FY-3 is Ask first); `docs/intent/smap-qa-stores.md` — **ACCEPTED** 2026-10-05 |
| 0048 | [Track `presets/` as device-specific settings](0048-track-presets-as-device-specific-settings.md) | `presets/DEVICE-SPECIFIC.md`; `tasks/todo.md` — Task 136; supersedes the `.gitignore` policy that left the preset tests un-runnable in CI — **ACCEPTED** 2026-10-06, branch `device-specific-presets` |
| 0049 | [Grid selection by description, not by materialisation](0049-grid-selection-by-description-not-by-materialisation.md) | `specs/SPEC-convert.md` § Grid selection (rev V); `tasks/todo.md` — Task 137; `docs/intent/nsmc-paper-figures.md` — **ACCEPTED** 2026-10-06; discharges Task 137's open decision |
| 0050 | [Extract the analysis surface into `next_qa4raster_analysis`](0050-extract-analysis-into-independent-package.md) | `docs/intent/next-qa4raster-analysis.md`; `specs/SPEC-analysis-reader.md`; `specs/SPEC.md` capability map — **ACCEPTED** 2026-10-07; module 7 of 8 leaves this repository |

> **Note — ADR numbering.** `0034` was assigned to the vendoring decision
> above, which was originally written as a second `0030` by a different
> workstream. The tcol `err_std * beta` ADR keeps `0030`: it is the more
> widely cited of the two (`specs/SCHEMA.md`, `docs/audits/per-metric-classification.md`,
> and the tcol per-metric reference package), so renumbering it would have
> churned the correctness-facing documents rather than the `convert`
> internals. See `tasks/todo.md` Task 48.

> Numbering notes:
>
> - ADRs are numbered by **impact, not by date**. Earlier numbers
>   are higher-stakes decisions that future agents are most likely
>   to revisit.
> - 0003 (matching lives in `align`) and 0010 (per-pixel-batch
>   streaming model) are intentionally adjacent. They are the two
>   sides of the same architectural shift — move temporal matching
>   out of `rust-core` (0003), then change the streaming model so
>   bounded memory holds without that work (0010).
> - The "no GPU in v1" decision is captured directly in
>   `docs/intent/next-qa4raster.md` § Constraints and § Out of
>   scope; it does not need its own ADR.

## ADR template

```markdown
---
status: PROPOSED | ACCEPTED | SUPERSEDED | DEPRECATED
date: YYYY-MM-DD
supersedes: NNNN  (optional)
superseded-by: NNNN  (optional)
source-of-truth: specs/SPEC-<id>.md § <section>
---

# ADR-NNNN: <Title>

## Context
What is the situation? What constraint forced the decision? What's
the cost of the obvious alternative?

## Decision
What we committed to. One paragraph, no hedging.

## Alternatives considered
### <Alternative name>
- Pros: ...
- Cons: ...
- Rejected: ...

## Consequences
- Positive: what this buys us.
- Negative: what we give up. (These are the future "wait, why
  did we..." moments.)

## Cross-references
- `specs/SPEC-<id>.md` § <section>
- `tasks/todo.md` — Task N
- `crates/<...>` / `src/<...>` — code paths that surface this
  decision as a "wait, why?" moment.
```