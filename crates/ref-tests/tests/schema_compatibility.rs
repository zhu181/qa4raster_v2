//! Schema compatibility tests (SPEC-ref-tests.md § "3. Schema
//! compatibility (Rust + Python, per-output)").
//!
//! Every zarr store this library produces must open in **both**
//! `zarr-python` and `zarrs`. This file is the `zarrs` half of that
//! contract; the `zarr-python` half lives in
//! `crates/ref-tests/python/test_schema_compat.py` and opens the
//! same three store kinds (SPEC-ref-tests.md § Testing Strategy:
//! "schema compatibility … + Python counterpart … both").
//!
//! The three output kinds (per SPEC-ref-tests.md § Acceptance
//! criteria):
//!
//! 1. `convert` per-dataset output — the committed
//!    `fixtures/convert_synthetic.zarr/` (a real output of the
//!    `next_qa4raster_convert` CLI, regenerated via that CLI when
//!    the writer changes; SPEC-ref-tests.md fixture corpus).
//! 2. `align` pair-aligned output — the committed
//!    `fixtures/tiny_synthetic.zarr/` (produced via the real
//!    `align.reference_driven` pipeline, Task 14).
//! 3. `rust-core` result — produced at test time via
//!    [`rust_core::api::run`] into a scratch dir (the result
//!    carries a per-run sidecar with a run id, so it cannot be
//!    committed).
//!
//! The dtype contract is enforced by the *typed* reads: opening
//! each array with [`zarrs::array::Array::open`] then
//! `retrieve_array_subset::<Vec<T>>` fails on any dtype mismatch,
//! so a successful typed read is both the shape and the dtype
//! check.
//!
//! Run with:
//!   cargo test -p ref-tests --test schema_compatibility

use std::path::Path;
use std::path::PathBuf;
use std::sync::Arc;

use ref_tests::fixtures::{AlignedFixture, FixturePath};
use rust_core::api::{run, DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::schema::{PairwiseMetric, TcolMetric};
use zarrs::array::{data_type, Array, ArrayBuilder, ArraySubset, FillValue};
use zarrs::filesystem::FilesystemStore;
use zarrs::group::Group;
use zarrs::storage::WritableStorageTraits;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/// Open a 1-D array via `zarrs`, assert its length, and read it
/// back as a typed `Vec<T>` (the typed read enforces the dtype).
fn open_and_check_1d<T>(store: &Arc<FilesystemStore>, name: &str, expected_len: u64)
where
    T: zarrs::array::ElementOwned + Clone,
    Vec<T>: zarrs::array::FromArrayBytes,
{
    // `Array::open` expects a Zarr `NodePath` (leading `/`).
    let node_path = format!("/{name}");
    let array = Array::open(store.clone(), &node_path)
        .unwrap_or_else(|e| panic!("{name}: zarrs failed to open array: {e}"));
    let shape = array.shape().to_vec();
    assert_eq!(
        shape,
        vec![expected_len],
        "{name}: expected shape [{expected_len}], got {shape:?}"
    );
    let subset = ArraySubset::new_with_shape(vec![expected_len]);
    array
        .retrieve_array_subset::<Vec<T>>(&subset)
        .unwrap_or_else(|e| panic!("{name}: typed f64/i64 read failed (dtype mismatch?): {e}"));
}

/// Open a 2-D array via `zarrs`, assert its shape, and read it
/// back as a typed `Vec<T>`.
fn open_and_check_2d<T>(store: &Arc<FilesystemStore>, name: &str, expected: [u64; 2])
where
    T: zarrs::array::ElementOwned + Clone,
    Vec<T>: zarrs::array::FromArrayBytes,
{
    let node_path = format!("/{name}");
    let array = Array::open(store.clone(), &node_path)
        .unwrap_or_else(|e| panic!("{name}: zarrs failed to open array: {e}"));
    let shape = array.shape().to_vec();
    assert_eq!(
        shape,
        expected.to_vec(),
        "{name}: expected shape {expected:?}, got {shape:?}"
    );
    let subset = ArraySubset::new_with_shape(expected.to_vec());
    array
        .retrieve_array_subset::<Vec<T>>(&subset)
        .unwrap_or_else(|e| panic!("{name}: typed f64/i64 read failed (dtype mismatch?): {e}"));
}

/// Assert a non-zarr sidecar file exists alongside the arrays.
/// zarrs must open the group fine *despite* the sidecar dir —
/// that's the schema-compatibility point of the check.
fn assert_sidecar(store_root: &Path, rel: &str) {
    let p = store_root.join(rel);
    assert!(
        p.is_file(),
        "expected sidecar file {} next to the zarr arrays",
        p.display()
    );
}

/// Fresh scratch dir under `$TEMP` for at-test-time output stores.
/// pid + subsec-nanos naming keeps concurrent cargo test binaries
/// from colliding on a fixed path (the pattern cross_format_smoke
/// established with its own `q4r-cross-format` name).
fn scratch_dir(tag: &str) -> PathBuf {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos())
        .unwrap_or(0);
    std::env::temp_dir().join(format!("q4r-ref-{tag}-{}-{nanos}", std::process::id()))
}

/// Write a convert-style store whose value array is derived from
/// the committed fixture. Used for the second comparison so the
/// tcol triple is non-degenerate: the pyo3 config adapter rejects
/// duplicate comparison datasets (`duplicate comparison dataset`),
/// and the committed tcol reference values were computed against a
/// rotated second comparison (`np.roll(cmp, 1, axis=0)`), so the
/// rotated copy is the same stand-in the reference scripts use.
fn write_rotated_cmp_store(path: &Path, fixture: &AlignedFixture) {
    let store: Arc<dyn WritableStorageTraits> =
        Arc::new(FilesystemStore::new(path).expect("create rotated-cmp store"));
    let t = fixture.n_timesteps() as u64;
    let n = fixture.n_pixels() as u64;

    // time / lat / lon / gpi copied verbatim from the fixture so
    // run()'s T/N consistency checks pass.
    write_i64(&store, "/time", &[t], &[t], &fixture.time_ns);
    write_f64(&store, "/lat", &[n], &[n], &fixture.lat);
    write_f64(&store, "/lon", &[n], &[n], &fixture.lon);
    write_i64(&store, "/gpi", &[n], &[n], &fixture.gpi);

    // soil_moisture: the fixture's comparison with the time axis
    // rotated by one step — new[t] = old[t-1] (wraparound at 0),
    // i.e. `np.roll(cmp, 1, axis=0)` per column. Row-major (T, N).
    let mut values = Vec::with_capacity((t * n) as usize);
    for row in 0..t {
        for p in 0..n {
            let col = &fixture.comparison[p as usize];
            values.push(col[((row + t - 1) % t) as usize]);
        }
    }
    write_f64(&store, "/soil_moisture", &[t, n], &[t, n], &values);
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
    array.store_metadata().expect("store f64 metadata");
    let offset = vec![0_u64; shape.len()];
    array
        .store_chunk(&offset, data.to_vec())
        .expect("store f64 chunk");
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
    array.store_metadata().expect("store i64 metadata");
    let offset = vec![0_u64; shape.len()];
    array
        .store_chunk(&offset, data.to_vec())
        .expect("store i64 chunk");
}

// ---------------------------------------------------------------------------
// 1. convert per-dataset output (committed fixture)
// ---------------------------------------------------------------------------

#[test]
fn convert_output_fixture_opens_in_zarrs() {
    let path = FixturePath::ConvertSynthetic.resolve();
    let store = Arc::new(FilesystemStore::new(&path).expect("create filesystem store"));

    // The group must open despite the non-zarr `.q4r/` sidecar dir
    // convert writes alongside the arrays.
    Group::open(store.clone(), "/").expect("open convert output group");

    // Documented convert on-disk layout: time (T,) int64 ns,
    // lat/lon (N,) f64, gpi (N,) int64, <variable> (T, N) f64.
    open_and_check_1d::<i64>(&store, "time", 10);
    open_and_check_1d::<f64>(&store, "lat", 5);
    open_and_check_1d::<f64>(&store, "lon", 5);
    open_and_check_1d::<i64>(&store, "gpi", 5);
    open_and_check_2d::<f64>(&store, "soil_moisture", [10, 5]);

    assert_sidecar(&path, ".q4r/chunk_hint.json");
    assert_sidecar(&path, ".q4r/source.json");
}

// ---------------------------------------------------------------------------
// 2. align pair-aligned output (committed fixture)
// ---------------------------------------------------------------------------

#[test]
fn align_pair_fixture_opens_in_zarrs() {
    let path = FixturePath::TinySynthetic.resolve();
    let store = Arc::new(FilesystemStore::new(&path).expect("create filesystem store"));

    Group::open(store.clone(), "/").expect("open align pair group");

    // Documented aligned zarr shape (SPEC-align.md § Aligned Zarr
    // Shape): the reference's 1-D axes copied verbatim + the
    // `reference` / `comparison` (T, N) value arrays. `time` is the
    // (T,) master clock; lat/lon/gpi are (N,).
    open_and_check_1d::<i64>(&store, "time", 30);
    open_and_check_1d::<f64>(&store, "lat", 4);
    open_and_check_1d::<f64>(&store, "lon", 4);
    open_and_check_1d::<i64>(&store, "gpi", 4);
    open_and_check_2d::<f64>(&store, "reference", [30, 4]);
    open_and_check_2d::<f64>(&store, "comparison", [30, 4]);

    assert_sidecar(&path, ".q4r/alignment.json");
    assert_sidecar(&path, ".q4r/inherits-from/reference.txt");
    assert_sidecar(&path, ".q4r/inherits-from/comparison.txt");
}

// ---------------------------------------------------------------------------
// 3. rust-core result (produced at test time via `run`)
// ---------------------------------------------------------------------------

#[test]
fn rust_core_result_opens_in_zarrs() {
    let fixture_path = FixturePath::TinySynthetic.resolve();
    // Sanity: the committed fixture loads through the ref-tests
    // loader (same read path the metric equivalence tests use).
    let fixture = AlignedFixture::open(&fixture_path).expect("open committed align fixture");
    assert_eq!(fixture.n_pixels(), 4);

    // Produce a result store the way the pipeline does: `run` on
    // the committed fixture. The second comparison is a rotated
    // copy of the fixture's comparison in a fresh convert-style
    // store — the same stand-in the committed tcol reference
    // values use, and a real 2-comparison config (the pyo3
    // config adapter rejects duplicate comparison datasets, so
    // the two libraries' surfaces must see a genuinely distinct
    // second dataset).
    let scratch = scratch_dir("schema-result");
    let _ = std::fs::remove_dir_all(&scratch);
    std::fs::create_dir_all(&scratch).expect("create scratch dir");
    let rotated_path = scratch.join("cmp_b.zarr");
    write_rotated_cmp_store(&rotated_path, &fixture);

    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture_path.clone(),
            variable: "reference".to_string(),
        },
        comparisons: vec![
            DatasetRef {
                path: fixture_path.clone(),
                variable: "comparison".to_string(),
            },
            DatasetRef {
                path: rotated_path,
                variable: "soil_moisture".to_string(),
            },
        ],
        metrics: MetricSpec::All,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };

    let out = scratch.join("result.zarr");
    let summary = run(cfg, &out).expect("run on the committed fixture");
    assert_eq!(summary.n_pixels, 4, "run saw all 4 fixture pixels");

    // Open with zarrs and verify the full result schema.
    let store = Arc::new(FilesystemStore::new(&out).expect("create filesystem store"));
    Group::open(store.clone(), "/").expect("open result group");

    // pairwise_cmp0_* + pairwise_cmp1_* — one array per schema
    // metric per comparison, shape (n_pixels,).
    for ci in 0..2 {
        for m in PairwiseMetric::all() {
            let name = format!("pairwise_cmp{ci}_{}", m.metric_name());
            open_and_check_1d::<f64>(&store, &name, 4);
        }
    }
    // tcol_<metric> — vec3 arrays, shape (n_pixels, 3).
    for m in TcolMetric::all() {
        let name = format!("tcol_{}", m.metric_name());
        open_and_check_2d::<f64>(&store, &name, [4, 3]);
    }
    // stability_<metric> — scalar arrays, shape (n_pixels,).
    for key in ["bulk_slopeR", "bulk_slopeBIAS", "bulk_slopeurmsd"] {
        let name = format!("stability_{key}");
        open_and_check_1d::<f64>(&store, &name, 4);
    }

    assert_sidecar(&out, ".q4r/run.json");

    let _ = std::fs::remove_dir_all(&out);
}
