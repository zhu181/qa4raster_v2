---
status: PROPOSED
date: 2026-09-23
source-of-truth: specs/SPEC-analysis-reader.md § Public Python Surface (`aggregate_by_*`) and § ISMN re-bucketing config; specs/SPEC-align.md § Aligned Zarr Shape; specs/SPEC-preprocess.md § Aligned Zarr Shape (after preprocess)
---

# ADR-0032: The result zarr carries `inherits-from` pointers so the ISMN station table stays reachable for re-bucketing

## Context

ADR-0031 rev'd the pipeline so an ISMN comparison stays a flat
`(T, N)` zarr where each *station × network × depth* is its own `N`
entry (SPEC-convert.md rev D § `.q4r/ismn_stations.json`). The
kernel therefore produces per-`N` metric values, and the *identity*
of each `N` entry — `(land_pixel_id, network, depth_m, station_id)`
— survives only in a sidecar. SPEC-analysis-reader.md rev per
ADR-0031 makes the analysis layer responsible for recovering that
identity: `ResultReader.aggregate_by_station / aggregate_by_network
/ aggregate_by_pixel` "read `.q4r/ismn_stations.json` … from the
aligned zarr" and re-bucket the metric results.

That instruction is not executable as written, because
`ResultReader` cannot reach the aligned zarr:

- `ResultReader.__init__(output_zarr, summary)` is constructed from
  the **result** zarr and a `RunSummary` (SPEC-analysis-reader.md
  § Public Python Surface). `PyRunSummary` carries only `run_id`,
  `n_pixels`, `ok_pixels`, `error_pixels`, `duration_seconds`
  (`crates/pyo3-bindings/src/lib.rs`) — no dataset paths.
- The result zarr's `.q4r/` contains only `run.json`, written by
  `rust-core`'s output writer. No ISMN identity sidecar
  (`crates/rust-core/src/output/writer.rs`).
- `.q4r/ismn_stations.json` is written by `convert` and is **not**
  carried forward by `align` (SPEC-align.md rev B § "Sparse
  land-pixel form" lists only `land_mask.json`) or by `preprocess`
  (SPEC-preprocess.md § Aligned Zarr Shape lists only
  `preprocess.json` + `inherits-from/aligned.txt`).

So after `convert → align → preprocess → run`, the ISMN station
table is only discoverable by walking the provenance chain that
`align` and `preprocess` already maintain in
`.q4r/inherits-from/*.txt`. The chain is complete from the
*preprocessed* zarr down, but the final link — result zarr →
its inputs — does not exist.

The cost of leaving this unresolved is that the ADR-0031 analysis
contract (three `aggregate_by_*` methods, the `ismn_aggregate_by`
config field, and the `.q4r/ismn_aggregates.json` output) cannot be
implemented against the documented `ResultReader` constructor
without either inventing a new constructor parameter (a `pub`
Python surface change, AGENTS.md "Ask first") or making
`rust-core` provenance-aware (which SPEC-preprocess.md § Aligned
Zarr Shape explicitly avoids: "`rust-core` and `pyo3-bindings`
neither know nor care that `preprocess` exists").

## Decision

**`run_validation` — the Python orchestrator, not `rust-core` —
writes `.q4r/inherits-from/` pointers into the result zarr, and
`ResultReader` resolves the ISMN station table by walking that
chain.**

Concretely:

1. After `_native.run` returns, `run_validation` writes
   `.q4r/inherits-from/reference.txt` and
   `.q4r/inherits-from/comparison_<ci:02d>.txt` into the result
   zarr, each containing the absolute, resolved path of the
   corresponding **input** zarr (the aligned — later, preprocessed —
   zarr that `ValidationConfig` points the kernel at). This reuses
   the exact convention `align` and `preprocess` already
   established, so the full chain is uniform: `result → inputs →
   aligned → convert`, every hop an `inherits-from` text file.
2. `ResultReader` keeps its spec-pinned
   `__init__(output_zarr, summary)` signature. The
   `aggregate_by_*` methods resolve, for the requested comparison
   index, the nearest zarr in the `inherits-from` chain that
   actually carries `.q4r/ismn_stations.json`, and read
   `ismn_stations.json` — and `land_mask.json` for the full-grid
   corroboration — from there. The walk is bounded at **two hops**
   from the result zarr and is path-shape-agnostic, so it holds for
   both pipeline shapes that exist today and tomorrow:

   - today, `run_validation` feeds the kernel the *aligned* zarr it
     wrote, so the chain is `result → aligned → convert` (the
     convert zarr being the one named by
     `ComparisonConfig.dataset_zarr`, which is where `convert`
     wrote `ismn_stations.json`);
   - once `preprocess` is wired into the orchestrator, the chain
     becomes `result → preprocessed → aligned → convert`.

   `land_pixel_id` per `N` entry comes from the
   `ismn_stations.json` row table, which is already parallel to the
   `N` axis by `convert`'s contract
   (`ISMN_STATIONS_COLUMNS[0] == "land_pixel_id"`).
3. `aggregate_by_station` / `aggregate_by_network` raise
   `KeyError` when no `ismn_stations.json` is resolvable for that
   comparison (a non-ISMN comparison, or a result zarr whose
   provenance chain was not written). `aggregate_by_pixel` works
   for every comparison: for a non-ISMN comparison the per-pixel
   value *is* the metric value, so no re-bucketing happens.
4. The sidecar is **located, not copied**. No new copy of
   `.q4r/ismn_stations.json` or `.q4r/land_mask.json` is written
   into the result zarr, and `align` / `preprocess` gain no new
   sidecar carry. This keeps SPEC-align.md rev B and
   SPEC-preprocess.md rev A unchanged.

`ismn_aggregate_by` (default `["station"]`) selects which
aggregates `run_validation` pre-computes into the result zarr's
`.q4r/ismn_aggregates.json`; the config field and the sidecar are
per SPEC-analysis-reader.md § ISMN re-bucketing config. Because a
single result zarr can hold several comparisons
(`pairwise_cmp{ci}_{metric}`), the aggregates sidecar is keyed by
comparison index and short name.

## Alternatives considered

### Add an `aligned_zarr` / `comparisons` keyword to `ResultReader.__init__`

- Pros: one-line resolution; no provenance walk; explicit.
- Cons: changes the `pub` Python surface pinned in
  SPEC-analysis-reader.md § Public Python Surface — an AGENTS.md
  "Ask first" item that every downstream consumer would have to
  track. It also makes the reader's behavior depend on a caller
  remembering to pass the path, so `ResultReader(zarr, summary)`
  built from an on-disk result alone would silently lose the ISMN
  aggregation.
- Rejected: the result zarr should be self-describing. A reader
  handed only the result zarr + its summary must be able to answer
  the questions the spec says it answers.

### Carry `ismn_stations.json` forward in `align` (and again through `preprocess` / into the result zarr)

- Pros: one hop instead of three; each store is fully
  self-describing; mirrors the `land_mask.json` carry that Task 40
  added to `align`.
- Cons: duplicates a potentially large row table at every stage
  (`convert` → `align` → `preprocess` → result), and it requires a
  revision to **two** additional specs (SPEC-align.md rev B and
  SPEC-preprocess.md rev A) whose sidecar lists are currently
  explicit and deliberately minimal. It also puts the burden on
  every future intermediate stage: any stage that forgets the copy
  silently breaks aggregation again.
- Rejected: the provenance chain already exists and is already the
  documented mechanism for exactly this ("the orchestrator uses it
  to chain `align → preprocess → run`", SPEC-preprocess.md
  § Aligned Zarr Shape). Adding copies duplicates state that the
  chain already identifies uniquely.

### Teach `rust-core` / `pyo3-bindings` to copy `.q4r` sidecars into the result store

- Pros: the result zarr becomes self-contained without any Python
  bookkeeping.
- Cons: directly contradicts SPEC-preprocess.md § Aligned Zarr
  Shape ("`rust-core` and `pyo3-bindings` neither know nor care
  that `preprocess` exists") and AGENTS.md "Never: Read raw …
  files from the Rust core" — the kernel would acquire knowledge of
  dataset provenance it has no use for. It also means a Rust crate
  change plus a possible `CoreError` surface change for a
  Python-layer concern.
- Rejected: wrong layer.

### Leave it to the user to call `aggregate_by_*` with an explicit aligned-zarr path

- Pros: zero new machinery.
- Cons: contradicts SPEC-analysis-reader.md, which documents the
  three methods as `ResultReader` methods taking only
  `(metric, network=…, depth_m=…)`, and which states the
  `ismn_aggregate_by` aggregates are computed **during
  `run_validation`** — i.e. with no user in the loop.
- Rejected: fails the spec.

## Consequences

- Positive: the ADR-0031 analysis contract becomes implementable
  against the spec-pinned `ResultReader(output_zarr, summary)`
  constructor, with no `pub` Python surface change, no
  `rust-core` change, and no revision to SPEC-align.md or
  SPEC-preprocess.md. The `inherits-from` convention becomes the
  single, uniform provenance mechanism across every stage —
  `align`, `preprocess`, and now `run`.
- Positive: the result zarr records *what it was computed from*, so
  a result is auditable from disk alone (the human-readable audit
  path SPEC-preprocess.md § Aligned Zarr Shape already promises).
- Negative: aggregation depends on the input zarrs still existing
  at their recorded absolute paths. Moving or deleting an input
  zarr after a run makes `aggregate_by_station` /
  `aggregate_by_network` raise `KeyError` (they cannot re-bucket
  without the station table). This is the "wait, why did this
  break?" moment to remember: **the result zarr is not
  self-contained for ISMN re-bucketing.** A future revision that
  wants full self-containment should promote the option above
  (carry, or embed a minimal station table) rather than patching
  this one.
- Negative: resolution is a bounded but real path walk (at most two
  `inherits-from` hops), so `aggregate_by_*` can raise for reasons
  unrelated to the metric values (missing chain file, moved store).
  The `KeyError` message must therefore name the exact missing hop,
  not just "not ISMN".
- Negative: `run_validation` now writes into the result zarr's
  `.q4r/` after `_native.run` returns, so the result store is
  written by two layers. This is already true of
  `.q4r/ismn_aggregates.json` per SPEC-analysis-reader.md, so it
  is not a new pattern — but it does mean the result zarr cannot be
  treated as "owned exclusively by the Rust writer".

## Cross-references

- `specs/SPEC-analysis-reader.md` § Public Python Surface
  (`aggregate_by_station` / `aggregate_by_network` /
  `aggregate_by_pixel`), § ISMN re-bucketing config, § Resolved
  Decisions #5.
- `specs/SPEC-convert.md` rev D § `.q4r/ismn_stations.json`,
  § `.q4r/land_mask.json`.
- `specs/SPEC-align.md` rev B § Aligned Zarr Shape (`inherits-from`
  convention), § "Sparse land-pixel form".
- `specs/SPEC-preprocess.md` § Aligned Zarr Shape (after
  preprocess) — `inherits-from/aligned.txt`; and the statement that
  the kernel never learns about preprocess.
- `docs/decisions/0031-regrid-in-convert-sparse-default-and-preprocess-module.md`
  — the ISMN flat 2-D decision this ADR makes consumable.
- `tasks/todo.md` — Task 44.
- `src/next_qa4raster/pipeline/run_validation.py` — writes the
  `inherits-from` pointers.
- `src/next_qa4raster/analysis/reader.py` — walks the chain in
  `aggregate_by_*`.
- `src/next_qa4raster/config/schema.py` — the `ismn_aggregate_by`
  field.
- `crates/rust-core/src/output/writer.rs` — the `.q4r/run.json`
  writer this ADR deliberately does **not** extend.
