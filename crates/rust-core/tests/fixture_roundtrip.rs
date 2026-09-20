//! Sanity test: open every committed fixture with `zarrs` and assert
//! shape + dtype match the Python-side metadata. Fixtures are zarr
//! v3 (per `tests/fixtures/build.py`); `zarrs` 0.23 auto-detects the
//! format from `zarr.json`.
//!
//! This is a one-shot round-trip check that catches fixture-format
//! drift early. The full cross-format smoke test (Task 9) extends
//! this pattern to the convert-produced zarr stores.
//!
//! Run with:
//!   cargo test -p rust-core --test fixture_roundtrip

use std::path::PathBuf;

#[test]
fn every_fixture_opens_in_zarrs() {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let fixtures = manifest_dir.join("tests").join("fixtures");
    let cases: &[(&str, &str, &[u64], &str)] = &[
        ("tiny/ref", "soil_moisture", &[100, 1], "Float64"),
        ("tiny/cmp", "soil_moisture", &[100, 1], "Float64"),
        ("standard/ref", "soil_moisture", &[1000, 100], "Float64"),
        ("standard/cmp", "soil_moisture", &[1000, 100], "Float64"),
        ("standard/cmp_b", "soil_moisture", &[1000, 100], "Float64"),
        ("standard/cmp_c", "soil_moisture", &[1000, 100], "Float64"),
    ];
    for (rel, var, expected_shape, expected_dtype_token) in cases {
        let group_root = fixtures.join(rel);
        assert!(
            group_root.is_dir(),
            "fixture missing: {} (run `python crates/rust-core/tests/fixtures/build.py`)",
            group_root.display(),
        );
        let var_dir = group_root.join(var);
        let store = zarrs::filesystem::FilesystemStore::new(&var_dir)
            .map_err(|e| panic!("FilesystemStore::new({}) failed: {e}", var_dir.display()))
            .expect("store");
        let array = zarrs::array::Array::open(std::sync::Arc::new(store), "/")
            .unwrap_or_else(|e| panic!("zarrs failed to open {rel}/{var}: {e}"));
        let shape = array.shape();
        let dtype = format!("{:?}", array.data_type());
        assert_eq!(
            shape, *expected_shape,
            "{rel}/{var}: shape mismatch (zarrs {shape:?} != expected {expected_shape:?})",
        );
        assert!(
            dtype.contains(expected_dtype_token),
            "{rel}/{var}: dtype {dtype} doesn't contain {expected_dtype_token}",
        );
    }
}
