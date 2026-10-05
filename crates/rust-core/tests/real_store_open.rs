//! Open a **real** `convert` store in the Rust kernel — Checkpoint C.
//!
//! Every other `rust-core` test opens a committed fixture, and every one
//! of those fixtures is written by `rust-core`'s own fixture builder.
//! That leaves the question Checkpoint C asks completely unasked: does
//! the kernel open a store that **`next_qa4raster_convert` actually
//! produced**?
//!
//! This matters more than it looks. The convert writer emits **zarr
//! v3** (zarr-python 3.4), and `open_variable_array` calls
//! `Array::open(store, "/")` on a **zarrs** store — a different
//! implementation, and the only place the two halves of this project
//! meet. A fixture written by the same library that reads it cannot
//! detect a format disagreement, and `SPEC-convert.md` rev U changed
//! the very layout (pass-suffixed arrays, `uint16` flags, sparse
//! `land_pixel_id`) that this reads.
//!
//! `#[ignore]`d so `cargo test` stays hermetic: this needs a store on
//! disk. Run it with
//!
//! ```text
//! Q4R_REAL_STORE=... cargo test -p rust-core --test real_store_open -- --ignored --nocapture
//! ```
//!
//! and point `Q4R_REAL_STORE` at a store built by `convert`.

use rust_core::api::DatasetRef;
use rust_core::dataset::reader::open_dataset;

fn real_store() -> Option<String> {
    std::env::var("Q4R_REAL_STORE")
        .ok()
        .filter(|s| !s.is_empty())
}

#[test]
#[ignore = "needs a real convert store; set Q4R_REAL_STORE"]
fn a_real_convert_store_opens_in_the_kernel() {
    let Some(path) = real_store() else {
        panic!("Q4R_REAL_STORE is not set");
    };
    let variable = std::env::var("Q4R_REAL_VARIABLE").unwrap_or_else(|_| "sm_am".to_string());

    // The question this file exists to answer: does the kernel open the
    // store at all? A zarr v2 assumption against a v3 store fails here,
    // before any data is touched.
    let store = open_dataset(&DatasetRef {
        path: path.clone().into(),
        variable: variable.clone(),
    })
    .unwrap_or_else(|e| panic!("open_dataset failed for {path} ({variable}): {e}"));

    assert_eq!(store.n_pixels, 1_608_531, "M09 land-pixel count changed");
    assert!(store.n_timesteps > 0, "store has no timesteps");
    assert_eq!(store.lat.len(), store.n_pixels as usize);
    assert_eq!(store.lon.len(), store.n_pixels as usize);
    assert_eq!(store.gpi.len(), store.n_pixels as usize);
    // `lat`/`lon` must be real coordinates, not fill.
    let lat_min = store.lat.iter().copied().fold(f64::INFINITY, f64::min);
    let lat_max = store.lat.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    assert!(
        (-90.0..=90.0).contains(&lat_min) && (-90.0..=90.0).contains(&lat_max),
        "latitude out of range: {lat_min}..{lat_max}"
    );

    // The sparse sidecar is what lets a consumer map sparse N back to a
    // pixel (rev D). A store with 1.6 M pixels and no sidecar would be
    // silently un-addressable.
    assert_eq!(
        store.land_pixel_id.len(),
        store.n_pixels as usize,
        "land_pixel_id sidecar is missing or the wrong length"
    );
    assert!(
        store.land_pixel_id.windows(2).all(|w| w[0] < w[1]),
        "land_pixel_ids must be strictly ascending"
    );
    println!(
        "opened {path}: T={} N={} variable={variable}",
        store.n_timesteps, store.n_pixels
    );
}

/// The static `(N,)` store is **not** readable by this kernel, and that
/// is the design — it has no `time` axis and no `(T, N)` variable, and
/// the kernel is the temporal metric runner.
///
/// Asserted anyway, because "refuses for the right reason" and "refuses
/// confusingly" are different outcomes. Someone who points the kernel at
/// the static store should be told which file is missing, not handed a
/// shape error from somewhere deep inside `open_variable_array`.
#[test]
#[ignore = "needs a real static store; set Q4R_REAL_STATIC"]
fn a_static_store_is_refused_because_it_has_no_time_axis() {
    let path = std::env::var("Q4R_REAL_STATIC")
        .expect("Q4R_REAL_STATIC is not set")
        .into();
    let result = open_dataset(&DatasetRef {
        path,
        variable: "EASE_row_index".to_string(),
    });
    let err = result.err().unwrap_or_else(|| {
        panic!("the kernel opened a static (N,) store; it has no time axis to run on")
    });
    let text = format!("{err}");
    println!("refused as expected: {text}");
    assert!(
        text.contains("time") || text.contains("variable"),
        "the error should name the missing piece, got: {text}"
    );
}
