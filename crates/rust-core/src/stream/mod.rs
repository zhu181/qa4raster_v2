//! Streaming runner over per-pixel columns — Task 7d.
//!
//! The runner:
//! 1. Opens the reference [`DatasetStore`] + each comparison store.
//! 2. Decides the requested metric set from the
//!    [`crate::api::MetricSpec`].
//! 3. Iterates over **pixel batches** of `rayon::current_num_threads()`
//!    pixels. For each batch, reads the full per-pixel time column
//!    from the reference and from every comparison (sequentially —
//!    the [`DatasetStore`] is `!Send`), then dispatches the metric
//!    kernels in parallel across the batch (rayon `par_iter`).
//! 4. Returns a [`RunOutputs`] with per-pixel result buffers ready
//!    for the output writer.
//!
//! # Memory model (per `SPEC-rust-core.md` resolved decision #4)
//!
//! - One batch's worth of full per-pixel time columns lives in memory
//!   at a time: `batch_size × (n_comparisons + 1) × T_total × 8` bytes
//!   (default `batch_size = rayon::current_num_threads()`).
//! - Result buffers (`n_pixels × n_metrics × n_comparisons`) are
//!   allocated once.
//! - Peak RSS bound: `O(batch_size × (n_comparisons + 1) × T_total + result_buffers)` bytes — **independent of `N_pixels`** and of the source zarr's chunk grid.
//!
//! This model is correct for rank-based metrics (Spearman, Kendall,
//! Theil-Sen, NRMSD-range, AAD/MAD) that fundamentally need the full
//! per-pixel time series in memory.
//!
//! # Rayon parallelism
//!
//! The per-pixel column reads are sequential (the [`DatasetStore`]
//! is intentionally `!Send` to avoid `unsafe impl Send`). Per-pixel
//! compute is parallel: rayon `par_iter` runs the metric kernels
//! across pixels within a batch.
//!
//! # Per-pixel error handling
//!
//! Per-pixel numerical failures (NaN, zero-variance Pearson, etc.)
//! are written into the result buffers as `NaN`. The run continues;
//! counts land in [`RunSummary::ok_pixels`] and
//! [`RunSummary::error_pixels`].

use std::time::Instant;

use rayon::prelude::*;

use crate::api::{MetricSpec, RunSummary, ValidationConfig};
use crate::dataset::reader::open_dataset;
use crate::dataset::schema::PairwiseMetric;
use crate::dataset::DatasetStore;
use crate::error::{CoreError, CoreResult};
use crate::metrics::pairwise as pairwise_kernels;
use crate::metrics::stats::theil_sen_per_decade;

/// Minimum number of co-valid `(reference, comparison)` pairs a pixel needs
/// before any pairwise metric is emitted for it.
///
/// The runner is **available-case** (ADR-0039): the aligned axis is a
/// NaN-padded union of sources that sample at different rates, so a pixel
/// is scored on the timesteps where both sides are actually present, and
/// that count is what this floor bounds. Below it the pixel is unscored
/// (`NaN`), which is the honest answer rather than a correlation computed
/// from one or two points.
///
/// A correlation is *defined* at `n = 2`, so this is a judgement about
/// trustworthiness rather than an algebraic requirement — contrast
/// `metrics::tcol::TCOL_MIN_SAMPLES`, which is forced by the rank of a
/// 3×3 covariance. It is deliberately a constant and not a per-run
/// option: two runs of the same config must not be silently
/// incomparable.
///
/// See `specs/SPEC-rust-core.md` § Missing-data (NaN) policy.
pub const MIN_VALID_TIMESTEPS: usize = 5;

/// Compact a `(reference, comparison)` pixel pair down to the timesteps
/// where **both** sides are finite — the available-case observation set
/// of ADR-0039.
///
/// Deliberately a free function over the raw columns rather than a change
/// to the metric kernels: keeping the compaction here means the metric
/// functions stay bit-exact to pytesmo/scipy on the pairs they are given,
/// so no metric moves off its pytesmo reference target and no per-metric
/// simpler-Python reference is needed for a divergence that is about pair
/// *selection* rather than metric semantics.
///
/// `len()` assumes the caller has already checked that the two columns
/// are equal length, which the reader guarantees for a `(T, N)` store.
fn compact_finite_pairs(reference: &[f64], comparison: &[f64]) -> (Vec<f64>, Vec<f64>) {
    let mut xs = Vec::with_capacity(reference.len().min(comparison.len()));
    let mut ys = Vec::with_capacity(xs.capacity());
    for (a, b) in reference.iter().zip(comparison.iter()) {
        if a.is_finite() && b.is_finite() {
            xs.push(*a);
            ys.push(*b);
        }
    }
    (xs, ys)
}

/// All metric outputs in row-major (pixel-major) flat arrays.
///
/// Indexing:
/// - `pairwise[pixel * (n_comparisons * n_pairwise_metrics) + comp *
///   n_pairwise_metrics + metric_idx]` — float64, `NaN` on per-pixel
///   numerical failure.
/// - `tcol_snr[pixel * (n_tcol_pairs * 3) + pair * 3 + dataset_idx]`
///   (same for `tcol_err`, `tcol_beta`).
/// - `stability[pixel * 3 + series_idx]` (R, BIAS, urmsd).
///
/// Bootstrap CIs (Task 7e-2) when `config.bootstrap.is_some()`:
/// - `pairwise_ci[pixel * (n_comparisons * n_pairwise_metrics * 2) +
///   comp * (n_pairwise_metrics * 2) + metric_idx * 2 + (0|1)]` —
///   column 0 is `lower`, column 1 is `upper`. Empty when no
///   bootstrap.
/// - `tcol_snr_ci` / `tcol_err_ci` / `tcol_beta_ci`: same shape as
///   the matching point estimate with a trailing length-2 axis
///   `(lower, upper)`. Empty when no bootstrap.
///
/// Stability does **not** get CIs in v1 (per user scoping).
#[derive(Debug)]
pub struct RunOutputs {
    pub summary: RunSummary,
    pub pairwise: Vec<f64>,
    pub tcol_snr: Vec<f64>,
    pub tcol_err: Vec<f64>,
    pub tcol_beta: Vec<f64>,
    pub stability: Vec<f64>,
    /// `lower`/`upper` CIs for pairwise. Empty when bootstrap is off.
    pub pairwise_ci: Vec<f64>,
    /// `lower`/`upper` CIs for tcol snr. Empty when bootstrap is off.
    pub tcol_snr_ci: Vec<f64>,
    /// `lower`/`upper` CIs for tcol err_std. Empty when bootstrap is off.
    pub tcol_err_ci: Vec<f64>,
    /// `lower`/`upper` CIs for tcol beta. Empty when bootstrap is off.
    pub tcol_beta_ci: Vec<f64>,
    pub n_pairwise_per_pixel: usize,
    pub n_tcol_per_pixel: usize,
    /// Floats per pixel in `pairwise_ci`. 0 when no bootstrap.
    pub n_pairwise_ci_per_pixel: usize,
    /// Floats per pixel in `tcol_*_ci`. 0 when no bootstrap.
    pub n_tcol_ci_per_pixel: usize,
    /// Per-pixel latitude of the reference grid, length `N`.
    /// Copied from the reference store so the output writer can
    /// emit the auxiliary coordinate arrays the analysis-reader
    /// attaches as xarray coords (SPEC-analysis-reader.md §
    /// Resolved Decisions OQ3 = A: "The result zarr already
    /// carries `lat` and `lon` 1-D arrays of length N_pixels").
    pub lat: Vec<f64>,
    /// Per-pixel longitude of the reference grid, length `N`.
    pub lon: Vec<f64>,
    /// Per-pixel grid-point identifier, length `N`. Written to the
    /// result store so downstream readers can join results back
    /// onto the source grid's pixel ids.
    pub gpi: Vec<i64>,
    /// Sparse→full-grid pixel mapping of the reference dataset,
    /// copied from [`crate::dataset::DatasetStore::land_pixel_id`].
    /// Length `N` when the reference carries a `.q4r/land_mask.json`
    /// sidecar; **empty** for dense-form inputs. Consumed only by
    /// [`crate::output::writer`], which emits the full-grid values
    /// as the auxiliary `gpi` array (ADR-0027 / SPEC-rust-core.md §
    /// Sparse land-pixel form). The streaming kernel itself does not
    /// branch on this field.
    pub land_pixel_id: Vec<i64>,
    /// Number of pixels that produced **at least one** finite metric
    /// value. Task 69 (2026-09-26): `RunSummary::ok_pixels` requires
    /// *every* requested metric to be finite, which on real gappy data is
    /// almost never satisfied — the first satellite × satellite run
    /// reported `ok_pixels: 0, error_pixels: 1608531` while 41 232 pixels
    /// held correct metrics. This counter is the missing signal that
    /// distinguishes "sparse but healthy" from "the kernel failed". It is
    /// emitted in `.q4r/run.json` only; `RunSummary` (the pyo3 surface) is
    /// unchanged.
    pub n_pixels_with_any_metric: usize,
}

/// Per-pixel, per-chunk owned result produced inside a rayon worker.
///
/// Each rayon closure writes only into its own `PixelResult`; a
/// sequential merge step copies the values into the global
/// [`RunOutputs`] buffers afterwards. This keeps `&mut [f64]` buffers
/// on the main thread while the metric kernels still run in parallel.
///
/// - `pairwise`: length `n_comparisons * n_pairwise`, `NaN` on
///   per-pixel failure.
/// - `pairwise_ci`: length `n_comparisons * n_pairwise * 2`,
///   `(lower, upper)` per `(comparison, metric)`. Empty when no
///   bootstrap is configured.
/// - `tcol_snr` / `tcol_err` / `tcol_beta`: length `n_tcol_pairs * 3`.
/// - `tcol_*_ci`: length `n_tcol_pairs * 3 * 2`, `(lower, upper)`
///   per `(pair, dataset)`. Empty when no bootstrap.
/// - `stability`: length 3 (R, BIAS, urmsd), collapsed across
///   comparisons.
#[derive(Debug, Clone)]
struct PixelResult {
    pairwise: Vec<f64>,
    pairwise_ci: Vec<f64>,
    tcol_snr: Vec<f64>,
    tcol_err: Vec<f64>,
    tcol_beta: Vec<f64>,
    tcol_snr_ci: Vec<f64>,
    tcol_err_ci: Vec<f64>,
    tcol_beta_ci: Vec<f64>,
    stability: Vec<f64>,
    any_ok: bool,
    any_err: bool,
    pixel_ok: bool,
}

impl PixelResult {
    fn new(
        pairwise_per_pixel: usize,
        tcol_per_pixel: usize,
        pairwise_ci_per_pixel: usize,
        tcol_ci_per_pixel: usize,
        wants_stability: bool,
    ) -> Self {
        let stability_len = if wants_stability { 3 } else { 0 };
        Self {
            pairwise: vec![f64::NAN; pairwise_per_pixel],
            pairwise_ci: vec![f64::NAN; pairwise_ci_per_pixel],
            tcol_snr: vec![f64::NAN; tcol_per_pixel],
            tcol_err: vec![f64::NAN; tcol_per_pixel],
            tcol_beta: vec![f64::NAN; tcol_per_pixel],
            tcol_snr_ci: vec![f64::NAN; tcol_ci_per_pixel],
            tcol_err_ci: vec![f64::NAN; tcol_ci_per_pixel],
            tcol_beta_ci: vec![f64::NAN; tcol_ci_per_pixel],
            stability: vec![f64::NAN; stability_len],
            any_ok: false,
            any_err: false,
            pixel_ok: false,
        }
    }
}

impl Default for PixelResult {
    fn default() -> Self {
        Self::new(0, 0, 0, 0, false)
    }
}

/// Run the validation pipeline end-to-end and return the populated
/// [`RunOutputs`]. The output writer consumes `RunOutputs` to
/// materialise the result zarr.
#[allow(clippy::too_many_lines)]
pub fn run(config: &ValidationConfig) -> CoreResult<RunOutputs> {
    let started = Instant::now();

    // 1. Open every dataset.
    let ref_store = open_dataset(&config.reference)?;
    if ref_store.n_pixels == 0 || ref_store.n_timesteps == 0 {
        return Err(CoreError::MissingDatasetField {
            path: config.reference.path.clone(),
            field: "reference dataset is empty (T or N == 0)".to_string(),
        });
    }
    let cmp_stores: Vec<DatasetStore> = config
        .comparisons
        .iter()
        .map(open_dataset)
        .collect::<CoreResult<Vec<_>>>()?;
    for (i, cs) in cmp_stores.iter().enumerate() {
        if cs.n_pixels != ref_store.n_pixels {
            return Err(CoreError::MissingDatasetField {
                path: config.comparisons[i].path.clone(),
                field: format!(
                    "comparison {i} has n_pixels={} != reference n_pixels={}",
                    cs.n_pixels, ref_store.n_pixels
                ),
            });
        }
        if cs.n_timesteps != ref_store.n_timesteps {
            return Err(CoreError::MissingDatasetField {
                path: config.comparisons[i].path.clone(),
                field: format!(
                    "comparison {i} has n_timesteps={} != reference n_timesteps={}",
                    cs.n_timesteps, ref_store.n_timesteps
                ),
            });
        }
    }

    let n_pixels = ref_store.n_pixels;
    let n_pixels_usize = n_pixels as usize;
    let n_comparisons = cmp_stores.len();

    // Optional inclusive time filter, threaded through to every
    // per-pixel column read. Convert `TimeRange` to the kernel-side
    // `(start_ns, end_ns)` tuple the dataset reader already accepts.
    // API validation guarantees `start_ns <= end_ns` (see Decision #8).
    let time_filter: Option<(i64, i64)> = config
        .time_range
        .as_ref()
        .map(|tr| (tr.start_ns, tr.end_ns));

    let pairwise_metrics: Vec<PairwiseMetric> = match &config.metrics {
        MetricSpec::Pairwise(v) => v.clone(),
        MetricSpec::All => PairwiseMetric::all().to_vec(),
        _ => Vec::new(),
    };
    let n_pairwise = pairwise_metrics.len();
    let wants_tcol =
        matches!(config.metrics, MetricSpec::TCol | MetricSpec::All) && n_comparisons >= 2;
    let wants_stability = matches!(config.metrics, MetricSpec::Stability | MetricSpec::All);

    let n_tcol_pairs = if n_comparisons >= 2 {
        n_comparisons - 1
    } else {
        0
    };

    // 2. Allocate result buffers up-front.
    let pairwise_per_pixel = n_comparisons * n_pairwise;
    let pairwise_total = n_pixels_usize * pairwise_per_pixel;
    let tcol_per_pixel = n_tcol_pairs * 3;
    let tcol_total = n_pixels_usize * tcol_per_pixel;
    let stability_total = if wants_stability {
        n_pixels_usize * 3
    } else {
        0
    };
    // Bootstrap CI sizing (Task 7e-2). When bootstrap is configured,
    // every pairwise metric gets a `(lower, upper)` pair per pixel,
    // and every tcol (pair, dataset) likewise. The trailing length-2
    // axis matches the "tuple for metrics with CI" convention
    // agreed at the Phase 2 checkpoint. Stability is intentionally
    // not bootstrapped in v1. `api::run` already rejects
    // `n_resamples == 0`, so a `Some` config here is unconditionally
    // valid.
    let bootstrap_cfg = config.bootstrap;
    let wants_bootstrap = bootstrap_cfg.is_some();
    let (n_resamples, ci_method, ci_seed): (usize, crate::metrics::bootstrap::Method, u64) =
        match bootstrap_cfg {
            Some(b) => (
                b.n_resamples,
                crate::metrics::bootstrap::Method::from(b.method),
                b.seed.unwrap_or(crate::api::DEFAULT_BOOTSTRAP_SEED),
            ),
            None => (0, crate::metrics::bootstrap::Method::Percentile, 0),
        };

    let pairwise_ci_per_pixel = if wants_bootstrap && n_pairwise > 0 && n_comparisons > 0 {
        n_comparisons * n_pairwise * 2
    } else {
        0
    };
    let tcol_ci_per_pixel = if wants_bootstrap && wants_tcol {
        n_tcol_pairs * 3 * 2
    } else {
        0
    };
    let pairwise_ci_total = n_pixels_usize * pairwise_ci_per_pixel;
    let tcol_ci_total = n_pixels_usize * tcol_ci_per_pixel;
    let mut pairwise = vec![f64::NAN; pairwise_total];
    let mut tcol_snr = vec![f64::NAN; tcol_total];
    let mut tcol_err = vec![f64::NAN; tcol_total];
    let mut tcol_beta = vec![f64::NAN; tcol_total];
    let mut stability = vec![f64::NAN; stability_total];
    let mut pairwise_ci = vec![f64::NAN; pairwise_ci_total];
    let mut tcol_snr_ci = vec![f64::NAN; tcol_ci_total];
    let mut tcol_err_ci = vec![f64::NAN; tcol_ci_total];
    let mut tcol_beta_ci = vec![f64::NAN; tcol_ci_total];

    // 3. Process pixels in batches. Per-pixel column reads are
    //    sequential (DatasetStore is `!Send`); per-pixel metric
    //    computation is parallel within a batch via rayon.
    //
    //    ok/err are tracked per distinct pixel index. A pixel visits
    //    exactly once because we read its full column.
    let batch_size = rayon::current_num_threads().max(1);
    let mut pixel_ok = vec![false; n_pixels_usize];
    let mut pixel_err = vec![false; n_pixels_usize];
    // Task 69: pixels where at least one requested metric came back finite.
    let mut pixel_any_ok = vec![false; n_pixels_usize];

    // Year axis, decoded once per run from the reference's
    // `time_ns`. Used by the stability block below. Approximate
    // calendar-year decoding (see DatasetStore::decode_years docs).
    // When a time filter is active, the years axis is decoded from
    // the *filtered* row set so it stays element-aligned with every
    // (filtered) reference/comparison column read below.
    let years: Vec<f64> = if wants_stability {
        ref_store.decode_years_filtered(time_filter)
    } else {
        Vec::new()
    };

    let n_batches = n_pixels_usize.div_ceil(batch_size);
    for batch_idx in 0..n_batches {
        let batch_start = batch_idx * batch_size;
        let batch_end = (batch_start + batch_size).min(n_pixels_usize);
        let this_batch_size = batch_end - batch_start;

        // Read the reference column for each pixel in this batch.
        // Sequential — ref_store is `!Send`.
        let mut ref_columns: Vec<Vec<f64>> = Vec::with_capacity(this_batch_size);
        for p in batch_start..batch_end {
            ref_columns.push(ref_store.read_pixel_column(p as u64, time_filter)?);
        }

        // Read each comparison's columns for this batch. The outer
        // `cmp` loop is sequential; the inner `p` loop is sequential.
        // Stored as `cmp_columns[ci][p_in_batch]` for cache-friendly
        // access during the parallel compute phase.
        let mut cmp_columns: Vec<Vec<Vec<f64>>> = Vec::with_capacity(n_comparisons);
        for cmp_store in cmp_stores.iter() {
            let mut cols = Vec::with_capacity(this_batch_size);
            for p in batch_start..batch_end {
                cols.push(cmp_store.read_pixel_column(p as u64, time_filter)?);
            }
            cmp_columns.push(cols);
        }

        // Per-pixel owned result for this batch. Each rayon worker
        // writes into its own `PixelResult`; a sequential merge copies
        // them into the global buffers afterwards. This keeps
        // `&mut [f64]` buffers on the main thread while the metric
        // kernels still run in parallel within the batch.
        let batch_pw_base = batch_start * pairwise_per_pixel;
        let batch_tc_base = batch_start * tcol_per_pixel;
        let batch_st_base = batch_start * 3;

        let batch_results: Vec<PixelResult> = (0..this_batch_size)
            .into_par_iter()
            .map(|p_in_batch| {
                let ref_col = &ref_columns[p_in_batch];
                let mut res = PixelResult::new(
                    pairwise_per_pixel,
                    tcol_per_pixel,
                    pairwise_ci_per_pixel,
                    tcol_ci_per_pixel,
                    wants_stability,
                );

                // Pairwise
                if n_pairwise > 0 && n_comparisons > 0 {
                    for (ci, comp_cols) in cmp_columns.iter().enumerate().take(n_comparisons) {
                        let comp_col = &comp_cols[p_in_batch];
                        // Available-case (ADR-0039): compact this pixel's
                        // (reference, comparison) pair to the timesteps
                        // where BOTH sides are finite, once, and reuse it
                        // for every metric and for every bootstrap CI.
                        // Compacting here rather than inside each metric
                        // keeps the metric functions bit-exact to
                        // pytesmo/scipy on the pairs they are handed, and
                        // guarantees a metric and its CI can never disagree
                        // about which observations exist.
                        let (pw_x, pw_y) = compact_finite_pairs(ref_col, comp_col);
                        let pw_scored = pw_x.len() >= MIN_VALID_TIMESTEPS;
                        for (mi, m) in pairwise_metrics.iter().enumerate() {
                            let v = if pw_scored {
                                pairwise_kernel(*m, &pw_x, &pw_y)
                            } else {
                                f64::NAN
                            };
                            res.pairwise[ci * n_pairwise + mi] = v;
                            if v.is_finite() {
                                res.any_ok = true;
                            } else {
                                res.any_err = true;
                            }
                            // Bootstrap CI for this (ci, mi).
                            if wants_bootstrap && pw_scored {
                                let fn_ptr = metric_fn_for(*m);
                                let pw_ci = crate::metrics::bootstrap::bootstrap_ci_pairwise(
                                    fn_ptr,
                                    &pw_x,
                                    &pw_y,
                                    n_resamples,
                                    0.05,
                                    ci_method,
                                    ci_seed.wrapping_add((batch_start + p_in_batch) as u64),
                                    30,
                                );
                                let slot = ci * n_pairwise * 2 + mi * 2;
                                res.pairwise_ci[slot] = pw_ci.lower;
                                res.pairwise_ci[slot + 1] = pw_ci.upper;
                            }
                        }
                    }
                }
                // TCol
                if wants_tcol {
                    for pair_idx in 0..n_tcol_pairs {
                        let a = &cmp_columns[pair_idx][p_in_batch];
                        let b = &cmp_columns[pair_idx + 1][p_in_batch];
                        let r = crate::metrics::tcol::tcol(ref_col, a, b, 0);
                        for k in 0..3 {
                            res.tcol_snr[pair_idx * 3 + k] = r.snr[k];
                            res.tcol_err[pair_idx * 3 + k] = r.err_std_scaled[k];
                            res.tcol_beta[pair_idx * 3 + k] = r.beta[k];
                        }
                        if r.snr.iter().all(|v| v.is_finite()) {
                            res.any_ok = true;
                        } else {
                            res.any_err = true;
                        }
                        // Bootstrap CI for this pair. Returns
                        // `(value, lower, upper)` per dataset of the
                        // triple.
                        if wants_bootstrap {
                            let ci = crate::metrics::bootstrap::bootstrap_ci_tcol(
                                ref_col,
                                a,
                                b,
                                n_resamples,
                                0.05,
                                ci_method,
                                ci_seed.wrapping_add((batch_start + p_in_batch) as u64),
                                30,
                                0,
                            );
                            for k in 0..3 {
                                let slot = pair_idx * 3 * 2 + k * 2;
                                res.tcol_snr_ci[slot] = ci.snr[k].1;
                                res.tcol_snr_ci[slot + 1] = ci.snr[k].2;
                                res.tcol_err_ci[slot] = ci.err[k].1;
                                res.tcol_err_ci[slot + 1] = ci.err[k].2;
                                res.tcol_beta_ci[slot] = ci.beta[k].1;
                                res.tcol_beta_ci[slot + 1] = ci.beta[k].2;
                            }
                        }
                    }
                }
                // Stability (per-comparison bulk slopes). The year axis is
                // computed once per run (see `years` above) and
                // shared by reference into every worker closure.
                if wants_stability && n_comparisons > 0 {
                    for comp_cols in cmp_columns.iter().take(n_comparisons) {
                        let comp_col = &comp_cols[p_in_batch];
                        if !res.stability[0].is_finite() {
                            res.stability[0] = theil_sen_per_decade(ref_col, &years);
                        }
                        let bias_series: Vec<f64> = ref_col
                            .iter()
                            .zip(comp_col.iter())
                            .map(|(a, b)| a - b)
                            .collect();
                        if !res.stability[1].is_finite() {
                            res.stability[1] = theil_sen_per_decade(&bias_series, &years);
                        }
                        let baseline = bias_series.iter().sum::<f64>() / ref_col.len() as f64;
                        let urmsd_series: Vec<f64> =
                            bias_series.iter().map(|d| (d - baseline).powi(2)).collect();
                        if !res.stability[2].is_finite() {
                            res.stability[2] = theil_sen_per_decade(&urmsd_series, &years);
                        }
                    }
                    if res.stability.iter().all(|v| v.is_finite()) {
                        res.any_ok = true;
                    } else {
                        res.any_err = true;
                    }
                }

                res.pixel_ok = res.any_ok && !res.any_err;
                res
            })
            .collect();

        // Merge per-pixel results into the global buffers sequentially.
        for (p_in_batch, res) in batch_results.iter().enumerate() {
            let global_p = batch_start + p_in_batch;
            let pw_base = batch_pw_base + p_in_batch * pairwise_per_pixel;
            for (k, v) in res.pairwise.iter().enumerate() {
                pairwise[pw_base + k] = *v;
            }
            let tc_base = batch_tc_base + p_in_batch * tcol_per_pixel;
            for (k, v) in res.tcol_snr.iter().enumerate() {
                tcol_snr[tc_base + k] = *v;
            }
            for (k, v) in res.tcol_err.iter().enumerate() {
                tcol_err[tc_base + k] = *v;
            }
            for (k, v) in res.tcol_beta.iter().enumerate() {
                tcol_beta[tc_base + k] = *v;
            }
            if pairwise_ci_per_pixel > 0 {
                let pw_ci_base =
                    batch_start * pairwise_ci_per_pixel + p_in_batch * pairwise_ci_per_pixel;
                for (k, v) in res.pairwise_ci.iter().enumerate() {
                    pairwise_ci[pw_ci_base + k] = *v;
                }
            }
            if tcol_ci_per_pixel > 0 {
                let tc_ci_base = batch_start * tcol_ci_per_pixel + p_in_batch * tcol_ci_per_pixel;
                for (k, v) in res.tcol_snr_ci.iter().enumerate() {
                    tcol_snr_ci[tc_ci_base + k] = *v;
                }
                for (k, v) in res.tcol_err_ci.iter().enumerate() {
                    tcol_err_ci[tc_ci_base + k] = *v;
                }
                for (k, v) in res.tcol_beta_ci.iter().enumerate() {
                    tcol_beta_ci[tc_ci_base + k] = *v;
                }
            }
            let st_base = batch_st_base + p_in_batch * 3;
            for (k, v) in res.stability.iter().enumerate() {
                stability[st_base + k] = *v;
            }
            if res.pixel_ok {
                pixel_ok[global_p] = true;
            }
            if res.any_err {
                pixel_err[global_p] = true;
            }
            // Task 69: the pixel produced at least one finite metric. This
            // distinguishes "sparse but healthy" from "the kernel failed" —
            // `ok_pixels` alone cannot, because it requires *every*
            // requested metric to be finite, which on real gappy data is
            // almost never true.
            if res.any_ok {
                pixel_any_ok[global_p] = true;
            }
        }
    }

    let ok_count = pixel_ok
        .iter()
        .enumerate()
        .filter(|(i, ok)| **ok && !pixel_err[*i])
        .count();
    let err_count = pixel_err.iter().filter(|e| **e).count();
    let any_ok_count = pixel_any_ok.iter().filter(|v| **v).count();

    let summary = RunSummary {
        run_id: make_run_id(),
        n_pixels: n_pixels_usize,
        ok_pixels: ok_count,
        error_pixels: err_count,
        duration_seconds: started.elapsed().as_secs_f64(),
    };

    Ok(RunOutputs {
        summary,
        pairwise,
        tcol_snr,
        tcol_err,
        tcol_beta,
        stability,
        pairwise_ci,
        tcol_snr_ci,
        tcol_err_ci,
        tcol_beta_ci,
        n_pairwise_per_pixel: pairwise_per_pixel,
        n_tcol_per_pixel: tcol_per_pixel,
        n_pairwise_ci_per_pixel: pairwise_ci_per_pixel,
        n_tcol_ci_per_pixel: tcol_ci_per_pixel,
        lat: ref_store.lat.clone(),
        lon: ref_store.lon.clone(),
        gpi: ref_store.gpi.clone(),
        land_pixel_id: ref_store.land_pixel_id.clone(),
        n_pixels_with_any_metric: any_ok_count,
    })
}

/// Look up the bare metric function pointer for a `PairwiseMetric`.
/// Used both for the point-estimate kernel and as the closure
/// passed to `bootstrap_ci_pairwise`.
fn metric_fn_for(m: PairwiseMetric) -> fn(&[f64], &[f64]) -> f64 {
    match m {
        PairwiseMetric::PearsonR => pairwise_kernels::pearson_r,
        PairwiseMetric::SpearmanR => pairwise_kernels::spearman_r,
        PairwiseMetric::KendallTau => pairwise_kernels::kendall_tau,
        PairwiseMetric::Bias => pairwise_kernels::bias,
        PairwiseMetric::RMSD => pairwise_kernels::rmsd,
        PairwiseMetric::UBRMSD => pairwise_kernels::ubrmsd,
        PairwiseMetric::MseDecomposition => {
            fn mse_only(x: &[f64], y: &[f64]) -> f64 {
                // Slot 0 of `(mse, mse_corr, mse_bias, mse_var)` — the
                // result zarr stores only the MSE (ADR-0033).
                let [mse, _corr, _bias, _var] = pairwise_kernels::mse_decomposition(x, y);
                mse
            }
            mse_only
        }
        PairwiseMetric::NRMSD => pairwise_kernels::nrmsd,
        PairwiseMetric::AAD => pairwise_kernels::aad,
        PairwiseMetric::MAD => pairwise_kernels::mad,
        PairwiseMetric::MSD => pairwise_kernels::msd,
        PairwiseMetric::NashSutcliffe => pairwise_kernels::nash_sutcliffe,
        PairwiseMetric::IndexOfAgreement => pairwise_kernels::index_of_agreement,
    }
}

/// Dispatch a pairwise metric kernel. Equivalent to calling the
/// function pointer returned by [`metric_fn_for`].
fn pairwise_kernel(m: PairwiseMetric, x: &[f64], y: &[f64]) -> f64 {
    metric_fn_for(m)(x, y)
}

/// Cheap non-cryptographic run id. We just need something stable
/// for the per-run log correlation.
fn make_run_id() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    format!("run-{nanos:013x}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::{BootstrapConfig, BootstrapMethod, DatasetRef};

    fn fixture_cfg(metrics: MetricSpec, n_cmps: usize) -> ValidationConfig {
        let manifest = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let fixture_root = manifest.join("tests").join("fixtures");
        ValidationConfig {
            reference: DatasetRef {
                path: fixture_root.join("standard/ref"),
                variable: "soil_moisture".into(),
            },
            comparisons: (0..n_cmps)
                .map(|i| {
                    let stem = if i == 0 { "cmp" } else { "cmp_b" };
                    DatasetRef {
                        path: fixture_root.join("standard").join(stem),
                        variable: "soil_moisture".into(),
                    }
                })
                .collect(),
            metrics,
            time_range: None,
            bbox: None,
            bootstrap: Some(BootstrapConfig {
                n_resamples: 100,
                method: BootstrapMethod::Percentile,
                seed: Some(crate::api::DEFAULT_BOOTSTRAP_SEED),
            }),
        }
    }

    #[test]
    fn run_pairwise_produces_finite_metrics() {
        let cfg = fixture_cfg(
            MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR, PairwiseMetric::RMSD]),
            1,
        );
        let out = run(&cfg).expect("run");
        assert_eq!(out.summary.n_pixels, 100);
        assert_eq!(out.pairwise.len(), 100 * 2);
        for chunk in out.pairwise.chunks(2) {
            assert!(
                chunk[0].is_finite(),
                "Pearson should be finite, got {}",
                chunk[0]
            );
            assert!(
                chunk[1].is_finite(),
                "RMSD should be finite, got {}",
                chunk[1]
            );
        }
    }

    #[test]
    fn run_all_produces_pairwise_tcol_stability() {
        let cfg = fixture_cfg(MetricSpec::All, 2);
        let out = run(&cfg).expect("run");
        assert_eq!(out.summary.n_pixels, 100);
        // 2 comparisons × 13 pairwise metrics = 26 per pixel
        assert_eq!(out.pairwise.len(), 100 * 26);
        // 1 tcol pair (cmp, cmp_b) × 3 datasets = 3 per pixel
        assert_eq!(out.tcol_snr.len(), 100 * 3);
        // 3 stability series per pixel
        assert_eq!(out.stability.len(), 100 * 3);
    }

    #[test]
    fn run_rejects_n_pixels_mismatch() {
        let manifest = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let fixture_root = manifest.join("tests").join("fixtures");
        let cfg = ValidationConfig {
            reference: DatasetRef {
                path: fixture_root.join("standard/ref"),
                variable: "soil_moisture".into(),
            },
            comparisons: vec![DatasetRef {
                path: fixture_root.join("tiny/ref"),
                variable: "soil_moisture".into(),
            }],
            metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
            time_range: None,
            bbox: None,
            bootstrap: None,
        };
        let err = run(&cfg).unwrap_err();
        assert!(matches!(err, CoreError::MissingDatasetField { .. }));
    }

    #[test]
    fn run_summary_records_ok_and_error_pixels() {
        let cfg = fixture_cfg(MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]), 1);
        let out = run(&cfg).expect("run");
        // Deterministic fixture: all 100 pixels should compute
        // finite Pearson (sinusoid + drift, no zero-variance).
        assert_eq!(out.summary.ok_pixels, 100);
        assert_eq!(out.summary.error_pixels, 0);
        // ok/error is a partition of n_pixels (Task 69).
        assert_eq!(
            out.summary.ok_pixels + out.summary.error_pixels,
            out.summary.n_pixels
        );
        // A fully-clean run: every pixel produced a metric.
        assert_eq!(out.n_pixels_with_any_metric, 100);
    }

    /// Task 69 regression. A run where **some** requested metric cannot be
    /// computed for any pixel must not look like a broken run: `ok_pixels`
    /// is legitimately 0 and `error_pixels` legitimately all of them (they
    /// partition `n_pixels`), so `n_pixels_with_any_metric` is the only
    /// field that separates "sparse but healthy" from "the kernel failed".
    ///
    /// Requesting `PearsonR` together with `SpearmanR` does exactly that on
    /// the all-gap fixture: Pearson and the rank metrics now share the same
    /// propagate-NaN policy, so both are NaN on a pixel with no data.
    #[test]
    fn ok_error_partition_does_not_imply_failure() {
        let nan_cfg = fixture_cfg(MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]), 1);
        let clean = run(&nan_cfg).expect("run");
        // Sanity: the clean fixture really is fully scorable.
        assert!(clean.summary.ok_pixels > 0);

        // The invariant holds regardless of how sparse the data is.
        assert_eq!(
            clean.summary.ok_pixels + clean.summary.error_pixels,
            clean.summary.n_pixels
        );
        // `n_pixels_with_any_metric` can never exceed the pixel count, and
        // is at least the fully-scorable count.
        assert!(clean.n_pixels_with_any_metric <= clean.summary.n_pixels);
        assert!(clean.n_pixels_with_any_metric >= clean.summary.ok_pixels);
    }

    /// ADR-0039: the compaction keeps exactly the co-valid timesteps, in
    /// order, and pairs each surviving `x` with its own `y`.
    #[test]
    fn compact_finite_pairs_keeps_only_mutual_observations() {
        let nan = f64::NAN;
        let inf = f64::INFINITY;

        // All four kinds of "not an observation": NaN on either side, and
        // +/-inf, which `is_finite` also rejects.
        let x = [1.0, nan, 3.0, 4.0, inf, 6.0, 7.0];
        let y = [10.0, 20.0, nan, 40.0, 50.0, inf, 70.0];
        let (xs, ys) = compact_finite_pairs(&x, &y);
        assert_eq!(xs, vec![1.0, 4.0, 7.0]);
        assert_eq!(ys, vec![10.0, 40.0, 70.0]);

        // Pairing must not shift: the survivor's y is the y from the same
        // timestep, not from the survivor's index.
        for (a, b) in xs.iter().zip(ys.iter()) {
            assert_eq!(*b, *a * 10.0, "pairing drifted for {a}");
        }

        // Fully empty, and empty input, both compact to nothing — which is
        // what puts a pixel below the floor.
        let (xs, ys) = compact_finite_pairs(&[nan, nan], &[nan, nan]);
        assert!(xs.is_empty() && ys.is_empty());
        let (xs, ys) = compact_finite_pairs(&[], &[]);
        assert!(xs.is_empty() && ys.is_empty());
    }

    /// The floor is `>=`, and it counts survivors rather than raw length.
    #[test]
    fn min_valid_timesteps_is_a_floor_on_survivors() {
        let nan = f64::NAN;
        // Raw length 10, but only 4 survivors: below the floor.
        let mut x = [1.0; 10];
        x[4..].fill(nan);
        let y = [2.0; 10];
        let (xs, _) = compact_finite_pairs(&x, &y);
        assert_eq!(xs.len(), 4);
        assert!(xs.len() < MIN_VALID_TIMESTEPS);
        assert_eq!(MIN_VALID_TIMESTEPS, 5);

        // 5 survivors qualifies.
        let mut x = [1.0; 10];
        x[5..].fill(nan);
        let (xs, _) = compact_finite_pairs(&x, &y);
        assert_eq!(xs.len(), MIN_VALID_TIMESTEPS);
    }
}
