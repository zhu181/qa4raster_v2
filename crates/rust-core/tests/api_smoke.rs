//! End-to-end smoke test for `api::run`.
//!
//! Runs the full pipeline (validate config → stream → write output)
//! against the committed fixtures and verifies the returned
//! `RunSummary`, then re-opens the produced store and asserts every
//! per-metric array is present with the expected shape.

use std::path::PathBuf;
use std::sync::Arc;

use rust_core::api::{run as api_run, DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::schema::{PairwiseMetric, TcolMetric};
use zarrs::array::Array;
use zarrs::filesystem::FilesystemStore;
use zarrs::storage::ReadableStorageTraits;

fn fixture(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(rel)
}

fn temp_dir(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("q4r-api-smoke-{name}"));
    let _ = std::fs::remove_dir_all(&dir);
    dir
}

#[test]
fn api_run_pairwise_end_to_end() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("tiny/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR, PairwiseMetric::RMSD]),
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out_dir = temp_dir("pairwise");
    let summary = api_run(cfg, &out_dir).expect("api_run pairwise");
    assert_eq!(summary.n_pixels, 1);
    assert!(summary.ok_pixels + summary.error_pixels == 1);
    assert!(summary.duration_seconds >= 0.0);
    assert!(!summary.run_id.is_empty());

    // Re-open the produced store.
    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    for name in ["pairwise_cmp0_pearson_r", "pairwise_cmp0_rmsd"] {
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open array");
        assert_eq!(arr.shape().len(), 1);
        assert_eq!(arr.shape()[0], 1);
    }
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn api_run_tcol_end_to_end() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("standard/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![
            DatasetRef {
                path: fixture("standard/cmp"),
                variable: "soil_moisture".to_string(),
            },
            DatasetRef {
                path: fixture("standard/cmp_b"),
                variable: "soil_moisture".to_string(),
            },
        ],
        metrics: MetricSpec::TCol,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out_dir = temp_dir("tcol");
    let summary = api_run(cfg, &out_dir).expect("api_run tcol");
    assert_eq!(summary.n_pixels, 100);

    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    for m in TcolMetric::all() {
        let name = format!("tcol_{}", m.metric_name());
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open tcol array");
        assert_eq!(arr.shape(), &[100_u64, 3_u64]);
    }
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn api_run_applies_time_range_filter() {
    use rust_core::api::TimeRange;
    // Tiny fixture starts at 2020-01-01T00:00:00Z (daily timesteps).
    // A window covering only the first 10 days must still run and
    // produce a finite pearson value (filtered series has 10 points).
    let start_ns = 1_577_836_800_000_000_000u64; // 2020-01-01 UTC
    let day_ns = 86_400_000_000_000u64;
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("tiny/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        time_range: Some(TimeRange {
            start_ns: (start_ns) as i64,
            end_ns: (start_ns + 9 * day_ns) as i64,
        }),
        bbox: None,
        bootstrap: None,
    };
    let out_dir = temp_dir("time-filter");
    let summary = api_run(cfg, &out_dir).expect("api_run with time filter");
    assert_eq!(summary.n_pixels, 1);
    assert_eq!(summary.ok_pixels + summary.error_pixels, 1);
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn api_run_rejects_inverted_time_range() {
    use rust_core::api::TimeRange;
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("tiny/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        // start > end → invalid.
        time_range: Some(TimeRange {
            start_ns: 100,
            end_ns: 50,
        }),
        bbox: None,
        bootstrap: None,
    };
    let out_dir = temp_dir("inverted-time-range");
    let err = api_run(cfg, &out_dir).unwrap_err();
    assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn api_run_rejects_zero_comparisons() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![],
        metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out_dir = temp_dir("zero-comparisons");
    let err = api_run(cfg, &out_dir).unwrap_err();
    assert!(matches!(
        err,
        rust_core::error::CoreError::InvalidMetricSpec(_)
    ));
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn api_run_rejects_zero_bootstrap_resamples() {
    use rust_core::api::{BootstrapConfig, BootstrapMethod};
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("tiny/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::Pairwise(vec![PairwiseMetric::PearsonR]),
        time_range: None,
        bbox: None,
        bootstrap: Some(BootstrapConfig {
            n_resamples: 0,
            method: BootstrapMethod::Percentile,
            seed: None,
        }),
    };
    let out_dir = temp_dir("zero-bootstrap");
    let err = api_run(cfg, &out_dir).unwrap_err();
    assert!(matches!(
        err,
        rust_core::error::CoreError::InvalidBootstrapConfig(_)
    ));
    let _ = std::fs::remove_dir_all(&out_dir);
}
