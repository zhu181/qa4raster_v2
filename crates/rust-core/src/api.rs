//! Stable public API surface that `pyo3-bindings` wraps.
//!
//! This module is the **single contract** between the Rust metric
//! kernel and every other layer of the system. Per
//! `specs/SPEC-rust-core.md` § Public Rust API:
//!
//! - One entry point: [`run`]. Takes a [`ValidationConfig`], writes
//!   to an output path, returns a [`RunSummary`].
//! - Concrete types live in the submodules; `api.rs` re-exports only.
//!
//! Anything not re-exported from this module is internal and may
//! change without notice.

use std::path::{Path, PathBuf};

use crate::dataset::schema::PairwiseMetric;
use crate::error::{CoreError, CoreResult};

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

/// One zarr dataset, identified by on-disk path and the array name
/// holding the variable of interest.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DatasetRef {
    /// Path to a zarr group on disk. The group's `time`, `lat`, `lon`,
    /// `gpi` arrays are read by [`crate::dataset::DatasetStore`].
    pub path: PathBuf,
    /// Array name inside the group holding the soil-moisture (or other)
    /// variable. Typically `"soil_moisture"`.
    pub variable: String,
}

/// Inclusive time range filter applied per-pixel before metric
/// computation. Both endpoints are interpreted as ISO-8601 strings by
/// the binding; the kernel itself stores them as parsed timestamps
/// (nanoseconds since the Unix epoch).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TimeRange {
    /// First valid timestamp (inclusive), in nanoseconds since the
    /// Unix epoch. Validated by the binding layer before crossing the
    /// FFI boundary (see SPEC-pyo3-bindings.md OQ1 = A).
    pub start_ns: i64,
    /// Last valid timestamp (inclusive), in nanoseconds since the
    /// Unix epoch.
    pub end_ns: i64,
}

/// Geographic bounding box filter applied per-pixel.
///
/// **Convention is `(south, west, north, east)` — in that order.**
/// This matches the `pyo3-bindings` OQ2 = B decision and is the order
/// the binding layer hands in from Python.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BBox {
    /// Southernmost latitude in degrees, inclusive. Must be `≤ north`.
    pub south: f64,
    /// Westernmost longitude in degrees, inclusive. Must be `≤ east`.
    pub west: f64,
    /// Northernmost latitude in degrees, inclusive. Must be `≥ south`.
    pub north: f64,
    /// Easternmost longitude in degrees, inclusive. Must be `≥ west`.
    pub east: f64,
}

/// Which metric(s) to compute for every (reference, comparison) pair.
///
/// The variants are stable; new metric kinds are added by extending
/// [`PairwiseMetric`] (not by adding new variants here) and by
/// updating `specs/SPEC-rust-core.md` and `neo_qa4raster/io/schema.py`
/// (see AGENTS.md "Ask first").
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MetricSpec {
    /// One or more pairwise metrics (named in `PAIRWISE_METRICS`).
    /// The vector is deduplicated and order-preserving.
    Pairwise(Vec<PairwiseMetric>),
    /// The triple-collocation metric family (`snr`, `err_std`, `beta`
    /// on the three datasets). Requires ≥ 3 datasets total.
    TCol,
    /// Theilslopes-based stability metrics. Computed per dataset
    /// against itself.
    Stability,
    /// Compute pairwise + tcol + stability in a single pass.
    All,
}

/// Bootstrap confidence-interval method.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BootstrapMethod {
    /// Naive percentile interval.
    Percentile,
    /// Basic (reflection) bootstrap interval.
    Basic,
    /// Bias-corrected and accelerated interval.
    BCa,
}

/// Bootstrap configuration. `seed == None` means "use
/// [`DEFAULT_BOOTSTRAP_SEED`]".
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BootstrapConfig {
    /// Number of resamples. Must be `> 0`; otherwise [`run`] returns
    /// [`CoreError::InvalidBootstrapConfig`].
    pub n_resamples: usize,
    /// CI method.
    pub method: BootstrapMethod,
    /// Optional seed. When `None`, [`DEFAULT_BOOTSTRAP_SEED`] is used.
    pub seed: Option<u64>,
}

/// Top-level run configuration. The single argument to [`run`].
#[derive(Debug, Clone, PartialEq)]
pub struct ValidationConfig {
    /// The reference dataset. All pairwise metrics compare each
    /// entry in [`Self::comparisons`] against this.
    pub reference: DatasetRef,
    /// One or more comparison datasets. Must be non-empty.
    pub comparisons: Vec<DatasetRef>,
    /// Which metric(s) to compute.
    pub metrics: MetricSpec,
    /// Optional inclusive time filter.
    pub time_range: Option<TimeRange>,
    /// Optional geographic bounding-box filter.
    pub bbox: Option<BBox>,
    /// Optional bootstrap configuration. When `Some`, every metric
    /// is reported with a CI.
    pub bootstrap: Option<BootstrapConfig>,
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

/// Per-pixel counts and timing returned by [`run`].
#[derive(Debug, Clone, PartialEq)]
pub struct RunSummary {
    /// Stable run identifier (UUIDv4 as a hyphenated string). Echoed
    /// into the output zarr's `.q4r/run.json` sidecar.
    pub run_id: String,
    /// Total pixels the streaming runner attempted.
    pub n_pixels: usize,
    /// Pixels that produced finite metric values for **every**
    /// requested metric.
    ///
    /// On real gappy data this is legitimately 0 whenever one comparison
    /// is thinner than the others: the pixel must be complete for *all*
    /// metrics and *all* comparisons to count. It is **not** an error
    /// signal — see [`RunOutputs::n_pixels_with_any_metric`] for the
    /// "did this run produce anything at all" counter.
    ///
    /// [`RunOutputs::n_pixels_with_any_metric`]: crate::stream::RunOutputs::n_pixels_with_any_metric
    pub ok_pixels: usize,
    /// Pixels that did **not** produce finite values for every requested
    /// metric — i.e. `n_pixels - ok_pixels`. This is a partition, not an
    /// error count: insufficient data is counted here, because a pixel
    /// whose slot is `NaN` in the output zarr is a pixel that cannot be
    /// used downstream.
    ///
    /// (Task 69, 2026-09-26: this previously claimed to count pixels that
    /// "hit at least one [`CoreError::Numerical`]", but that variant is
    /// never constructed anywhere in the kernel, so the documented meaning
    /// and the implementation's `any_err` flag disagreed. The
    /// implementation's partition is the accurate description and is what
    /// is documented here now.)
    pub error_pixels: usize,
    /// Wall-clock seconds between the first pixel job starting and
    /// the last pixel job finishing.
    pub duration_seconds: f64,
}

/// Fixed default bootstrap seed used when
/// `BootstrapConfig.seed == None`.
///
/// Chosen for readability over cryptographic strength — `ref-tests`
/// rely on this being stable across releases (see
/// `specs/SPEC-rust-core.md` § Resolved Decisions 2).
pub const DEFAULT_BOOTSTRAP_SEED: u64 = 0xC0FFEE;

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------

/// Compute the requested metrics on every (reference, comparison)
/// pair and write results to `output` (a zarr group path).
///
/// Returns a [`RunSummary`] with per-pixel counts and timing.
///
/// This function is the only entry point exposed to
/// `pyo3-bindings`. Internal modules may change freely; this
/// signature is stable.
///
/// # Errors
///
/// - [`CoreError::ZarrRead`] / [`CoreError::MissingDatasetField`] —
///   the input datasets could not be opened or are missing required
///   arrays.
/// - [`CoreError::InvalidMetricSpec`] / [`CoreError::InvalidBootstrapConfig`] /
///   [`CoreError::InvalidFilter`] —
///   the config is internally inconsistent (zero comparisons,
///   unknown metric name, zero resamples, inverted time range, etc.).
/// - [`CoreError::ZarrWrite`] / [`CoreError::OutputDir`] —
///   the output store could not be written atomically.
///
/// Per-pixel numerical failures are **not** an error — they show
/// up in [`RunSummary::error_pixels`] and as `NaN` slots in the
/// output zarr. This is by design (see SPEC-rust-core.md §
/// Streaming runner: continue-on-error). Note that
/// [`RunSummary::error_pixels`] therefore counts "not fully scorable",
/// not "kernel failure"; `.q4r/run.json` carries
/// `n_pixels_with_any_metric` to separate the two.
pub fn run(config: ValidationConfig, output: &Path) -> CoreResult<RunSummary> {
    // Top-level wiring: validate config, run the streaming
    // pipeline, atomically write the result store, return summary.
    if config.comparisons.is_empty() {
        return Err(CoreError::InvalidMetricSpec(
            "at least one comparison dataset is required".to_string(),
        ));
    }
    if let Some(bootstrap) = config.bootstrap {
        if bootstrap.n_resamples == 0 {
            return Err(CoreError::InvalidBootstrapConfig(
                "n_resamples must be > 0".to_string(),
            ));
        }
    }
    if let Some(tr) = config.time_range.as_ref() {
        if tr.start_ns > tr.end_ns {
            return Err(CoreError::InvalidFilter(format!(
                "time_range start_ns ({}) > end_ns ({})",
                tr.start_ns, tr.end_ns
            )));
        }
    }
    let outputs = crate::stream::run(&config)?;
    crate::output::writer::write(output, &outputs, &config)?;
    Ok(outputs.summary)
}
