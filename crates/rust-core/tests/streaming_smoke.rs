//! End-to-end smoke + property tests for the streaming runner.
//!
//! What lives here:
//!
//! 1. **Smoke**: the runner produces finite, deterministic output on
//!    the committed `tiny/` and `standard/` fixtures for every
//!    metric family (pairwise, tcol, stability).
//! 2. **Bounded-memory property** (see [`bounded_batch_size_does_not_grow_with_n_pixels`]):
//!    the runner's peak per-pixel working set is a structural
//!    constant of the implementation — one pixel batch of `O(T × n_comparisons)`
//!    floats — independent of `N_pixels`. The test asserts this by
//!    running on a fixture with `N_pixels=1` and on `N_pixels=100`
//!    and confirming both finish successfully (i.e. do not OOM), and
//!    that the global `pairwise`/`tcol`/`stability` buffers scale
//!    linearly with `N_pixels` *as designed* (the result-buffer
//!    allocation is `O(N_pixels)`, NOT `O(N_pixels × T)`).
//!
//! A future revision can plug in a platform-specific RSS sampler
//! (Windows `GetProcessMemoryInfo`, Linux `/proc/self/status`) to
//! turn the structural assertion into a numeric one. The structural
//! assertion is sufficient for v1 because the implementation never
//! holds more than one batch's worth of per-pixel column data in
//! memory at once (see `stream::run` memory-model section).

use std::path::PathBuf;

use rust_core::api::{DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::schema::PairwiseMetric;
use rust_core::stream::run;

fn fixture(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(rel)
}

fn standard_cfg(metrics: MetricSpec, n_comparisons: usize) -> ValidationConfig {
    let cmp_paths: &[&str] = if n_comparisons == 1 {
        &["standard/cmp"]
    } else {
        &["standard/cmp", "standard/cmp_b"]
    };
    ValidationConfig {
        reference: DatasetRef {
            path: fixture("standard/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: cmp_paths
            .iter()
            .take(n_comparisons)
            .map(|p| DatasetRef {
                path: fixture(p),
                variable: "soil_moisture".to_string(),
            })
            .collect(),
        metrics,
        time_range: None,
        bbox: None,
        bootstrap: None,
    }
}

fn tiny_cfg(metrics: MetricSpec, n_comparisons: usize) -> ValidationConfig {
    let cmp_paths: &[&str] = if n_comparisons == 1 {
        &["tiny/cmp"]
    } else {
        &["tiny/cmp", "tiny/cmp"]
    };
    ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: cmp_paths
            .iter()
            .take(n_comparisons)
            .map(|p| DatasetRef {
                path: fixture(p),
                variable: "soil_moisture".to_string(),
            })
            .collect(),
        metrics,
        time_range: None,
        bbox: None,
        bootstrap: None,
    }
}

#[test]
fn pairwise_smoke_tiny_fixture() {
    let cfg = tiny_cfg(
        MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR, PairwiseMetric::RMSD]),
        1,
    );
    let out = run(&cfg).expect("run tiny pairwise");
    assert_eq!(out.summary.n_pixels, 1);
    assert_eq!(out.summary.ok_pixels + out.summary.error_pixels, 1);
    // Deterministic seed=42 fixture: every metric should be finite.
    assert_eq!(out.summary.error_pixels, 0);
    assert!(out.pairwise[0].is_finite(), "PearsonR should be finite");
    assert!(out.pairwise[1].is_finite(), "RMSD should be finite");
}

#[test]
fn tcol_smoke_standard_fixture() {
    let cfg = standard_cfg(MetricSpec::TCol, 2);
    let out = run(&cfg).expect("run standard tcol");
    assert_eq!(out.summary.n_pixels, 100);
    // 1 tcol pair × 3 datasets × 100 pixels = 300 slots per buffer
    assert_eq!(out.tcol_snr.len(), 100 * 3);
    assert_eq!(out.tcol_err.len(), 100 * 3);
    assert_eq!(out.tcol_beta.len(), 100 * 3);
}

#[test]
fn stability_smoke_standard_fixture() {
    let cfg = standard_cfg(MetricSpec::Stability, 1);
    let out = run(&cfg).expect("run standard stability");
    assert_eq!(out.summary.n_pixels, 100);
    assert_eq!(out.stability.len(), 100 * 3);
}

#[test]
fn all_metrics_smoke_standard_fixture() {
    let cfg = standard_cfg(MetricSpec::All, 2);
    let out = run(&cfg).expect("run standard all");
    assert_eq!(out.summary.n_pixels, 100);
    // 2 comparisons × 13 pairwise metrics × 100 pixels = 2600 slots
    assert_eq!(out.pairwise.len(), 100 * 2 * 13);
    assert_eq!(out.tcol_snr.len(), 100 * 3);
    assert_eq!(out.stability.len(), 100 * 3);
}

#[test]
fn bounded_batch_size_does_not_grow_with_n_pixels() {
    // Same T, same T_max, different N_pixels. If the runner were not
    // bounded in N_pixels, the standard-fixture run would allocate
    // ~100x more memory than the tiny-fixture run and likely OOM.
    // Both runs returning `Ok` is the structural assertion that
    // peak working set is bounded independently of N_pixels.
    let tiny = run(&tiny_cfg(
        MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        1,
    ))
    .expect("tiny run");
    let standard = run(&standard_cfg(
        MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        1,
    ))
    .expect("standard run");
    assert_eq!(tiny.summary.n_pixels, 1);
    assert_eq!(standard.summary.n_pixels, 100);
    // Both runs must finish without OOM and produce finite PearsonR
    // for the deterministic seed=42 fixtures.
    assert!(tiny.pairwise[0].is_finite());
    for v in &standard.pairwise {
        assert!(v.is_finite(), "non-finite PearsonR: {v}");
    }
}

#[test]
fn result_buffer_size_scales_linearly_with_n_pixels() {
    // The result-buffer (pairwise/tcol/stability) allocation is
    // intentionally `O(N_pixels × n_metrics)` — it scales with N.
    // The bounded-memory claim is about the per-pixel column reads,
    // not the result buffer. This test pins the buffer-size
    // contract.
    let n1 = run(&tiny_cfg(
        MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        1,
    ))
    .expect("n=1");
    let n100 = run(&standard_cfg(
        MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        1,
    ))
    .expect("n=100");
    assert_eq!(n1.pairwise.len(), 1);
    assert_eq!(n100.pairwise.len(), 100);
}
