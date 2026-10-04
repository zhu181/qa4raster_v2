---
status: ACCEPTED
date: 2026-09-23
source-of-truth: specs/SPEC-convert.md § Resolved Decisions (rev D), specs/SPEC-align.md § Resolved Decisions, specs/SPEC-rust-core.md § Resolved Decisions, specs/SPEC-analysis-reader.md § Resolved Decisions, specs/SPEC-preprocess.md (new)
---

# ADR-0031: Regrid lives in `convert`; sparse land-pixel default; new `preprocess` module for run-time CDF / anomaly; ISMN stays flat 2-D

## Context

`next_qa4raster` v1 shipped `convert` → `align` → `rust-core` with
a strict grid-equality contract in `align`: a pair's reference and
comparison must have byte-identical `lat` / `lon` arrays or
`align.reference_driven` raises `ValueError` (per
[`specs/SPEC-align.md`](../../specs/SPEC-align.md) § Public Python
Surface). This contract is fine for synthetic fixtures and the
deprecated sibling's output, but it blocks every real cross-dataset
run for the four documented soil-moisture datasets the user works
with:

- **SMAP L3 SPL3SMP_E** — 9 km EASE-Grid 2.0, gridded.
- **NSMC / ESA CCI** — 0.25° lat/lon, gridded.
  **Corrected 2026-10-02: NSMC is 0.1°, not 0.25°.** Measured from the
  source `.hdr` `map info` — 3600 × 1800 at 0.1°, which is what the
  convert presets declare and what the archive ingests. The decision
  below is unaffected: NSMC still differs from SMAP's grid, so the
  regrid step is still required. Only the size of the difference was
  wrong, and it was wrong in the direction that *understates* the work
  by 6.25x in cell count. See `SPEC-archive.md` § Measured geometry.
- **FY-3B/C/D MWRI** — daily GeoTIFF strips (WGS-84 3600×1800), gridded but on a *different* grid.
- **ISMN** — point network (84 networks / ~34,814 sensors), no grid.

Each of these lives on a different native grid. The grid-equality
check in `align` fails on the first attempt, so the entire
cross-validation pipeline halts before any temporal matching or
metric computation runs. ADR-0034 closed the *reader* gap (the
vendored `geo_raster_file` + `ismn_stm` readers), but the
*spatial* gap remains: convert produces per-dataset native-grid
zarr, and nothing in the pipeline can reconcile them.

Beyond grid mismatch, the v1 output form is also wasteful:
~70% of the SMAP 9 km EASE-Grid 2.0 is ocean, but `convert`
writes every pixel (ocean included) as NaN, which means the
metric kernel in `rust-core` iterates and skips ~70% of nothing.
The `convert` output should be sparse over land pixels only.

The user also runs two well-known *statistical* preprocessing
passes that don't fit cleanly into any existing module:

- **CDF matching** (per-pixel empirical CDF transform that puts
  a comparison's distribution onto a reference's; standard
  practice in QA4SM / pytesmo scaling).
- **Sliding-window anomaly** (subtract a rolling baseline so
  validation runs on deviations, not raw values; common when
  validating across sensors with different calibration ranges).

These are *run-time, per-validation* decisions: the CDF reference
period varies by study, the anomaly window varies (35-day vs
60-day vs seasonal). They are NOT convert-time parameters.
They are also not `align`'s job (which is purely temporal
matching). And they are not `rust-core`'s job (which is metric
computation). They need their own module.

For ISMN specifically, there is a separate design question:
stations from the same network / same depth sometimes land in
the same SMAP pixel. Three candidate models were considered:
(a) within-pixel aggregation (mean per `(network, depth)`),
(b) within-pixel preservation as separate dimensions
`(T, N, K_networks, D_depths)`, (c) flatten every
station × network × depth into its own pseudo-pixel in the
N axis with a sidecar mapping back to `(pixel_id, network,
depth, station_id)`.

This ADR captures the architectural commitments made after the
user confirmed the design through the `interview-me` skill
(intent restated in the user-facing chat on 2026-09-23).
It is the spec-level anchor for `SPEC-convert.md` rev D,
`SPEC-align.md` revision, `SPEC-rust-core.md` revision,
`SPEC-analysis-reader.md` revision, and the new
`SPEC-preprocess.md`.

## Status: ACCEPTED (2026-09-23)

Implementation is complete and the acceptance gate passes. All ten
tasks (36–45, including the 45a gap found by the gate) are `[DONE]`
in [`tasks/todo.md`](../../tasks/todo.md) § Phase 7:

- `pytest tests crates/ref-tests/python/test_sparse_e2e.py` →
  **253 passed, 1 failed**; the single failure is the pre-existing
  `tests/scripts/test_check_env_contract.py::test_documented_vars_parsed`
  (a missing `SPEC-dist.md` env-table row), unrelated to this ADR.
- `crates/ref-tests/python/test_sparse_e2e.py` → 5 passed, covering
  `convert` (SMAP identity, NSMC bilinear, FY-3 compositing, ISMN
  point-to-grid), `align`, `preprocess` (CDF + anomaly), the
  rust-core kernel on the sparse form, the full-grid result
  coordinates, and the `run_validation` ISMN aggregates sidecar.
- The gate test is **non-vacuous**: it implants a gapped
  `land_pixel_id` set and asserts `gpi != land_pixel_id` before
  requiring the result's `gpi` to carry the gapped ids.

The gate also found one real gap that the per-module tests had
missed — `preprocess` dropped `.q4r/land_mask.json`, silently
losing the sparse→full-grid mapping whenever a transform was
enabled. That is recorded as Task 45a and fixed under
[`SPEC-preprocess.md`](../../specs/SPEC-preprocess.md) rev C.

## Decision

Four changes land together:

1. **Regrid-to-SMAP-grid lives in `convert`.** Every `convert`
   invocation re-grids its input onto the **SMAP 9 km EASE-Grid
   2.0** target grid as part of the convert step. SMAP itself
   is the identity transform; NSMC / FY-3 use bilinear
   re-sampling; ISMN uses point-to-grid (each station assigned
   to its containing SMAP pixel). FY-3 swath → SMAP grid uses
   **temporal compositing** within a configurable window (mean
   of all swath observations whose footprint overlaps the pixel
   and whose observation time falls inside the window; NaN if
   no observations). Target grid is fixed (always SMAP 9 km
   EASE-Grid 2.0); ISMN-as-target is not supported in v1.
   The grid-equality check in `align` now passes trivially
   because every convert output is already on the SMAP grid.

2. **Sparse land-pixel-only is the new `convert` default.**
   The convert output zarr stores only the SMAP land pixels
   (~30% of the full grid). The N axis is indexed by a
   `land_pixel_id` (a sparse integer index), and a sidecar
   `.q4r/land_mask.json` records the mapping back to the
   full-grid pixel coordinates. Storage shrinks by ~3.3× and
   the metric kernel iterates over real data only. Dense
   full-grid output is **not supported** in v1.

3. **New `preprocess` module between `align` and `rust-core`.**
   Optional, run-time-selected transforms applied to the
   aligned zarr before metric computation:
   - **CDF matching** (per-pixel empirical CDF transform
     against a reference dataset's climatology; reference
     period is a per-run parameter).
   - **Sliding-window anomaly** (subtract rolling baseline;
     configurable window size, centered or trailing).
   Both off by default; both opt-in via `ValidationConfig`
   fields. Module lives at
   `src/next_qa4raster/preprocess/` alongside `align/` and
   `analysis/`. Adds a 5th spec to the capability map
   (`specs/SPEC-preprocess.md`).

4. **ISMN stays flat 2-D `(T, N)`, not multi-dimensional.**
   Every ISMN station × network × depth combination becomes
   its own pseudo-pixel in the N axis. **No mean / aggregation
   anywhere**, even when multiple stations from the same
   network at the same depth land in the same SMAP pixel.
   A sidecar `.q4r/ismn_stations.json` maps each N index back
   to `(pixel_id, network, depth, station_id, lat, lon,
   original_timestamp)`. Per-pixel / per-network /
   per-depth aggregates are computed by the analysis layer
   (`SPEC-analysis-reader.md`) by re-bucketing on the sidecar
   keys — not by the kernel, not by the convert layer.
   This means `rust-core` sees uniform `(T, N)` for every
   comparison; no dataset-heterogeneous shape, no new tensor
   rank to learn.

A consequence of (1) + (2) + (4) is that `align`'s
`(T, N)` output shape now uses `N = N_land_pixels` (not full
SMAP grid) and that `rust-core`'s per-pixel streaming loop
iterates over land pixels only.

## Alternatives considered

### Regrid lives in `align`

- Pros: keeps `convert` strictly native-grid; one obvious place
  for spatial logic; would not require `convert` to know
  about a "target grid" concept.
- Cons: blows `align`'s scope from "temporal matching" to
  "spatial + temporal matching", violating the single-purpose
  principle that ADR-0003 explicitly chose; would couple
  `align` to the SMAP-grid definition (or any future target
  grid); would force `align` to do re-projection for every
  pair, eliminating the cache benefit.
- Rejected: violates ADR-0003's separation of concerns; the
  whole point of `convert` producing pre-regridded zarr is
  that `align` and `rust-core` stay simple and
  shape-uniform.

### New `regrid` module between `convert` and `align`

- Pros: keeps `convert` native-grid (per its current contract)
  and `align` temporal-only; clear single-purpose module.
- Cons: an extra pipeline stage the user must invoke; the
  spatial transform gets cached at the regrid layer, but the
  SMAP target grid is fixed and never varies in practice, so
  the layer's only real choice is "now or later"; the user
  explicitly preferred "in convert to simplify."
- Rejected: user preference and the fixed-target-grid
  reality make the extra stage pure overhead.

### Multi-dimensional `(T, N, K, D)` for ISMN

- Pros: preserves the (network, depth) structure as proper
  tensor dimensions; lets `rust-core` iterate K × D without
  re-bucketing; the analysis layer can group on K and D
  trivially.
- Cons: teaches `rust-core` a new tensor rank that applies
  to ISMN only (heterogeneous shape across comparisons);
  breaks `rust-core`'s uniform `(T, N)` streaming loop; every
  metric must learn to broadcast over K × D, doubling the
  test surface; per-pixel aggregation (mean over multiple
  stations of the same network × depth in one pixel) would
  still require either explicit user choice or default
  behaviour — and the user pushed back to "no mean, keep
  all even in same pixel," which means K and D collapse
  anyway.
- Rejected: the user's "keep all even in same pixel" rule
  collapses any within-pixel aggregation that K × D would
  have expressed; with no aggregation, the dimension is
  spurious and the per-station sidecar carries all the
  information anyway. Flat `(T, N)` is simpler.

### Dense full-grid output as an option

- Pros: backward compatible with existing convert fixtures
  and tests; some downstream consumers (matplotlib, qa4sm-
  reader) may assume a fixed-grid shape; users may want to
  visualize the full grid for sanity-checking.
- Cons: doubles the test surface (sparse + dense paths);
  breaks the "sparse is faster" optimization uniformly; the
  ocean-pixel NaN rows are never useful and only cost
  storage and iteration time.
- Rejected: the user explicitly chose "default" (sparse);
  no consumer has been identified that needs dense; the
  full-grid coordinates are recoverable from the
  `.q4r/land_mask.json` sidecar if a one-off dense view
  is needed.

### Put CDF matching + anomaly inside `convert` as flags

- Pros: one fewer module; convert becomes a one-stop shop
  for "ready-to-validate zarr"; no extra pipeline stage.
- Cons: CDF matching needs a *reference period* that varies
  per validation study, not per convert run — convert-time
  baking forces a re-convert for every new study;
  anomaly window size is similarly per-study; converts the
  *expensive* convert output (the regridded zarr) into a
  *single-use* artifact, defeating the cache benefit.
- Rejected: the per-study variability of both transforms
  makes `convert`-time baking wrong as a default; the user
  explicitly confirmed the new module.

### `align` does CDF matching + anomaly as a per-pair step

- Pros: keeps the pipeline at three layers; `align` is
  already a per-pair operation.
- Cons: violates ADR-0003 (`align` is purely temporal
  matching); conflates two unrelated transforms under one
  function signature; makes `align`'s surface grow
  combinatorially (CDF + anomaly × run × pair).
- Rejected: ADR-0003 explicitly chose the separation of
  concerns; `align` should not absorb spatial or
  statistical responsibilities.

## Consequences

- **Positive:** Cross-validation runs end-to-end across SMAP /
  ISMN / FY-3 / NSMC for the first time, because all four
  produce convert zarr on the same SMAP 9 km EASE-Grid 2.0
  grid and `align`'s grid-equality check passes trivially.
- **Positive:** Storage shrinks by ~3.3× (land vs full grid)
  and the metric kernel in `rust-core` iterates only over
  pixels with real data. Cross-validation runs complete in
  less wall-clock for the same study.
- **Positive:** ISMN's per-station, per-network, per-depth
  identity is preserved without teaching `rust-core` a new
  tensor rank. The kernel sees uniform `(T, N)` for every
  comparison.
- **Positive:** CDF matching and sliding-window anomaly are
  first-class per-validation transforms with their own
  module, their own spec, and their own test surface — no
  hidden flags inside `align` or `convert`.
- **Positive:** Sidecar `.q4r/land_mask.json` and
  `.q4r/ismn_stations.json` make the sparse / per-station
  mapping auditable and recoverable, so any future
  dense-aggregate or per-network rollup is a pure
  analysis-layer concern.
- **Negative:** `SPEC-convert.md`'s current contract
  ("native per-dataset grid, no spatial transform, no
  regridding") is replaced — `convert` is now responsible
  for regridding. The spec gets a `rev D`. All existing
  convert-side fixtures, tests, and docs that asserted
  native-grid output need to be regenerated against the
  sparse SMAP-grid output form.
- **Negative:** `SPEC-align.md`'s `(T_ref, N_pix)` zarr
  shape becomes `(T_ref, N_land_pixels)`; the aligned zarr
  now carries a `.q4r/land_mask.json` reference so the
  analysis layer can map back to full-grid coordinates.
  Any test that hardcoded `N_pix = full-grid size` breaks.
- **Negative:** `SPEC-rust-core.md`'s per-pixel streaming
  loop now iterates over `N_land_pixels`, not full grid;
  the kernel gains an optional `land_pixel_id` column for
  sparse-form datasets. Test fixtures for the kernel need
  to be regenerated in sparse form.
- **Negative:** `SPEC-analysis-reader.md` gains a new
  responsibility: re-bucketing ISMN `result` outputs by
  `(pixel_id, network, depth, station_id)` so that
  per-pixel / per-network / per-depth aggregates can be
  computed for the validation report. This is ~150 LOC of
  new analysis-side code.
- **Negative:** The fixed SMAP target grid is a
  v1 commitment; any future "validate ISMN-as-reference"
  scenario would need a v2 re-spec. Out of scope for now.
- **Negative:** Vendored readers in `geo_raster_file` and
  `ismn_stm` (per ADR-0034) need to be taught the
  regrid-to-SMAP-grid step. This is a meaningful change to
  the vendored code — the existing readers produce
  native-grid outputs. The vendoring provenance
  (ADR-0034 cross-references) must be updated to reflect
  the additional transform.

## Cross-references

- [`specs/SPEC-convert.md`](../../specs/SPEC-convert.md) §
  Resolved Decisions (rev D additions: #6 regrid-to-SMAP,
  #7 sparse-land-default, #8 ISMN-flat-2D) — the
  convert-side contract that this ADR anchors.
- [`specs/SPEC-align.md`](../../specs/SPEC-align.md) §
  Resolved Decisions (new: grid-equality check passes
  trivially because convert already aligned; aligned zarr
  is sparse) — the align-side contract revision.
- [`specs/SPEC-rust-core.md`](../../specs/SPEC-rust-core.md)
  § Resolved Decisions (new: per-pixel iteration over
  land pixels only; uniform `(T, N)` shape) — the
  kernel-side contract revision.
- [`specs/SPEC-analysis-reader.md`](../../specs/SPEC-analysis-reader.md)
  § Resolved Decisions (new: ISMN re-bucketing on
  `.q4r/ismn_stations.json` for per-pixel / per-network /
  per-depth aggregates) — the analysis-side contract
  revision.
- [`specs/SPEC-preprocess.md`](../../specs/SPEC-preprocess.md)
  (new) — the new module's spec; covers CDF matching and
  sliding-window anomaly.
- [`specs/SPEC.md`](../../specs/SPEC.md) Changelog (new
  entry: `preprocess` module added at build-order position
  5 of 8).
- [`docs/decisions/0003-temporal-matching-lives-in-align.md`](0003-temporal-matching-lives-in-align.md)
  — superseded in part by this ADR for the spatial
  responsibility (which now lives in `convert`); the
  temporal-matching responsibility remains in `align`.
- [`docs/decisions/0034-vendoring-geo-raster-and-ismn-readers.md`](0034-vendoring-geo-raster-and-ismn-readers.md)
  — the reader-side precedent this ADR builds on; the
  vendored `geo_raster_file` and `ismn_stm` need to learn
  the regrid-to-SMAP-grid step.
- `tools/convert/src/next_qa4raster_convert/readers/geo_raster_file.py`
  — vendored reader that must gain the regrid-to-SMAP
  transform.
- `tools/convert/src/next_qa4raster_convert/readers/ismn_stm.py`
  — vendored reader that must gain the regrid-to-SMAP
  transform.
- `src/next_qa4raster/preprocess/` (new) — implementation
  path of the new module.
