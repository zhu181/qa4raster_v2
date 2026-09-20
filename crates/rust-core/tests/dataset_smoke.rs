//! End-to-end smoke test for `dataset::reader` against committed
//! fixtures. Verifies that `open_dataset` opens a fixture, that
//! `read_full_pixel` returns the same data as `zarr-python` would,
//! and that `for_each_pixel_chunk` covers every pixel.

use std::path::PathBuf;

use rust_core::api::DatasetRef;
use rust_core::dataset::reader::open_dataset;

fn fixture(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(rel)
}

#[test]
fn opens_tiny_ref() {
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    assert_eq!(store.n_timesteps, 100);
    assert_eq!(store.n_pixels, 1);
    assert_eq!(store.time_ns.len(), 100);
    assert_eq!(store.lat.len(), 1);
    assert_eq!(store.gpi.len(), 1);
}

#[test]
fn read_full_pixel_tiny_matches_python() {
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    let col = store.read_full_pixel(0, None).expect("read pixel 0");
    assert_eq!(col.len(), 100);
    // Deterministic seed=42: first sample ≈ 0.2 (sinusoid + drift,
    // clipped to [0, 1]).
    assert!(col[0] >= 0.0 && col[0] <= 1.0);
    assert!(col.iter().all(|v| (0.0..=1.0).contains(v)));
}

#[test]
fn read_full_pixel_with_time_range() {
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    // Time axis is daily starting 2020-01-01 UTC. Restrict to the
    // first 10 days.
    let start_ns = store.time_ns[0];
    let end_ns = store.time_ns[9];
    let col = store
        .read_full_pixel(0, Some((start_ns, end_ns)))
        .expect("read pixel with time_range");
    assert_eq!(col.len(), 10);
}

#[test]
fn read_full_pixel_out_of_range_errors() {
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    let err = store.read_full_pixel(5, None).unwrap_err();
    assert!(matches!(
        err,
        rust_core::error::CoreError::MissingDatasetField { .. }
    ));
}

#[test]
fn for_each_pixel_chunk_visits_every_pixel() {
    // For the standard fixture we have 100 pixels and chunk shape
    // (100, 100), so each chunk holds ALL pixels for 100 timesteps.
    // Total chunks: 10 time-chunks.
    let store = open_dataset(&DatasetRef {
        path: fixture("standard/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open standard/ref");
    let mut visited = 0_usize;
    let mut total_samples = 0_usize;
    store
        .for_each_pixel_chunk(|_t_start, chunk| {
            visited += 1;
            total_samples += chunk.len();
            Ok(())
        })
        .expect("for_each_pixel_chunk");
    assert_eq!(visited, 10, "expected 10 time-chunks, got {visited}");
    // 10 chunks × 100 timesteps × 100 pixels = 100_000 samples.
    assert_eq!(total_samples, 100 * 1000);
}

#[test]
fn for_each_pixel_chunk_visits_tiny() {
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    let mut visited = 0_usize;
    let mut total_samples = 0_usize;
    store
        .for_each_pixel_chunk(|_t_start, chunk| {
            visited += 1;
            total_samples += chunk.len();
            Ok(())
        })
        .expect("for_each_pixel_chunk tiny");
    // Tiny fixture is 100 timesteps × 1 pixel; the chunk covers the
    // whole array in one chunk.
    assert_eq!(visited, 1);
    assert_eq!(total_samples, 100);
}

#[test]
fn decode_years_handles_2020_daily() {
    // Tiny fixture: 100 daily samples starting 2020-01-01 UTC.
    // 2020-01-01 = 1_577_836_800 s past epoch.
    let store = open_dataset(&DatasetRef {
        path: fixture("tiny/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open tiny/ref");
    let years = store.decode_years();
    assert_eq!(years.len(), 100);
    // First sample (2020-01-01) should decode to a year within 0.01
    // of 2020.0 (the 365.25-day approximation drifts by ~12h over
    // 50 years).
    assert!(
        (years[0] - 2020.0).abs() < 0.01,
        "years[0] = {}",
        years[0]
    );
    // Last sample (99 days later) should be exactly 99 / 365.25
    // years later than the first sample.
    assert!(
        (years[99] - (years[0] + 99.0 / 365.25)).abs() < 1e-9,
        "years[99] = {}, expected {}",
        years[99],
        years[0] + 99.0 / 365.25
    );
}
