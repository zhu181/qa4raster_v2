# Changelog

All notable changes to `next_qa4raster` are documented here. The
format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed — validate presets read the SMAP QA store, and 2017 is unfrozen

All thirteen validate presets that read a SMAP comparison now read
`F:/DATA/smap_qa_stores/smap_qa_<year>.zarr` with `variable: "sm_am"`,
replacing `F:/DATA/zarr/smap_spl3smpe_<year>.zarr` with `variable: "sm"`.
Those yearly stores were built from raw granules that no longer exist, so
they were a second source of truth that could be neither rebuilt nor
re-checked.

`scripts/merge_smap_qa_yearly.py` produces the yearly stores by
concatenating each year's four QA quarters. It is a concatenation, not a
conversion: same grid, same arrays, source dtypes kept. It refuses to
write unless `lat`, `lon`, `gpi` and `land_pixel_id` are **bit-identical**
across the four quarters, because `align` joins a point reference to a
raster positionally and only on bit-identical `lat`/`lon`
(`align/writer.py:81`) — a merge that reordered one pixel would still run
and still print numbers, paired with the wrong ISMN station. Codec and
chunk layout are inherited from the sources rather than restated, which
is the difference between 1.5 GB and 7 GB a year.

AM only, deliberately: it keeps shape ② a **three**-dataset triple
(ISMN reference, NSMC, SMAP), which is the shape `tcol` is defined over.
A second `sm_pm` comparison would make it four datasets and silently
change which pair `tcol` decomposes.

**2017 is no longer frozen.** The QA quarters for 2017 exist, so the
yearly store destroyed by the 2026-10-05 clobber is rebuildable and
`ismn_vs_nsmc_smap_2017.json` can be re-run with `scope: "all"` to gain
the tcol metrics the other four years have. The recorded SMAP medians
shift — different source, different pixel population — so the existing
tcol table in `presets/validate/shape2/README.md` is kept as a labelled
pre-migration baseline, not as current numbers.

`examples/minimal_pairwise.json` and three siblings are deliberately
untouched: they name `F:/DATA/zarr/smap.zarr`, `ismn.zarr`,
`soil_moisture` and `F:/DATA/runs/` — schema illustrations for the docs,
not runnable campaign configs.

### Added — the archive reader is blocked from validation, and why

`F:\DATA\archive` holds 48 published NSMC/FY-3 slices covering every year
the campaign uses, and none of them can feed a validate run yet. Two
independent defects, filed as Task 137 rather than fixed here:

- `ArchiveReader.grid` returns `gpis` over the full row-major cross
  product (6 480 000) but `lons`/`lats` over one axis each (3 600 /
  1 800); `select_gpis` zips them with `strict=True` and raises
  `ValueError`. Never caught, because the parity script calls
  `reader.coordinates()` instead.
- More fundamentally, `regrid_target_grid` is implemented **only** in
  `geo_raster_file`. Neither `ArchiveReader` nor the converter regrids,
  so even with the first defect fixed an archive convert emits a 0.1°
  global 6 480 000-pixel store rather than the 1 608 531-pixel M09 grid
  every validate preset needs. `SPEC-archive.md:404` says the regrid
  remains `convert`'s work; the code does not match the spec, which is
  flagged rather than silently resolved.

NSMC/FY-3 presets therefore stay on their existing stores.

### Fixed — the convert test step failed in CI on 20 phantom presets

`test_smap_presets.py` is tracked but `presets/*` is git-ignored, so in a
fresh clone the preset list was non-empty while every file in it was
absent — two entries were literal paths rather than globs, and
`sorted([Path(...)])` yields a path whether or not it exists. 20 tests
failed on files that were never there. The list is now filtered to what
exists and skips when there is nothing, so a clone skips 26 instead of
failing 20 and the real tree still runs them. The underlying policy —
whether CI should be able to check untracked, machine-local presets at
all — is filed as a follow-up rather than decided here.

### Added — the SMAP QA store family gets tracked presets

The 21 convert configs that built the 8.03 GiB of SMAP QA stores were
untracked loose JSON on `F:\DATA\smap_qa_stores` plus a git-ignored
working copy — the only record of a two-day build, and invisible to CI.
`scripts/gen_smap_qa_quarters.py` now generates 20 quarterly + 1 static
preset into `presets/convert/smap_qa/`, field for field what actually
built them, mirroring how `gen_fy3_quarters.py` handles the FY-3
quarters. `F:/DATA/smap` is gone, so these document the build; they
cannot currently re-run it.

### Fixed — a convert preset could destroy a store a validate preset reads

Seven SMAP convert presets wrote a path that eleven validate-preset
reads use, while providing none of the variable those readers ask for.
The QA per-pass layout (`sm_am` / `sm_pm`) has no `sm` array, and the
yearly `sm` namespace is read with `variable: "sm"`. This is how
`smap_spl3smpe_2017.zarr` was destroyed on 2026-10-05; 2018–2021 were one
run away. All seven now write `_qa` names outside the yearly namespace
and carry a note explaining the trap.

Two new tests guard the defect class rather than the instance:
`test_preset_path_collisions.py` fails if any convert preset breaks a
validate reader, or if two convert presets write one path with
disagreeing content; `test_smap_presets.py` now covers the new family.

### Fixed — the duplicate 2017 SMAP pair

`presets/convert/smap_2017.json` and
`presets/convert/smap/smap_spl3smpe_2017.json` were the same preset
except for `chunk_hint_pixels` (4096 against 256) and both wrote
`smap_spl3smpe_2017.zarr`, so run order decided the store's chunking.
The top-level one is marked `[SUPERSEDED]` and writes a distinct name.
The same shape exists in three FY-3 pairs; filed as a follow-up rather
than fixed here, since those describe already-built stores.

### Added — triple colocation to the shape ② campaign (ISMN vs NSMC + SMAP)

The five `presets/validate/shape2/` presets (2017–2021) were
pairwise-only and now request `scope: "all"`, adding **tcol** and
stability to a three-dataset triple: ISMN as the point reference, NSMC
and SMAP as the two raster comparisons. 2018–2021 re-run and verified —
zero negative `tcol_snr`, zero negative `tcol_err_std`, `err_std`
minimum `0.0000`, and `beta[0]` (the reference) exactly `1.0` or `NaN`.

SNR ranks **smap > nsmc > ismn** in all four years. Most of the 8 079
sensor rows cannot support a well-posed three-way decomposition
(1–32 fully scorable per year), which was invisible while the scope was
pairwise-only; pairwise coverage is unchanged at ~2 100–2 800 rows.

`scope: "all"` is the only value that yields tcol alongside pairwise —
`scope: "tcol"` drops the pairwise family entirely. The five previously
documented pairwise medians reproduce to 4 decimal places in the
re-run stores, so the widening is a lossless superset. The now-inert
`pairwise` lists were removed from these configs rather than left to
mislead.

### Fixed — shape ② 2017 is frozen; its SMAP input no longer exists

`ismn_vs_nsmc_smap_2017.json` requests variable `sm` from
`smap_spl3smpe_2017.zarr`. `presets/convert/smap_2017.json` was rewritten
for the Task 131 QA work to emit the per-pass AM/PM layout
(`sm_am` / `sm_pm`) **and writes to that same path**, so the rebuild
overwrote the yearly store the validate preset depends on. The store is
now 3 timesteps with no `sm` array, and the raw granule directory
`F:\DATA\smap` has been removed, so it cannot be rebuilt. The 2017
result store is left untouched — it is the only surviving record of
that year. New `presets/validate/shape2/README.md` documents the
collision; fixing it properly means giving the QA store its own name.

### Removed — probe and regenerable caches from the results directory

Deleted 2.28 GiB from `F:\DATA\zarr\results`: the 30 `*_aligned` align
caches, `probe_sat_pairwise.zarr` (a probe with no repo reference), and
two stores superseded by later runs. All 50 real result stores were
kept, including `smap_qa_2017w01.zarr`, which
`tasks/task_135_report.py` reads as an in-flight Task 135 result. The
`smap_qa_2017w01_aligned` cache it also reads is regenerable by
re-running `examples/from_F_DATA/validate_smap_qa_2017w01.json`.

### Fixed — `ResultReader` could not open a tcol + bootstrap result

`ResultReader.as_xarray()` raised `ValueError: different number of
dimensions on data and dims: 3 vs 2` on **every** result store carrying
bootstrap CIs alongside tcol metrics — including
`smap_fy3b_vs_ismn.zarr`. The `pairwise_cmp` branch filtered
`*_ci` arrays out of the xarray view; the `tcol_` and `stability_`
branches did not, so the rank-3 `(pixel, dataset_idx, 2)` CI arrays were
handed to `xarray.DataArray` with two dims. Both branches now filter
identically, pinned as **Resolved Decision #7** in
`SPEC-analysis-reader.md`. CI arrays stay reachable through
`as_numpy("<full array name>")`, as documented. No public API change.

The gap survived because the suite covered bootstrap *config* mapping
but never a read-back of a store that actually contains CI arrays;
`tests/analysis_reader/build_fixtures.py` now builds one
(`build_tiny_result_with_bootstrap`) and four regression tests cover it.

### Fixed — `sat_tcol_2017w01.zarr` predated the Task 108 tcol fix

The satellite × satellite tcol result store was written 2026-09-29, a
day before the Task 108 kernel fix (`43bbd3c`, 2026-09-30), and was
never re-run — so it still carried the exact defect that fix removed:
negative `tcol_snr` (to −60.5) and negative `tcol_err_std` (to −236.4).
Re-running the preset drops fully-scorable pixels from 76 891 to
**20 431 / 1 608 531**; the store now has zero negative `snr` and zero
negative `err_std` values. A kernel fix applies to code, not to
already-written zarrs.

### Phase 8 complete — `align` spatial identity (ADR-0036)

`align` rev C landed. The satellite × ISMN point-reference path now
resolves spatial **identity** by exact `land_pixel_id` match, so a 56-
station ISMN reference pairs with a 1 608 531-pixel M09 raster
comparison. **All four `examples/from_F_DATA` validate presets now
run**; the `ValueError: Reference and comparison must share the same
lat grid` that previously blocked every ISMN pairing is gone. The
satellite × satellite path is **bit-identical** (Task 60 pins it).

### SMAP QA campaign

SMAP's 1 114 GiB of real granules (1 793 files, 2017–2021) converted to
**20 quarterly stores (8.03 GiB)** on the 1 608 531-pixel M09 land mask
plus a static `(N,)` store, then validated against NSMC for 2017-W01.
Per-pass AM/PM arrays (`sm_am`/`sm_pm`, `surface_flag_am`/
`surface_flag_pm`) are the store's real content. Integrity scan: **1793/
1793 readable** after one truncated granule was replaced. SMAP is
**not yet in the `tools/archive` pipeline** — out of scope this round.

### Campaign (Phase 9)

The four-shape validation campaign is complete: **37 planned
(shape, year) pairs, every one converted and validated, no failures.**
Inventory in `docs/campaign-inventory.json`, regenerated by
`scripts/campaign_inventory.py`.

- **① NSMC vs ISMN** — 14 years, 2010–2023. 1 597–2 963 scorable
  stations of 8 079, 22–49 networks, 58–77 sensor types.
- **② SMAP + NSMC vs ISMN** — 5 years, 2017–2021, two comparison
  groups per store.
- **③ SMAP vs FY-3B (tcol)** — 1 store, all 56 COSMOS stations
  scorable, 3 comparison groups.
- **④ FY-3B/C/D vs ISMN** — 17 satellite-years, 2011–2023, against
  the all-networks ISMN reference.

Headline result: **ubrmsd does not discriminate between these products,
`pearson_r` does.** ubrmsd spans 0.0493–0.0581 across every product
and year (17 % spread) while median r spans 0.3254–0.6692 (103 %
spread). SMAP correlates ~0.13 better with in-situ probes than NSMC and
~0.15 better than FY-3. Bias sign differs by product: FY-3 negative in
all 17 satellite-years, NSMC negative in 12 of 14, SMAP positive in 4
of 5.

Per-sensor breakdowns against the all-networks reference span
`pearson_r` −0.30 … +0.88 — far wider than the 0.44 headline, so
**sensor type explains more variance than the product or the year does.**

**ISMN figures here are not comparable with numbers produced before
ADR-0044**, which moved ISMN identity from station to sensor. Earlier
station-keyed counts describe a different population.

### Added

- **`align.AlignedPair` / `write_aligned_pair` — per-side variable
  names.** `reference_variable` and `comparison_variable` replace the
  single shared `variable`, so the two inputs need not name the value
  array the same way (SMAP's `sm_am` vs NSMC's `sm`). The legacy
  `variable` field is retained as the fallback for any unset side.
  `SPEC-align.md` § Resolved Decisions 3 updated first. The `validate`
  pipeline now honours the reference's own `variable`, which it
  previously parsed and ignored.
- **`convert` product metadata** — `.q4r/product_metadata.json` sidecar
  per store, with `unreadable_files`; an unreadable granule is excluded
  and named rather than crashing the write phase.
- **`rust-core`** — compiled library that owns the zarr streaming
  loop and the metric kernel. Implements every metric in
  `PAIRWISE_METRICS`, `TCOL_METRICS`, `STABILITY_METRICS`
  (mirrored from `neo_qa4raster`'s PyTorch path; pinned by
  `crates/ref-tests`).
  - Streaming runner holds peak RSS below `1.5×` chunk size on
    the standard fixture.
  - Bootstrap CIs: percentile, basic, BCa.
  - Output zarr schema includes `lat` / `lon` / `gpi`
    auxiliary 1-D arrays for spatial selection in downstream
    analysis (`ResultReader.swap_dims({"pixel": "lat"})`).
- **`pyo3-bindings`** — Python extension module
  (`next_qa4raster._native`) exposing the rust-core public
  surface (`ValidationConfig`, `DatasetRef`, `MetricSpec`,
  `BootstrapConfig`, `RunSummary`, `run`, etc.). GIL released
  during the streaming compute loop via
  `pyo3::Python::allow_threads`. CoreError → Python exception
  mapping table.
- **`convert`** — `next_qa4raster_convert` Python package
  (`tools/convert/`). Reuses `neo_qa4raster`'s reader registry
  to read HDF5 / NetCDF / ISMN and writes self-contained
  per-dataset zarr v3 stores with native time axes. Atomic
  write (tmp + rename) plus `.q4r/{chunk_hint,source}.json`
  sidecars. Idempotent on unchanged source.
- **`align`** — `next_qa4raster.align.reference_driven` takes
  one reference zarr + one or more comparison zarr and
  produces pair-aligned zarr ready for `rust-core`. Temporal
  matching algorithm copied verbatim from
  `neo_qa4raster.adjustments.temporal_match._nearest_indices`
  (parametric equivalence verified by
  `tests/scripts/` + `crates/ref-tests/python/`).
- **`analysis-reader`** — `next_qa4raster` Python package
  (under `src/`). Public surface:
  - `ConfigDict` pydantic v2 model + `adapt_legacy_to_new`
    deprecation adapter (one `DeprecationWarning` per legacy
    `neo_qa4raster` field with `stacklevel=2`).
  - `parse_config(Path | dict)` — single entry point for
    config loading.
  - `run_validation(config, output, *, dataset_cache, overwrite,
    log_level)` — orchestrates `parse_config` →
    `align.reference_driven` → `_native.run`.
  - `ResultReader.as_xarray()` /
    `ResultReader.as_numpy(metric)` /
    `ResultReader.to_netcdf(path)`.
  - `python -m next_qa4raster validate <config>` CLI with
    documented exit codes (0 success, 2 config error, 3
    pipeline error, 130 interrupted).
- **`ref-tests`** — Rust integration tests pinning every
  metric output to the `neo_qa4raster` reference within
  per-metric tolerance (`crates/ref-tests/src/tolerance.rs`).
  Python integration tests pinning matching semantics + zarr
  schema compatibility + end-to-end pipeline on the committed
  synthetic fixture (`crates/ref-tests/python/`).
- **CI matrix** — `.github/workflows/ci.yml` runs seven jobs
  on `[windows-latest, ubuntu-latest]`: `setup`,
  `rust-build`, `rust-test`, `maturin-develop`,
  `python-test`, `lint-rust`, `lint-python`. The
  `lint-python` job runs `scripts/check_env_contract.py`,
  which enforces the env-var contract documented in
  `SPEC-dist.md` § Environment Variables.
- **Release workflow** — `.github/workflows/release.yml`
  builds Windows + Linux wheels + source distributions,
  publishes to PyPI via trusted publishing (OIDC, no API
  tokens in CI secrets), and creates a GitHub Release.
- **Environment variable contract** —
  `scripts/check_env_contract.py` enforces the table in
  `SPEC-dist.md`. Documented variables: `NEXT_Q4R_CHUNK_PIXELS`,
  `NEXT_Q4R_LOG_LEVEL`, `NEXT_Q4R_LOG_FORMAT`,
  `NEXT_Q4R_DATASET_CACHE`, `NEXT_Q4R_NO_RESUME`,
  `NEXT_Q4R_TEST_REF_INSTALL_PATH`.

### Changed

- **Records refresh (2026-10-05).** `docs/STATUS.md` re-measured: the
  test posture table now reflects the current tree (root `testpaths`
  381 → **465**, `tools/convert` 88 → **545**, `tests/` 249 → **325**),
  and the obsolete "the four `from_F_DATA` presets fail at the first
  pair" note is corrected — Phase 8 unblocked them. An open-work review
  (`tasks/review-open-work.md`) corrected three stale `[IN-PROGRESS]`
  status lines: Task 102 is 15/15 built (not "13 queued"), Task 121's
  scope table misclassifies NSMC 2024, and Task 89's test counts were
  stale.
- **`convert`: the `ismn_stm` reader now keeps only ISMN quality-`G`
  observations by default (ADR-0042, `SPEC-convert.md` rev H).** The
  reader has always parsed the per-observation quality flag on every
  `.stm` value line but discarded it at the pivot, so no ISMN store
  carried quality information and no later stage could filter on it —
  `align` has no `reference_flag` array and `rust-core` reads no flag
  array, so every finite observation entered a metric regardless of
  class. New `reader_options.quality_flags` (absent → `("G",)`,
  `null` → accept every flag, list → exactly those, case-insensitive)
  **drops** non-accepted rows before the pivot: they leave no value and
  no timestamp. The `-9999.0` sentinel path is unchanged. This restores
  the predecessor `local_qa4sm` `FIL_ISMN_GOOD` filter. **Existing ISMN
  stores are stale and must be re-converted**, and because ISMN is the
  *reference* in every shape-2 preset, its filtered time axis moves
  `n_reference_timesteps` and every ISMN result — no pre-rev-H ISMN
  number stays comparable.
- **The FY-3 presets now set `composite_window_hours = 24.0`, so the FY-3
  path actually composites instead of merely regridding (ADR-0041).**
  The option was never set, so it sat at its 12 h default — and it is a
  **half-width**, and every swath's observation time is the *filename
  midnight* (the real overpass time-of-day is never read). A 12 h
  half-width therefore matched only the same day's file. FY-3C's daily
  gaps reshuffle (consecutive-day Jaccard 0.53–0.56, ~5-day orbit
  near-repeat), so a pixel missed one day is usually covered within a day
  or two; averaging over ±1 day converts that redundancy into coverage.
  `T` stays 7, so the `(T, N)` shape, the time axis and ADR-0039's
  five-pair floor are unaffected. Measured: NSMC × FY-3C goes from
  539 034 to **1 162 091** pixels at ≥5 co-valid targets (2.16×) and from
  41 232 to **648 990** at all seven (15.7×); NSMC × FY-3B from 333 634 to
  **1 171 318** (3.51×). `sat_pairwise_2017w01` reports 4 822 ok /
  1 165 882 any-metric (was 4 043 / 543 623) and `sat_tcol_2017w01`
  **76 889** (was 13 580). **This does not help sat × SMAP**:
  `composite_window_hours` is read only by the `geotiff_strip` (swath)
  path, so NSMC (`envi_bsq`) and SMAP (`hdf5_smap`) have no composite
  step — NSMC × SMAP is unchanged and FY-3C × SMAP improves only 1.86×,
  with its all-7 intersection still **0** behind FY-3's 57.89 °N product
  ceiling. **A "daily" value is now the mean of that day and its two
  neighbours**, so every cross-timestep metric — all correlations, and
  Theil-Sen stability — describes a smoothed series and is not comparable
  to pre-ADR-0041 runs. Also records that a longer *conversion* window is
  not a coverage fix, and that a convert store must be read by array
  *name* (`array_keys()` order is not stable when a store has more than
  one data array).
- **`align`: spatial identity resolution — a point reference can now pair
  with a raster comparison** (`SPEC-align.md` rev C, per
  [ADR-0036](docs/decisions/0036-align-spatial-identity-resolution.md)).
  `align` previously required the reference and comparison to have
  bit-identical `lat`/`lon` and mapped the comparison **positionally**, so
  an ISMN reference (N = 56 stations) against a satellite store
  (N = 1 608 531 land pixels) failed with
  `ValueError: Reference and comparison must share the same lat grid`,
  and every ISMN-referenced preset in `examples/from_F_DATA/` was
  unrunnable. The mode is now **detected, not configured**: identical
  grids still map positionally and stay bit-identical, while differing
  grids with `land_pixel_id` present on both sides are joined by exact
  `land_pixel_id`. Anything else is still the rev-B `ValueError`, so the
  failure is loud rather than silently wrong.
  `.q4r/alignment.json` moved to `version: 2`, adding `spatial_mapping`
  (`"identical-grid"` / `"land_pixel_id"`), `n_spatial_matched` and
  `n_spatial_missing`; the result `N` axis is the **reference's**, so an
  ISMN-referenced run yields one row per station and its land mask is the
  reference's 56 pixels rather than the satellite's 1 608 531.
- **`convert`: the sparse land grid is now a frozen, SMAP-derived
  committed asset** (`grids/assets/m09_land_pixels.npz`, 1 608 531
  pixels) instead of the synthetic `arange(2942681)` placeholder, and
  the sparse `land_pixel_id` written by the writer defaults to the
  store's own `gpi` array rather than `arange(N)`. Every dataset
  converted against `smap_9km_ease_grid_2` therefore shares one N axis
  in one order, which is what `align`'s bit-identical grid check
  requires. ISMN stations are snapped onto the asset with
  `nearest_land_pixel` (`reader_options.land_snap_radius_km`, default
  25 km); a station with no asset pixel inside the radius is now a
  hard `ReaderError`. See
  [ADR-0035](docs/decisions/0035-frozen-m09-land-grid-asset.md) and
  `SPEC-convert.md` rev F. **Re-converting every store is required.**
- **`mse_decomposition` component order now matches pytesmo.** The
  Rust kernel previously returned `(mse, mse_bias, mse_var, mse_corr)`
  (the historical `neo_qa4raster` order); it now returns pytesmo's
  documented order, `(mse, mse_corr, mse_bias, mse_var)`, per
  [ADR-0033](docs/decisions/0033-mse-decomposition-component-order.md).
  **Breaking for direct callers of the Rust kernel** that index slots
  1–3: slot 1 is now `mse_corr` rather than `mse_bias`. There is no
  effect on the result zarr — the streaming runner reads slot 0 (the
  MSE), which is unchanged, and the `(N, 4)` shape is unchanged.

### Fixed

- **`validate`: a bare-date `time_range` end bound silently truncated the
  final day (ADR-0040).** `time_range` is typed as a pair of dates and is
  rendered with `date.isoformat()`, so it reaches the binding as a bare
  `YYYY-MM-DD`, which parsed to **midnight** — and the kernel's window is
  inclusive at both ends. `["2017-01-01", "2017-01-07"]` therefore
  selected six whole days plus a single instant of the seventh: on an
  hourly axis, 145 rows instead of 168. A 7-day request returned 6 days.
  A bare-date end bound is now expanded to `23:59:59.999999999`, so a
  date range means the days named; a bound carrying a time component
  keeps its exact-instant meaning, and the start bound stays at midnight
  (expanding it backwards would pull in the previous day). **No satellite
  × satellite pinned value moves** — those axes are midnight-stamped, so
  the selected rows are identical, which is exactly why this survived.
  ISMN results move upward: SMAP × ISMN went from 13 to 14 of 56
  stations, and the 2017 window from 145 to 168 rows / 771 to 874
  co-valid pairs. The implementation is confined to the binding's
  `parse_time_range`; the kernel's instant-based contract is unchanged.
- **`rust-core`: the pairwise family scored nothing on a point reference,
  and only 2.6 % of a satellite pair (ADR-0039).** The propagate rule
  required both products to be present at *every* timestep in the window.
  Because `align` is reference-driven and keeps the whole reference time
  axis, the SMAP × ISMN run aligned to 77 593 rows (168 in-window)
  against 7 daily satellite values — and since ISMN reports roughly
  hourly, a satellite observation at every ISMN timestep is impossible
  for **any** station on **any** window, with longer windows strictly
  worse. The run produced **0** of 56 stations from 874 co-valid pairs,
  the best-covered station holding 107 of 168 valid rows. The streaming
  runner is now **available-case**: it compacts each
  `(reference, comparison)` pixel pair to its mutually-finite timesteps,
  once per pixel × comparison, and requires `MIN_VALID_TIMESTEPS = 5`,
  reusing the compacted pair for the metric *and* its bootstrap CI so the
  two can never disagree about which observations exist. The metric
  functions keep their propagate guards as a defensive contract, so
  nothing can rank a NaN. Deliberately implemented in the runner rather
  than in each metric: doing it per metric would have diverged all 10
  `pytesmo`-target metrics from `pytesmo` on NaN-bearing input and needed
  10 new per-metric references for what is really a pair-*selection*
  decision. No pinned reference value moved — every ref-test fixture is
  complete, where the two rules coincide. Yield on the satellite ×
  satellite window rises from 42 430 pixels with any metric (and 0 fully
  scorable) to 543 623 (4 043 fully scorable) — deliberately not the sum
  of its comparisons (FY-3C 539 034 + SMAP 8 711), because available-case
  lets a pixel be scored for both, so the sets overlap by 4 122 where
  propagate made them disjoint. SMAP × ISMN now
  scores 14 of 56 stations and FY-3B × ISMN 24 of 56, where both were
  previously **0**.
- **`rust-core`: `tcol` computed a confident result from no data.**
  `tcol()`'s guard was `n < 2 || ref_ind > 2` with **no** NaN check, and
  the runner passes raw aligned columns — so a pixel with no data
  arrived as a full-length all-NaN triple, passed the length test, and
  the arithmetic ran on NaN. Triple collocation then returned
  `beta == 1.0`, `err_std_scaled == 0.0` and `snr == +inf` for **every
  one of 1 608 531 pixels**, including the **573 625** with zero triple
  observations; because `snr` was `+inf` the run also reported
  `n_pixels_with_any_metric: 0`, so output that looked fully populated
  with confident numbers was in fact entirely unusable.
- **`rust-core`: `tcol` now omits incomplete triples instead of
  propagating NaN (ADR-0038).** Applying the pairwise NaN policy to
  `tcol` made it return NaN for **every** pixel on the real
  2017-01-01..07 window: propagate demands that all three satellites be
  valid at all 7 timesteps, and the measured per-pixel triple co-valid
  count tops out at 6, so no pixel qualifies — and the requirement grows
  strictly harder as the window lengthens. `tcol` is a covariance
  *estimator*, so it now drops the timesteps where any operand is NaN and
  requires at least `TCOL_MIN_SAMPLES = 4` survivors, that being the
  smallest sample for which a 3×3 covariance with `ddof = 1` (rank
  `≤ m − 1`) can be full rank. This is a deliberate, documented divergence
  from pytesmo, whose `tcol` propagates NaN via `np.cov`; the divergence
  is carried by the per-metric simpler-Python reference per ADR-0029 and
  recorded in `specs/SCHEMA.md`. The pairwise family's propagate policy is
  superseded by ADR-0039's runner-level available-case rule (above),
  which is the same argument applied to `(reference, comparison)` pairs;
  the propagate guards remain in the metric functions as a defensive
  contract. The `+inf` SNR branch for a genuinely answered but
  degenerate input (constant series) is also unchanged — that is
  pytesmo's 0/0 contract about *values*, not missing data (ADR-0030).
- **`rust-core`: `spearman_r` invented a correlation from missing
  data.** `ranks()` detects ties with `==`, and `NaN == NaN` is
  `false`, so every NaN became its own singleton rank group and was
  assigned a distinct rank. An all-NaN column therefore ranked to
  `[1, 2, …, n]` on both operands and `pearson_r` on those ranks
  returned exactly `1.0`. On the first real cross-validation run
  (NSMC × FY-3C, 2017-01-01..07) `spearman_r` was finite for
  **1 604 274 of 1 608 531** pixels (99.7 %), including **287 409**
  all-NaN pixels reporting `1.0`. Every metric now **propagates** NaN
  with the guard applied before any ranking (ADR-0037); `mad` had the
  same defect via `median` and is fixed too. `kendall_tau` previously
  dropped NaN pairs, citing a `scipy` default of `nan_policy='omit'`
  that does not exist — scipy defaults to `'propagate'` for both
  `spearmanr` and `kendalltau` — and now propagates as well. No pinned
  reference value moved: the ref-test fixtures contain no NaN, which is
  exactly why no gate caught this, so a NaN-bearing integration fixture
  was added.
- **`rust-core`: `ok_pixels` / `error_pixels` read as total failure on
  healthy sparse data.** The two fields partition `n_pixels` (`ok` =
  every requested metric finite), so on real gappy data `ok_pixels` is
  legitimately `0` and `error_pixels` legitimately all of them — but
  the docs claimed `error_pixels` counted `CoreError::Numerical`, a
  variant that is never constructed, and the CLI logged it as
  `"0/1608531 ok, 1608531 errors"` while 41 232 pixels held correct
  metrics. `.q4r/run.json` now also carries
  `n_pixels_with_any_metric`, and the CLI reports "pixels fully
  scorable … with at least one metric". `RunSummary` itself is
  unchanged, so no consumer breaks.
- **`convert`: the SMAP (`hdf5_smap`) read path misindexed every
  pixel.** The HDF5 flat-index branch inside `_read_native` was gated
  on `arr.ndim != 2`, but SMAP's `soil_moisture` *is* 2-D
  (1624 × 3856), so it took the ENVI/GeoTIFF column-sliced branch
  instead and read `arr[gpi // n_cols, gpi % n_cols]` with `n_cols`
  from the config's placeholder grid spec. Every pixel was wrong, and
  because the placeholder's `n_rows * n_cols` is only 3 956 064 it
  also NaN'd every land pixel with a larger EASE index — 110 827
  finite values on the 2017-06-28 smoke day instead of 849 173. The
  branch is now selected by `reader_options.format`, and the store's
  values are bitwise identical to a direct HDF5 read at the land
  pixels.
- **`convert`: every FY-3 (`geotiff_strip`) regrid composite came back
  all-NaN.** `_read_regrid` unpacked its `loaded` list as
  `(date, array)` while `temporal_composite`'s `swath_files` contract
  wants `(obs_time_ns, path)`; the "path" it passed was the decoded
  data *dict*, so `_read_swath_var` raised on each file and the
  composite swallowed the error into NaN. `loaded` now carries
  `(date, path, arrays)` and the regression test asserts the argument
  is a real path rather than only checking the output is finite.
- `crates/rust-core/tests/schema_smoke.rs` did not compile, which
  blocked `cargo test -p rust-core` in its entirety (Task 35). The
  spec/Rust inventory cross-check now runs: 14 tests pass.
- The tcol golden *consumers* now read the post-Task-27 `(N,)` golden
  shape instead of the old `(N, 3)` one, so
  `cargo test -p ref-tests` and `cargo test -p rust-core --test
  ref_smoke` compare the right values instead of panicking on shape
  (Task 46).
- **`convert`: the FY-3 (`geotiff_strip`) regrid path returned an
  all-NaN variable.** The temporal-compositing window compared
  `DatetimeIndex.asi8` — microseconds under pandas 3, where a
  `DatetimeIndex` built from naive `datetime`s is `datetime64[us]` —
  against swath timestamps in nanoseconds, and separately mixed local
  time with UTC. Both sides now go through the single
  `next_qa4raster_convert.timeaxis.to_time_ns` helper
  (`SPEC-convert.md` rev E #6). **Converting FY-3 again is required**:
  any store produced by the old path has an all-NaN variable.
- **`convert`: a regrid read on a non-SMAP grid recursed until
  `RecursionError`.** `_read_regrid`'s "fall back to a native read"
  called `read()`, which dispatched straight back into it. The native
  path is now a separate `_read_native()`, so the fallback runs once.
- **`convert`: `pandas` is now a declared dependency.** Three vendored
  readers import it unconditionally, but it was missing from
  `tools/convert/pyproject.toml` and was previously resolved by
  accident.

### Removed

- (none — first release)

### Security

- Trusted publishing from day one (no long-lived PyPI API
  tokens in CI secrets). GitHub Actions SHAs pinned in both
  workflows.

## [0.1.0-dev] — initial development tag

The repository has carried the version `0.1.0-dev` since the
foundation slice (Task 3). No published artifacts yet — this
section is the placeholder for the first public release notes.

[Unreleased]: https://github.com/zhu181/qa4raster_v2/compare/main...HEAD
[0.1.0-dev]: https://github.com/zhu181/qa4raster_v2/releases/tag/v0.1.0-dev