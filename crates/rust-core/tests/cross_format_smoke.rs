//! Cross-format smoke test (Task 9): prove a zarr v3 store laid out
//! exactly as `tools/convert/` writes it opens cleanly with `zarrs`
//! via `open_dataset`.
//!
//! `convert` output differs from the Phase-2 fixtures in two ways this
//! test pins down:
//!   1. The group root carries a non-array `.q4r/` sidecar directory
//!      (`chunk_hint.json`, `source.json`) alongside the array dirs.
//!   2. The `time` axis is stored as plain `int64` nanoseconds since
//!      the Unix epoch (SPEC-convert.md OQ1 = A / SPEC-rust-core.md
//!      decision #9).
//!
//! The test builds such a store, drops the `.q4r/` files in, then reads
//! it back through the same `open_dataset`/`read_full_pixel` path the
//! streaming runner uses — including a time-range filter.
//!
//! Task 43 adds the sparse land-pixel form: a second test builds the
//! same layout plus `land_pixel_id` + `.q4r/land_mask.json` and
//! asserts `DatasetStore.land_pixel_id` is populated; the dense test
//! asserts it stays empty. Sidecar error paths (malformed, missing
//! key, length mismatch) are pinned here too.
//!
//! Run with:
//!   cargo test -p rust-core --test cross_format_smoke

use std::path::Path;
use std::sync::Arc;

use rust_core::api::DatasetRef;
use rust_core::dataset::reader::open_dataset;
use rust_core::error::CoreError;
use zarrs::array::{data_type, ArrayBuilder, FillValue};
use zarrs::filesystem::FilesystemStore;
use zarrs::storage::WritableStorageTraits;

fn write_convert_style_store(group: &std::path::Path) {
    // Every array is a separate v3 subdir: `<group>/<array>/{zarr.json,...}`.
    let store: Arc<dyn WritableStorageTraits> =
        Arc::new(FilesystemStore::new(group).expect("store"));

    let n_t = 10_u64;
    let n_p = 5_u64;

    // time: (T,) int64 ns.
    let start_ns = 1_577_836_800_000_000_000_i64; // 2020-01-01 UTC
    let day_ns = 86_400_000_000_000_i64;
    let time: Vec<i64> = (0..n_t).map(|t| start_ns + t as i64 * day_ns).collect();
    write_i64(&store, "/time", &[n_t], &[n_t], &time);

    let lat: Vec<f64> = (0..n_p).map(|p| 30.0 + p as f64).collect();
    let lon: Vec<f64> = (0..n_p).map(|p| 100.0 + p as f64).collect();
    write_f64(&store, "/lat", &[n_p], &[n_p], &lat);
    write_f64(&store, "/lon", &[n_p], &[n_p], &lon);
    let gpi: Vec<i64> = (0..n_p).map(|p| p as i64).collect();
    write_i64(&store, "/gpi", &[n_p], &[n_p], &gpi);

    // variable: (T, N) float64, row-major time-major.
    let mut values = Vec::with_capacity((n_t * n_p) as usize);
    for t in 0..n_t {
        for p in 0..n_p {
            values.push(0.3 + 0.1 * (t as f64) + 0.01 * (p as f64));
        }
    }
    write_f64(&store, "/soil_moisture", &[n_t, n_p], &[n_t, n_p], &values);

    // Sidecar dir that convert writes: `.q4r/chunk_hint.json`.
    let q4r = group.join(".q4r");
    std::fs::create_dir_all(&q4r).expect("create .q4r");
    std::fs::write(
        q4r.join("chunk_hint.json"),
        br#"{"version":1,"pixels_per_chunk":64,"rationale":"x","overrides":{}}"#,
    )
    .expect("write chunk_hint.json");
    std::fs::write(
        q4r.join("source.json"),
        br#"{"version":1,"short_name":"x"}"#,
    )
    .expect("write source.json");
}

fn write_f64(
    store: &Arc<dyn WritableStorageTraits>,
    path: &str,
    shape: &[u64],
    chunks: &[u64],
    data: &[f64],
) {
    let array = ArrayBuilder::new(
        shape.to_vec(),
        chunks.to_vec(),
        data_type::float64(),
        FillValue::from(f64::NAN),
    )
    .build(store.clone(), path)
    .expect("build array");
    array.store_metadata().expect("store metadata");
    let offset = vec![0_u64; shape.len()];
    array
        .store_chunk(&offset, data.to_vec())
        .expect("store chunk");
}

fn write_i64(
    store: &Arc<dyn WritableStorageTraits>,
    path: &str,
    shape: &[u64],
    chunks: &[u64],
    data: &[i64],
) {
    let array = ArrayBuilder::new(
        shape.to_vec(),
        chunks.to_vec(),
        data_type::int64(),
        FillValue::from(0_i64),
    )
    .build(store.clone(), path)
    .expect("build array");
    array.store_metadata().expect("store metadata");
    let offset = vec![0_u64; shape.len()];
    array
        .store_chunk(&offset, data.to_vec())
        .expect("store chunk");
}

#[test]
fn convert_style_store_opens_and_reads_time_ranged_column() {
    // Build a convert-layout store in a temp dir under the target dir.
    let base = std::env::temp_dir().join("q4r-cross-format");
    let _ = std::fs::remove_dir_all(&base);
    let group = base.join("syn.zarr");
    std::fs::create_dir_all(&group).expect("create group");

    write_convert_style_store(&group);

    let ds = open_dataset(&DatasetRef {
        path: group.clone(),
        variable: "soil_moisture".to_string(),
    })
    .expect("open_dataset on convert-style store");

    assert_eq!(ds.n_timesteps, 10, "T");
    assert_eq!(ds.n_pixels, 5, "N");
    assert_eq!(ds.time_ns.len(), 10);
    // Time tolerance: first sample within 1 day of the stated epoch.
    assert!((ds.time_ns[0] - 1_577_836_800_000_000_000_i64).abs() <= 86_400_000_000_000_i64);

    // lat/lon/gpi read back as the expected types + lengths.
    assert_eq!(ds.lat.len(), 5);
    assert_eq!(ds.lon.len(), 5);
    assert_eq!(ds.gpi.len(), 5);
    // Dense form: no `.q4r/land_mask.json` ⇒ empty sparse mapping,
    // and not an error.
    assert!(
        ds.land_pixel_id.is_empty(),
        "dense store must have an empty land_pixel_id"
    );

    // A time-range filter over the first 6 days.
    let start = 1_577_836_800_000_000_000_i64;
    let day = 86_400_000_000_000_i64;
    let col = ds
        .read_full_pixel(0, Some((start, start + 5 * day)))
        .expect("time-ranged read");
    assert_eq!(col.len(), 6, "filtered column length (days 0..=5)");

    let _ = std::fs::remove_dir_all(&base);
}

/// Add the sparse land-pixel form on top of a convert-style store:
/// the root `land_pixel_id` 1-D int64 array and the
/// `.q4r/land_mask.json` sidecar (SPEC-convert.md § Sparse land-pixel
/// layout). The caller is responsible for having written `lat` /
/// `lon` / `gpi` / `<variable>` for exactly `land_pixel_ids.len()`
/// columns.
fn write_sparse_land_pixel_extras(group: &Path, land_pixel_ids: &[i64]) {
    let store: Arc<dyn WritableStorageTraits> =
        Arc::new(FilesystemStore::new(group).expect("store"));
    let n = land_pixel_ids.len() as u64;
    write_i64(&store, "/land_pixel_id", &[n], &[n], land_pixel_ids);

    let q4r = group.join(".q4r");
    std::fs::create_dir_all(&q4r).expect("create .q4r");
    let ids_json = land_pixel_ids
        .iter()
        .map(|v| v.to_string())
        .collect::<Vec<_>>()
        .join(",");
    let body = format!(
        r#"{{
  "version": 1,
  "target_grid": "smap_9km_ease_grid_2",
  "n_full_pixels": 9634952,
  "n_land_pixels": {n},
  "land_pixel_ids": [{ids_json}]
}}"#
    );
    std::fs::write(q4r.join("land_mask.json"), body).expect("write land_mask.json");
}

#[test]
fn sparse_convert_style_store_populates_land_pixel_id() {
    let base = std::env::temp_dir().join("q4r-cross-format-sparse");
    let _ = std::fs::remove_dir_all(&base);
    let group = base.join("sparse.zarr");
    std::fs::create_dir_all(&group).expect("create group");

    write_convert_style_store(&group);
    let land_pixel_ids: Vec<i64> = vec![2, 4, 7, 9, 11];
    write_sparse_land_pixel_extras(&group, &land_pixel_ids);

    let ds = open_dataset(&DatasetRef {
        path: group.clone(),
        variable: "soil_moisture".to_string(),
    })
    .expect("open_dataset on sparse convert-style store");

    assert_eq!(ds.n_pixels, 5, "N stays the sparse land-pixel count");
    assert_eq!(ds.land_pixel_id, land_pixel_ids);
    // The kernel still reads N columns, unchanged by the sidecar.
    let col = ds.read_full_pixel(1, None).expect("read sparse column");
    assert_eq!(col.len(), 10, "T unchanged in sparse form");

    let _ = std::fs::remove_dir_all(&base);
}

/// `open_dataset` on `path`, requiring it to fail and returning the
/// error. (`DatasetStore` is not `Debug`, so `expect_err` is unusable.)
fn open_err(path: &Path) -> CoreError {
    match open_dataset(&DatasetRef {
        path: path.to_path_buf(),
        variable: "soil_moisture".to_string(),
    }) {
        Ok(_) => panic!("expected open_dataset to fail for {}", path.display()),
        Err(e) => e,
    }
}

#[test]
fn malformed_land_mask_sidecar_is_a_zarr_read_error() {
    // Each case: sidecar body → must fail `open_dataset` with ZarrRead.
    let cases: [(&str, &str); 3] = [
        ("unparseable", "{ not json"),
        ("missing-key", r#"{"version":1,"target_grid":"g"}"#),
        ("wrong-type", r#"{"version":1,"land_pixel_ids":"0,1,2"}"#),
    ];
    for (name, body) in cases {
        let base = std::env::temp_dir().join(format!("q4r-cross-format-bad-{name}"));
        let _ = std::fs::remove_dir_all(&base);
        let group = base.join("bad.zarr");
        std::fs::create_dir_all(&group).expect("create group");
        write_convert_style_store(&group);
        std::fs::write(group.join(".q4r").join("land_mask.json"), body).expect("write sidecar");

        let err = open_err(&group);
        assert!(
            matches!(err, CoreError::ZarrRead { .. }),
            "case {name}: expected ZarrRead, got {err:?}"
        );

        let _ = std::fs::remove_dir_all(&base);
    }

    // Length mismatch: 5 columns but only 4 ids.
    let base = std::env::temp_dir().join("q4r-cross-format-bad-len");
    let _ = std::fs::remove_dir_all(&base);
    let group = base.join("bad-len.zarr");
    std::fs::create_dir_all(&group).expect("create group");
    write_convert_style_store(&group);
    std::fs::write(
        group.join(".q4r").join("land_mask.json"),
        r#"{"version":1,"land_pixel_ids":[1,2,3,4]}"#,
    )
    .expect("write sidecar");

    let err = open_err(&group);
    assert!(
        matches!(err, CoreError::ZarrRead { .. }),
        "expected ZarrRead, got {err:?}"
    );

    let _ = std::fs::remove_dir_all(&base);
}
