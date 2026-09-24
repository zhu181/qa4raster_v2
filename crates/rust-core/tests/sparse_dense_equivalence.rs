//! Sparse ↔ dense form equivalence (Task 43).
//!
//! Proves the three claims of `SPEC-rust-core.md` § "Sparse land-pixel
//! form (rev per ADR-0031)" against two fixtures built from the *same*
//! underlying data:
//!
//! 1. The kernel does **not** branch on the dataset form: the sparse
//!    store (N = 4 land pixels, `.q4r/land_mask.json` present) and the
//!    dense store (N = 8 full-grid pixels, no sidecar) produce
//!    bit-identical metric values, sparse index `k` matching dense
//!    pixel `land_pixel_id[k]`.
//! 2. `DatasetStore.land_pixel_id` is populated (length N) for the
//!    sparse store and empty for the dense store.
//! 3. The result zarr's auxiliary `gpi` array carries the full-grid
//!    `land_pixel_id` values for the sparse form (ADR-0027), while the
//!    dense form keeps its identity gpi. The sparse input fixture
//!    deliberately stores `gpi = 0..N-1` so this assertion fails if the
//!    writer merely passes the input `gpi` through.
//!
//! Run with:
//!   cargo test -p rust-core --test sparse_dense_equivalence

use std::path::{Path, PathBuf};
use std::sync::Arc;

use rust_core::api::{DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::reader::open_dataset;
use rust_core::stream;
use zarrs::array::{data_type, Array, ArrayBuilder, ArraySubset, FillValue};
use zarrs::filesystem::FilesystemStore;
use zarrs::storage::{ReadableStorageTraits, WritableStorageTraits};

const N_T: usize = 12;
const N_FULL: usize = 8;
/// Full-grid indices of the land pixels the sparse fixtures keep.
const LAND: [usize; 4] = [1, 3, 4, 6];

const START_NS: i64 = 1_577_836_800_000_000_000; // 2020-01-01 UTC
const DAY_NS: i64 = 86_400_000_000_000;

/// Deterministic, non-constant, finite per-pixel series.
fn series(t: usize, p: usize, shift: f64) -> f64 {
    let x = t as f64;
    0.4 + 0.02 * x + 0.03 * (p as f64) + shift + 0.05 * (x + 0.5 * p as f64).sin()
}

/// `(T, N_FULL)` row-major (time-major) values for the whole grid.
fn dense_values(shift: f64) -> Vec<f64> {
    let mut out = Vec::with_capacity(N_T * N_FULL);
    for t in 0..N_T {
        for p in 0..N_FULL {
            out.push(series(t, p, shift));
        }
    }
    out
}

/// Restrict a dense `(T, N_FULL)` buffer to `pixels`, preserving order.
fn subset_values(values: &[f64], pixels: &[usize]) -> Vec<f64> {
    let mut out = Vec::with_capacity(N_T * pixels.len());
    for t in 0..N_T {
        for &p in pixels {
            out.push(values[t * N_FULL + p]);
        }
    }
    out
}

fn land_ids() -> Vec<i64> {
    LAND.iter().map(|&p| p as i64).collect()
}

fn sparse_lat() -> Vec<f64> {
    LAND.iter().map(|&p| 30.0 + p as f64).collect()
}

fn sparse_lon() -> Vec<f64> {
    LAND.iter().map(|&p| 100.0 + p as f64).collect()
}

/// Paths of the six fixture stores (3 dense, 3 sparse) built from the
/// same underlying data.
struct Fixtures {
    dense_ref: PathBuf,
    dense_a: PathBuf,
    dense_b: PathBuf,
    sparse_ref: PathBuf,
    sparse_a: PathBuf,
    sparse_b: PathBuf,
}

fn build_fixtures(root: &Path) -> Fixtures {
    let dense_ref_values = dense_values(0.0);
    let dense_a_values = dense_values(0.03);
    let dense_b_values = dense_values(-0.02);

    let dense_lat: Vec<f64> = (0..N_FULL).map(|p| 30.0 + p as f64).collect();
    let dense_lon: Vec<f64> = (0..N_FULL).map(|p| 100.0 + p as f64).collect();
    let dense_gpi: Vec<i64> = (0..N_FULL as i64).collect();

    let ids = land_ids();
    // Deliberately NOT the full-grid ids: the writer must substitute
    // `land_pixel_id` for this array (see the module docs).
    let sparse_gpi: Vec<i64> = (0..LAND.len() as i64).collect();

    let specs: [(&str, &[f64], bool); 6] = [
        ("dense-ref.zarr", &dense_ref_values, false),
        ("dense-a.zarr", &dense_a_values, false),
        ("dense-b.zarr", &dense_b_values, false),
        ("sparse-ref.zarr", &dense_ref_values, true),
        ("sparse-a.zarr", &dense_a_values, true),
        ("sparse-b.zarr", &dense_b_values, true),
    ];

    for (name, dense_vals, sparse) in specs {
        let group = root.join(name);
        if sparse {
            write_store(
                &group,
                &sparse_lat(),
                &sparse_lon(),
                &sparse_gpi,
                &subset_values(dense_vals, &LAND),
                Some(&ids),
            );
        } else {
            write_store(&group, &dense_lat, &dense_lon, &dense_gpi, dense_vals, None);
        }
    }

    Fixtures {
        dense_ref: root.join("dense-ref.zarr"),
        dense_a: root.join("dense-a.zarr"),
        dense_b: root.join("dense-b.zarr"),
        sparse_ref: root.join("sparse-ref.zarr"),
        sparse_a: root.join("sparse-a.zarr"),
        sparse_b: root.join("sparse-b.zarr"),
    }
}

/// Write one convert-rev-D-style dataset store: `time` (int64 ns),
/// `lat` / `lon` / `gpi` (length N), the `(T, N)` variable, optionally
/// the `land_pixel_id` array + `.q4r/land_mask.json` sidecar.
fn write_store(
    group: &Path,
    lat: &[f64],
    lon: &[f64],
    gpi: &[i64],
    values: &[f64],
    land_pixel_ids: Option<&[i64]>,
) {
    std::fs::create_dir_all(group).expect("create group");
    let store: Arc<dyn WritableStorageTraits> =
        Arc::new(FilesystemStore::new(group).expect("store"));

    let n = lat.len() as u64;
    let n_t = N_T as u64;
    let time: Vec<i64> = (0..N_T).map(|t| START_NS + t as i64 * DAY_NS).collect();
    write_i64(&store, "/time", &[n_t], &[n_t], &time);
    write_f64(&store, "/lat", &[n], &[n], lat);
    write_f64(&store, "/lon", &[n], &[n], lon);
    write_i64(&store, "/gpi", &[n], &[n], gpi);
    if let Some(ids) = land_pixel_ids {
        write_i64(&store, "/land_pixel_id", &[n], &[n], ids);
    }
    write_f64(&store, "/soil_moisture", &[n_t, n], &[n_t, n], values);

    let q4r = group.join(".q4r");
    std::fs::create_dir_all(&q4r).expect("create .q4r");
    if let Some(ids) = land_pixel_ids {
        let ids_json = ids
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
    .expect("build f64 array");
    array.store_metadata().expect("store metadata");
    array
        .store_chunk(&vec![0_u64; shape.len()], data.to_vec())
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
    .expect("build i64 array");
    array.store_metadata().expect("store metadata");
    array
        .store_chunk(&vec![0_u64; shape.len()], data.to_vec())
        .expect("store chunk");
}

fn read_i64_array(array_dir: &Path) -> Vec<i64> {
    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(array_dir).expect("open store"));
    let array = Array::open(store, "/").expect("open array");
    let subset = ArraySubset::new_with_shape(array.shape().to_vec());
    array
        .retrieve_array_subset::<Vec<i64>>(&subset)
        .expect("read i64 array")
}

fn read_f64_array(array_dir: &Path) -> Vec<f64> {
    let store: Arc<dyn ReadableStorageTraits> =
        Arc::new(FilesystemStore::new(array_dir).expect("open store"));
    let array = Array::open(store, "/").expect("open array");
    let subset = ArraySubset::new_with_shape(array.shape().to_vec());
    array
        .retrieve_array_subset::<Vec<f64>>(&subset)
        .expect("read f64 array")
}

fn cfg(reference: &Path, comparisons: &[&Path]) -> ValidationConfig {
    ValidationConfig {
        reference: DatasetRef {
            path: reference.to_path_buf(),
            variable: "soil_moisture".to_string(),
        },
        comparisons: comparisons
            .iter()
            .map(|p| DatasetRef {
                path: p.to_path_buf(),
                variable: "soil_moisture".to_string(),
            })
            .collect(),
        metrics: MetricSpec::All,
        time_range: None,
        bbox: None,
        bootstrap: None,
    }
}

/// Assert `sparse[k * per_pixel + m] == dense[LAND[k] * per_pixel + m]`
/// for every land pixel and metric slot.
fn assert_same_for_land_pixels(dense: &[f64], sparse: &[f64], per_pixel: usize, label: &str) {
    for (k, &full_p) in LAND.iter().enumerate() {
        for m in 0..per_pixel {
            let d = dense[full_p * per_pixel + m];
            let s = sparse[k * per_pixel + m];
            let same = d == s || (d.is_nan() && s.is_nan());
            assert!(
                same,
                "{label}: dense pixel {full_p} slot {m} = {d} != sparse index {k} = {s}"
            );
        }
    }
}

fn fixture_root(name: &str) -> PathBuf {
    let root = std::env::temp_dir().join(name);
    let _ = std::fs::remove_dir_all(&root);
    root
}

#[test]
fn sparse_and_dense_forms_produce_identical_metrics() {
    let root = fixture_root("q4r-sparse-dense-equiv");
    let fx = build_fixtures(&root);

    let dense_cfg = cfg(&fx.dense_ref, &[&fx.dense_a, &fx.dense_b]);
    let sparse_cfg = cfg(&fx.sparse_ref, &[&fx.sparse_a, &fx.sparse_b]);
    let dense = stream::run(&dense_cfg).expect("dense stream::run");
    let sparse = stream::run(&sparse_cfg).expect("sparse stream::run");

    assert_eq!(dense.summary.n_pixels, N_FULL);
    assert_eq!(sparse.summary.n_pixels, LAND.len());

    // 2 comparisons × 13 pairwise metrics.
    let n_pairwise = 2 * 13;
    assert_same_for_land_pixels(&dense.pairwise, &sparse.pairwise, n_pairwise, "pairwise");
    // 1 tcol pair × 3 datasets.
    assert_same_for_land_pixels(&dense.tcol_snr, &sparse.tcol_snr, 3, "tcol_snr");
    assert_same_for_land_pixels(&dense.tcol_err, &sparse.tcol_err, 3, "tcol_err");
    assert_same_for_land_pixels(&dense.tcol_beta, &sparse.tcol_beta, 3, "tcol_beta");
    // 3 stability series (R, BIAS, urmsd).
    assert_same_for_land_pixels(&dense.stability, &sparse.stability, 3, "stability");

    // At least some metrics must be finite, or the equality above is vacuous.
    assert!(
        sparse.pairwise.iter().any(|v| v.is_finite()),
        "sparse run produced no finite pairwise metric"
    );
    assert!(
        sparse.tcol_snr.iter().any(|v| v.is_finite()),
        "sparse run produced no finite tcol snr"
    );
    assert!(
        sparse.stability.iter().any(|v| v.is_finite()),
        "sparse run produced no finite stability slope"
    );

    let _ = std::fs::remove_dir_all(&root);
}

#[test]
fn sparse_store_populates_land_pixel_id_and_dense_store_does_not() {
    let root = fixture_root("q4r-sparse-dense-reader");
    let fx = build_fixtures(&root);

    let dense = open_dataset(&DatasetRef {
        path: fx.dense_ref.clone(),
        variable: "soil_moisture".to_string(),
    })
    .expect("open dense");
    assert!(
        dense.land_pixel_id.is_empty(),
        "dense store must have an empty land_pixel_id"
    );

    let sparse = open_dataset(&DatasetRef {
        path: fx.sparse_ref.clone(),
        variable: "soil_moisture".to_string(),
    })
    .expect("open sparse");
    assert_eq!(sparse.land_pixel_id, land_ids());
    assert_eq!(sparse.land_pixel_id.len(), sparse.n_pixels as usize);

    // Every comparison store carries the same mapping.
    for path in [&fx.sparse_a, &fx.sparse_b] {
        let ds = open_dataset(&DatasetRef {
            path: path.clone(),
            variable: "soil_moisture".to_string(),
        })
        .expect("open sparse comparison");
        assert_eq!(ds.land_pixel_id, land_ids());
    }

    let _ = std::fs::remove_dir_all(&root);
}

#[test]
fn sparse_result_zarr_emits_full_grid_gpi() {
    let root = fixture_root("q4r-sparse-dense-writer");
    let fx = build_fixtures(&root);

    let dense_out = root.join("dense-out.zarr");
    let sparse_out = root.join("sparse-out.zarr");
    rust_core::api::run(cfg(&fx.dense_ref, &[&fx.dense_a, &fx.dense_b]), &dense_out)
        .expect("dense api::run");
    rust_core::api::run(
        cfg(&fx.sparse_ref, &[&fx.sparse_a, &fx.sparse_b]),
        &sparse_out,
    )
    .expect("sparse api::run");

    // Sanity: the sparse input store's own `gpi` is the sparse
    // position 0..N-1, so the assertion below fails if the writer
    // just passes it through.
    assert_eq!(
        read_i64_array(&fx.sparse_ref.join("gpi")),
        (0..LAND.len() as i64).collect::<Vec<_>>()
    );

    // Dense: identity gpi, length N_full.
    assert_eq!(
        read_i64_array(&dense_out.join("gpi")),
        (0..N_FULL as i64).collect::<Vec<_>>()
    );
    assert_eq!(read_f64_array(&dense_out.join("lat")).len(), N_FULL);

    // Sparse: full-grid gpi from `.q4r/land_mask.json`.
    assert_eq!(read_i64_array(&sparse_out.join("gpi")), land_ids());
    // lat / lon stay the per-sparse-pixel coordinates of those same
    // entries (the sidecar carries no full-grid lat/lon).
    assert_eq!(read_f64_array(&sparse_out.join("lat")), sparse_lat());
    assert_eq!(read_f64_array(&sparse_out.join("lon")), sparse_lon());

    let _ = std::fs::remove_dir_all(&root);
}
