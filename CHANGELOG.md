# Changelog

All notable changes to `next_qa4raster` are documented here. The
format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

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