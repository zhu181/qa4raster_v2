//! End-to-end smoke test for the output writer.
//!
//! Runs a tiny validation against the committed `tiny/` fixtures,
//! writes the result store, then opens the store with `zarrs` again
//! and verifies every per-metric array exists with the documented
//! shape and content.

use std::path::PathBuf;
use std::sync::Arc;

use rust_core::api::{BootstrapConfig, BootstrapMethod, DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::schema::{PairwiseMetric, TcolMetric};
use rust_core::output::writer::write;
use rust_core::stream::run;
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
    let dir = std::env::temp_dir().join(format!("q4r-output-smoke-{name}"));
    let _ = std::fs::remove_dir_all(&dir);
    dir
}

#[test]
fn writes_pairwise_results_and_reads_back() {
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
    let outputs = run(&cfg).expect("run");
    assert_eq!(outputs.summary.n_pixels, 1);
    assert_eq!(outputs.pairwise.len(), 2);

    let out_dir = temp_dir("pairwise");
    write(&out_dir, &outputs, &cfg).expect("write");

    // Re-open with zarrs and verify every requested array exists.
    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    let pairs = [
        ("pairwise_cmp0_pearson_r", 1_u64),
        ("pairwise_cmp0_rmsd", 1_u64),
    ];
    for (name, expected_shape_0) in pairs {
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open array");
        let shape = arr.shape();
        assert_eq!(shape.len(), 1, "{name}: shape dims");
        assert_eq!(shape[0], expected_shape_0, "{name}: shape[0]");
    }

    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn writes_tcol_results_and_reads_back() {
    // Need ≥ 2 comparisons for tcol.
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
    let outputs = run(&cfg).expect("run");
    let out_dir = temp_dir("tcol");
    write(&out_dir, &outputs, &cfg).expect("write");

    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    for m in TcolMetric::all() {
        let name = format!("tcol_{}", m.metric_name());
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open tcol array");
        let shape = arr.shape();
        assert_eq!(shape.len(), 2, "{name}: shape dims");
        assert_eq!(shape[0], 100, "{name}: shape[0]");
        assert_eq!(shape[1], 3, "{name}: shape[1]");
    }

    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn refuses_to_overwrite_existing_output() {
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
        bootstrap: None,
    };
    let outputs = run(&cfg).expect("run");
    let out_dir = temp_dir("collision");
    std::fs::create_dir_all(&out_dir).expect("mkdir collision");
    let err = write(&out_dir, &outputs, &cfg).unwrap_err();
    assert!(matches!(err, rust_core::error::CoreError::OutputDir { .. }));
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn writes_pairwise_ci_when_bootstrap_enabled() {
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
        bootstrap: Some(BootstrapConfig {
            n_resamples: 50,
            method: BootstrapMethod::Percentile,
            seed: Some(rust_core::api::DEFAULT_BOOTSTRAP_SEED),
        }),
    };
    let outputs = run(&cfg).expect("run");
    assert_eq!(outputs.n_pairwise_ci_per_pixel, 2 * 2); // 1 cmp × 2 metrics × 2 (lo,hi)
    assert!(outputs.pairwise_ci.iter().all(|v| v.is_finite()));
    let out_dir = temp_dir("pairwise_ci");
    write(&out_dir, &outputs, &cfg).expect("write");

    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    for name in ["pairwise_cmp0_pearson_r_ci", "pairwise_cmp0_rmsd_ci"] {
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open ci array");
        assert_eq!(arr.shape(), &[1_u64, 2_u64], "{name}: shape");
    }
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn writes_tcol_ci_when_bootstrap_enabled() {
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
        bootstrap: Some(BootstrapConfig {
            n_resamples: 50,
            method: BootstrapMethod::Percentile,
            seed: Some(rust_core::api::DEFAULT_BOOTSTRAP_SEED),
        }),
    };
    let outputs = run(&cfg).expect("run");
    assert_eq!(outputs.n_tcol_ci_per_pixel, 6);
    let out_dir = temp_dir("tcol_ci");
    write(&out_dir, &outputs, &cfg).expect("write");

    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    for m in TcolMetric::all() {
        let name = format!("tcol_{}_ci", m.metric_name());
        let arr = Array::open(store.clone(), &format!("/{name}")).expect("open tcol ci array");
        assert_eq!(arr.shape(), &[100_u64, 3_u64, 2_u64], "{name}: shape");
    }
    let _ = std::fs::remove_dir_all(&out_dir);
}

#[test]
fn no_ci_arrays_written_when_bootstrap_off() {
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
        bootstrap: None,
    };
    let outputs = run(&cfg).expect("run");
    assert_eq!(outputs.n_pairwise_ci_per_pixel, 0);
    let out_dir = temp_dir("no_ci");
    write(&out_dir, &outputs, &cfg).expect("write");

    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(&out_dir).expect("open filesystem store"));
    let ci_result = Array::open(store.clone(), "/pairwise_cmp0_pearson_r_ci");
    assert!(
        ci_result.is_err(),
        "CI array must not exist when bootstrap is off"
    );
    let _ = std::fs::remove_dir_all(&out_dir);
}
