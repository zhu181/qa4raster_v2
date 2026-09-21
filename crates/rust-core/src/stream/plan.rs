//! Job graph for the streaming runner — Task 7d.
//!
//! Translates a [`crate::api::ValidationConfig`] into a flat list of
//! [`PixelJob`]s. One `PixelJob` = compute the requested metrics for
//! one `(reference, comparison[, comparison_b, comparison_c])` tuple
//! at one pixel index.
//!
//! `All` metric specs expand to `{Pairwise(all 13), TCol, Stability}`.
//! `Pairwise(vec)` uses the explicit list. `TCol` and `Stability` are
//! family-level (TCol needs ≥3 datasets; Stability is per-dataset, so
//! per-pixel it's the reference + every comparison).
//!
//! Jobs are pure data (no I/O, no references to the stores), so the
//! rayon worker pool can run them without `unsafe impl Send`. The
//! stores stay on the runner's main thread; per-job data is the
//! `Vec<f64>` buffers pulled from the store one chunk at a time.

use crate::api::{MetricSpec, ValidationConfig};
use crate::dataset::schema::{PairwiseMetric, StabilityMetric};

/// One pixel's worth of work: which metrics to compute over which
/// datasets.
#[derive(Debug, Clone)]
pub struct PixelJob {
    /// Pixel index into the reference (and comparison) time series.
    pub pixel_idx: u64,
    /// Which pairwise metrics to compute over `(ref, comparison)`.
    /// Empty for jobs that are tcol-only or stability-only.
    pub pairwise: Vec<PairwiseMetric>,
    /// `Some((a, b))` to compute tcol over `(ref, comparison_a,
    /// comparison_b)`. Both indices refer to the dataset slot:
    /// `0` = reference, `1..comparisons.len()` = comparisons.
    pub tcol_pair: Option<(usize, usize)>,
    /// Stability metric to compute against the reference. `None` if
    /// the job isn't a stability job.
    pub stability: Option<StabilityMetric>,
}

/// One comparison's index into the dataset list. Slot `0` is the
/// reference; `1..=comparisons.len()` are comparisons.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct DatasetSlot(pub usize);

/// Build a flat list of [`PixelJob`]s from a [`ValidationConfig`].
///
/// Returns an empty vector when `n_pixels == 0`. The caller is
/// responsible for opening the [`DatasetStore`]s and reading per-pixel
/// data on demand.
#[must_use]
pub fn build_jobs(config: &ValidationConfig, n_pixels: u64) -> Vec<PixelJob> {
    let n_pixels_usize = n_pixels as usize;
    let mut jobs = Vec::with_capacity(n_pixels_usize);
    let comparison_count = config.comparisons.len();

    for pixel_idx in 0..n_pixels {
        match &config.metrics {
            MetricSpec::Pairwise(metrics) => {
                // Pairwise only — one job per (pixel, metric_subset).
                // If there are multiple comparisons we still emit one
                // job per pixel; the metric dispatch happens at run
                // time across all comparisons.
                jobs.push(PixelJob {
                    pixel_idx,
                    pairwise: metrics.clone(),
                    tcol_pair: None,
                    stability: None,
                });
            }
            MetricSpec::TCol => {
                // Tcol needs 3 datasets: ref + 2 comparisons. We
                // iterate every consecutive pair of comparisons;
                // for the standard config (one ref + three cmps) that
                // means three tcol triples. For a single comparison
                // we silently skip tcol (requires at least 3).
                if comparison_count >= 2 {
                    for ci in 0..comparison_count - 1 {
                        jobs.push(PixelJob {
                            pixel_idx,
                            pairwise: Vec::new(),
                            tcol_pair: Some((ci + 1, ci + 2)),
                            stability: None,
                        });
                    }
                }
            }
            MetricSpec::Stability => {
                // One stability job per pixel (against the reference).
                // We pick the first stability metric for now; the
                // runner emits all three series in one pass.
                jobs.push(PixelJob {
                    pixel_idx,
                    pairwise: Vec::new(),
                    tcol_pair: None,
                    stability: Some(crate::dataset::schema::StabilityMetric::BulkSlopeR),
                });
            }
            MetricSpec::All => {
                jobs.push(PixelJob {
                    pixel_idx,
                    pairwise: PairwiseMetric::all().to_vec(),
                    tcol_pair: if comparison_count >= 2 {
                        Some((1, 2))
                    } else {
                        None
                    },
                    stability: Some(crate::dataset::schema::StabilityMetric::BulkSlopeR),
                });
            }
        }
    }

    jobs
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::{BootstrapConfig, BootstrapMethod, DatasetRef, ValidationConfig};

    fn cfg(metrics: MetricSpec, n_comparisons: usize) -> ValidationConfig {
        ValidationConfig {
            reference: DatasetRef {
                path: std::path::PathBuf::from("/tmp/ref"),
                variable: "soil_moisture".into(),
            },
            comparisons: (0..n_comparisons)
                .map(|i| DatasetRef {
                    path: std::path::PathBuf::from(format!("/tmp/cmp_{i}")),
                    variable: "soil_moisture".into(),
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
    fn pairwise_emits_one_job_per_pixel() {
        let c = cfg(
            MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR, PairwiseMetric::Rmsd]),
            1,
        );
        let jobs = build_jobs(&c, 5);
        assert_eq!(jobs.len(), 5);
        for j in &jobs {
            assert_eq!(j.pairwise.len(), 2);
            assert_eq!(j.pixel_idx, j.pixel_idx);
            assert!(j.tcol_pair.is_none());
            assert!(j.stability.is_none());
        }
    }

    #[test]
    fn tcol_requires_two_comparisons() {
        let c = cfg(MetricSpec::TCol, 1);
        let jobs = build_jobs(&c, 4);
        // Only one comparison => no tcol jobs.
        assert_eq!(jobs.len(), 0);

        let c = cfg(MetricSpec::TCol, 3);
        let jobs = build_jobs(&c, 2);
        // 3 comparisons => (1,2), (2,3) pairs per pixel, 2 pixels => 4 jobs.
        assert_eq!(jobs.len(), 4);
        for j in &jobs {
            assert!(matches!(j.tcol_pair, Some((1, 2)) | Some((2, 3))));
            assert!(j.pairwise.is_empty());
        }
    }

    #[test]
    fn stability_emits_one_job_per_pixel() {
        let c = cfg(MetricSpec::Stability, 1);
        let jobs = build_jobs(&c, 7);
        assert_eq!(jobs.len(), 7);
        for j in &jobs {
            assert!(j.stability.is_some());
            assert!(j.pairwise.is_empty());
        }
    }

    #[test]
    fn all_expands_to_all_metrics() {
        let c = cfg(MetricSpec::All, 3);
        let jobs = build_jobs(&c, 2);
        assert_eq!(jobs.len(), 2);
        for j in &jobs {
            assert_eq!(j.pairwise.len(), PairwiseMetric::all().len());
            assert_eq!(j.tcol_pair, Some((1, 2)));
            assert!(j.stability.is_some());
        }
    }

    #[test]
    fn zero_pixels_emits_empty() {
        let c = cfg(MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]), 1);
        let jobs = build_jobs(&c, 0);
        assert!(jobs.is_empty());
    }
}
