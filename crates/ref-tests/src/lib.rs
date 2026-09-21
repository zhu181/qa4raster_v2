//! `ref-tests` — integration-gate test harness that pins
//! `next_qa4raster`'s outputs to the `neo_qa4raster` / pytesmo
//! reference values within a documented tolerance.
//!
//! Per `specs/SPEC-ref-tests.md`, this crate is the integration
//! gate. The four test categories (SPEC-ref-tests.md § Test
//! Categories):
//!
//! 1. Per-metric equivalence — `tests/metric_equivalence.rs`
//!    pins every metric in `PAIRWISE_METRICS`, `TCOL_METRICS`,
//!    `STABILITY_METRICS` against the committed `fixtures/expected/
//!    *.npy` reference values within the per-metric tolerance in
//!    [`tolerance::tolerance_for`]. Landed in Task 14 (the 19
//!    tests are the AC-1 coverage Task 15 just flipped the box
//!    for).
//! 2. Matching equivalence — Python-side
//!    `python/test_matching_equivalence.py` parametrises the
//!    `nearest_indices` battery and asserts equality with the
//!    `neo_qa4raster.adjustments.temporal_match._nearest_indices`
//!    reference (Task 15).
//! 3. Schema compatibility — `tests/schema_compatibility.rs`
//!    (Rust / `zarrs` side) + `python/test_schema_compat.py`
//!    (`zarr-python` side) verify that every output zarr this
//!    library produces (`convert` per-dataset, `align`
//!    pair-aligned, `rust-core` result) opens in both libraries
//!    with the documented array set, shapes, and dtypes (Task 15).
//! 4. End-to-end pipeline — Python-side
//!    `python/test_pipeline_e2e.py` drives the full pipeline on
//!    the committed synthetic fixture as a stand-in for the
//!    deferred `smap_one_year.zarr` + `ismn_one_year.zarr` and
//!    asserts every metric value matches the committed reference
//!    within tolerance (Task 15).
//!
//! The shared scaffolding:
//!
//! - [`tolerance`] — per-metric tolerance constants and the
//!   [`tolerance::tolerance_for`] lookup table. Authoritative
//!   source of tolerances per `SPEC-ref-tests.md` § Acceptance
//!   criteria; the Python counterpart at
//!   `crates/ref-tests/python/_helpers.py` is a deliberate
//!   mirror (documented there).
//! - [`fixtures`] — loaders for the committed zarr stores
//!   ([`AlignedFixture::open`], [`FixturePath`]), plus the
//!   helpers to extract per-pixel `&[f64]` columns that the
//!   metric kernels consume.
//!
//! ## Fixtures
//!
//! The committed `tiny_synthetic.zarr/` (Task 14) is the 30-day ×
//! 4-pixel pair-aligned fixture. The committed
//! `convert_synthetic.zarr/` (Task 15) is a real
//! `next_qa4raster_convert` CLI output (10-day × 5-pixel
//! synthetic reader) used by the schema-compat tests to pin that
//! a real `convert` output opens in both libraries. Real
//! SMAP/ISMN fixtures (`smap_one_year.zarr` / `ismn_one_year.zarr`)
//! remain deferred — no SMAP HDF5 or ISMN extract exists in the
//! workspace, and AGENTS.md "Never" forbids reading raw HDF5/
//! ISMN outside `convert`.
//!
//! ## Bug fix: root group metadata
//!
//! The schema-compat test (Task 15) caught that
//! `rust_core::output::writer::write` never wrote the root
//! `zarr.json` group metadata — the result store was a bare
//! directory of array nodes that neither `zarr-python` nor
//! `zarrs` could open as a group. Fixed in the writer (Task 15);
//! see `crates/rust-core/src/output/writer.rs` for the rationale.
//!
//! Per AGENTS.md "Always: reference specs in commit messages",
//! Task 14 implements `SPEC-ref-tests.md` § Acceptance criteria
//! items 1 (Cargo deps) and 2 (tolerance constants) plus the
//! § Tech Stack fixture side. Task 15 adds the matching
//! equivalence, schema compatibility, and end-to-end pipeline
//! test categories and the root group metadata writer fix.

pub mod error;
pub mod fixtures;
pub mod tolerance;

// `approx` is re-exported so the integration tests can write
// `ref_tests::assert_close!`-style comparisons without re-importing
// it directly. Keeping the re-export scoped to this crate avoids
// pulling `approx` into the `next_qa4raster` Python surface
// (which depends on neither `ref-tests` nor `approx`).
pub use approx;
