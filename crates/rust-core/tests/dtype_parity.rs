//! End-to-end `float32` / `float64` parity — `SPEC-rust-core.md` rev
//! per ADR-0046, Resolved Decision #12.
//!
//! **This is the load-bearing test of the `float32` change.** The byte
//! layer is proven in `src/dataset/reader.rs`'s `dtype_tests`; this file
//! proves the thing the byte layer exists to justify: that reading a
//! `float32` store cannot move a metric value.
//!
//! The argument is that `binary32` is exactly representable as
//! `binary64`, so widening `f32 -> f64` at the read boundary is exact
//! rather than rounded, and a metric cannot tell the two stores apart.
//! If that argument is wrong, every pytesmo-pinned number in this
//! repository is wrong, and these assertions fail.
//!
//! The two fixture trees under `parity/` hold **bit-identical values**
//! at different storage widths — see `write_dtype_parity` in
//! `tests/fixtures/build.py` for why the `f64` tree's values are
//! rounded through `float32` rather than generated independently.

use std::path::PathBuf;

use rust_core::api::{DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::reader::open_dataset;
use rust_core::dataset::schema::PairwiseMetric;
use rust_core::stream::run;

fn fixture(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(rel)
}

fn cfg(sub: &str) -> ValidationConfig {
    ValidationConfig {
        reference: DatasetRef {
            path: fixture(&format!("parity/{sub}/ref")),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture(&format!("parity/{sub}/cmp")),
            variable: "soil_moisture".to_string(),
        }],
        // All 13 pairwise metrics, not a hand-picked few. The claim is
        // about the *read*, so it has to hold for every consumer of the
        // buffer; picking the easy ones would weaken it.
        metrics: MetricSpec::Pairwise(PairwiseMetric::all().to_vec()),
        time_range: None,
        bbox: None,
        bootstrap: None,
    }
}

/// The negative control for this whole file.
///
/// Without it the parity assertions below would still pass if someone
/// regenerated `parity/f32` with `data_dtype="<f8"` — the test would
/// compare two identical float64 trees and report a clean bill of
/// health while proving nothing at all. Asserting the fixture really is
/// `float32` is what stops that.
#[test]
fn f32_fixture_really_is_float32() {
    let store = open_dataset(&DatasetRef {
        path: fixture("parity/f32/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f32/ref");
    let dtype = store.var_array.data_type().to_string();
    // zarr renders a dtype as "<v3 name> / <v2 name>" when the two
    // differ ("float32 / <f4"), so match on the leading name rather
    // than pinning the exact rendering.
    assert!(
        dtype.starts_with("float32"),
        "parity/f32 must be stored as float32 for this test to mean \
         anything (got {dtype}) — regenerate with \
         tests/fixtures/build.py"
    );

    let f64_store = open_dataset(&DatasetRef {
        path: fixture("parity/f64/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f64/ref");
    assert!(
        f64_store
            .var_array
            .data_type()
            .to_string()
            .starts_with("float64"),
        "parity/f64 must be stored as float64"
    );
}

/// Coordinates are exempt from the data rule
/// (`SPEC-rust-core.md` #12 / `SPEC-convert.md` rev U #13): `align`
/// requires `lat`/`lon` bit-identical, so they stay `float64` even in
/// a store whose data is `float32`.
#[test]
fn coordinates_stay_float64_in_the_f32_store() {
    let store = open_dataset(&DatasetRef {
        path: fixture("parity/f32/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f32/ref");
    assert_eq!(store.lat.len(), 10);
    let f64_store = open_dataset(&DatasetRef {
        path: fixture("parity/f64/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f64/ref");
    for (a, b) in store.lat.iter().zip(&f64_store.lat) {
        assert_eq!(a.to_bits(), b.to_bits(), "lat must be bit-identical");
    }
}

/// The read path itself: identical bytes-in, identical `f64`-out.
#[test]
fn f32_and_f64_stores_read_to_bit_identical_values() {
    let a = open_dataset(&DatasetRef {
        path: fixture("parity/f32/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f32/ref")
    .read_full()
    .expect("read f32 store");
    let b = open_dataset(&DatasetRef {
        path: fixture("parity/f64/ref"),
        variable: "soil_moisture".to_string(),
    })
    .expect("open parity/f64/ref")
    .read_full()
    .expect("read f64 store");
    assert_eq!(a.len(), b.len());
    for (i, (x, y)) in a.iter().zip(&b).enumerate() {
        assert_eq!(
            x.to_bits(),
            y.to_bits(),
            "element {i}: f32 store read as {x}, f64 store read as {y}"
        );
    }
}

/// **The claim itself.** Every pairwise metric, over the whole run, is
/// bit-identical between the two stores.
#[test]
fn all_pairwise_metrics_are_bit_identical_across_dtypes() {
    let out32 = run(&cfg("f32")).expect("run on f32 store");
    let out64 = run(&cfg("f64")).expect("run on f64 store");

    assert_eq!(out32.summary.n_pixels, out64.summary.n_pixels);
    assert_eq!(out32.pairwise.len(), out64.pairwise.len());
    assert_eq!(out32.summary.error_pixels, 0, "f32 run should be clean");
    assert_eq!(out64.summary.error_pixels, 0, "f64 run should be clean");

    // Guard against a vacuous comparison: a constant series would make
    // every metric NaN, and NaN != NaN would make the loop below fail
    // for reasons unrelated to dtype. Assert real finite values exist.
    let finite = out32.pairwise.iter().filter(|v| v.is_finite()).count();
    assert!(
        finite > out32.pairwise.len() / 2,
        "expected mostly-finite metrics, got {finite}/{}",
        out32.pairwise.len()
    );

    for (i, (x, y)) in out32.pairwise.iter().zip(&out64.pairwise).enumerate() {
        assert_eq!(
            x.to_bits(),
            y.to_bits(),
            "pairwise metric {i}: f32 store gave {x}, f64 store gave {y}"
        );
    }
}
