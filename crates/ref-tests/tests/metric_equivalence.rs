//! Per-metric equivalence tests (SPEC-ref-tests.md § "1.
//! Metric equivalence (Rust-side, per-metric)").
//!
//! For every metric in `PAIRWISE_METRICS`, `TCOL_METRICS`,
//! and `STABILITY_METRICS`, run the metric in `rust-core` and
//! in `neo_qa4raster`'s PyTorch path on the same committed
//! fixture data, and assert the rust-core result lies within
//! the per-metric tolerance from `crates/ref-tests/src/
//! tolerance.rs`.
//!
//! Reference values come from `fixtures/expected/*.npy`,
//! committed to the repo and regenerated only when a metric
//! or fixture changes (`scripts/build_references.py`).
//!
//! ## NaN-aware comparison
//!
//! Several metrics in the schema are not finite on every
//! input — `pearson_r` returns `NaN` when either series has
//! zero variance, `nash_sutcliffe` returns `NaN` when the
//! reference is constant, etc. Both implementations agree on
//! when these metrics fail; the reference value carries that
//! `NaN` signal. The comparison function
//! [`assert_close_or_both_nan`] accepts a (rust, reference)
//! pair where:
//!
//! - both finite → within `tolerance_for(metric)`;
//! - both `NaN` → equal (the metric failed in the same way);
//! - one `NaN`, one finite → fail with a diagnostic.
//!
//! This pins the "did the metric fail?" contract as well as
//! the "did the metric produce the right answer?" contract.
//! Drift in either direction fails the test.
//!
//! ## Test scope
//!
//! This file covers all 13 `PAIRWISE_METRICS`, all 3
//! `TCOL_METRICS`, and all 3 `STABILITY_METRICS`. Each metric
//! gets its own test for an explicit failure trace; a
//! single-parametrised test would bundle the diagnostics but
//! bury which metric drifted.

use std::path::PathBuf;

use ref_tests::fixtures::AlignedFixture;
use ref_tests::tolerance::tolerance_for;
use rust_core::metrics::pairwise as pairwise_kernels;
use rust_core::metrics::stability::{mean, theil_sen_per_decade};
use rust_core::metrics::tcol as tcol_kernels;

const EXPECTED_DIR: &str = "fixtures/expected";

/// Resolve `crates/ref-tests/fixtures/expected/<name>.npy`
/// relative to this test binary's crate root (`CARGO_MANIFEST_DIR`
/// is the directory holding `crates/ref-tests/Cargo.toml`).
/// Panics with a clear message if the path doesn't exist — the
/// per-metric test that triggered the panic is much more useful
/// than a generic "io error" inside the npy reader.
fn expected_path(name: &str) -> PathBuf {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join(EXPECTED_DIR)
        .join(format!("{name}.npy"));
    if !p.is_file() {
        panic!(
            "missing reference value at {} — run `python scripts/build_references.py` \
             and commit the regenerated .npy files (SPEC-ref-tests.md § Reference \
             Value Workflow).",
            p.display(),
        );
    }
    p
}

/// Load a 1-D f64 npy file as `Vec<f64>`.
fn load_expected_1d(name: &str) -> Vec<f64> {
    let raw = std::fs::read(expected_path(name)).expect("read npy bytes");
    let parsed = parse_npy_f64(&raw).expect("parse npy");
    let expected_len: usize = parsed_shape_len(&parsed.shape);
    let flat = parsed.into_flat();
    assert_eq!(
        flat.len(),
        expected_len,
        "npy {} has length {} (expected {expected_len})",
        expected_path(name).display(),
        flat.len(),
    );
    flat
}

/// Load a 2-D `(N, M)` f64 npy file as row-major
/// `Vec<Vec<f64>>` of shape `[N][M]`.
fn read_npy_2d(path: &std::path::Path, n_rows: usize, n_cols: usize) -> Vec<Vec<f64>> {
    let raw = std::fs::read(path).expect("read npy bytes");
    let parsed = parse_npy_f64(&raw).expect("parse npy");
    let flat = parsed.into_flat();
    assert_eq!(
        flat.len(),
        n_rows * n_cols,
        "npy at {} has length {} (expected {} = {} * {})",
        path.display(),
        flat.len(),
        n_rows * n_cols,
        n_rows,
        n_cols,
    );
    let mut rows = Vec::with_capacity(n_rows);
    for r in 0..n_rows {
        rows.push(flat[r * n_cols..(r + 1) * n_cols].to_vec());
    }
    rows
}

/// Tiny purpose-built NumPy v1 `.npy` parser. Supports
/// little-endian f64 data with arbitrary shape; rejects
/// anything else with a clear error.
///
/// NumPy v1 header layout (see
/// https://numpy.org/doc/stable/reference/generated/numpy.lib.format.html):
///
/// ```text
/// bytes  0..6    : magic `\x93NUMPY`
/// bytes  6..8    : major, minor version (we expect 1, 0)
/// bytes  8..10   : header_len (little-endian u16)
/// bytes 10..(10+header_len) : ASCII header dict literal
/// bytes (10+header_len)..    : raw data, row-major C order
/// ```
///
/// We avoid pulling in a dedicated npy crate (e.g. `npy-rs`)
/// for ~30 lines of well-specified parsing — the format
/// spec is stable and our use case is read-only f64.
struct ParsedNpy {
    /// Shape (e.g. `[N]` or `[N, M]`).
    shape: Vec<usize>,
    /// Raw payload bytes (little-endian f64).
    data: Vec<u8>,
}

impl ParsedNpy {
    fn into_flat(self) -> Vec<f64> {
        // SAFETY: `data` is the f64 payload we just parsed
        // out of the npy header; every 8-byte chunk is a
        // valid IEEE-754 f64 on every platform zarrs supports.
        let n = self.data.len() / 8;
        let mut out = Vec::with_capacity(n);
        for chunk in self.data.chunks_exact(8) {
            let bytes: [u8; 8] = chunk.try_into().expect("8-byte chunk");
            out.push(f64::from_le_bytes(bytes));
        }
        out
    }
}

fn parsed_shape_len(shape: &[usize]) -> usize {
    shape.iter().product()
}

fn parse_npy_f64(raw: &[u8]) -> Result<ParsedNpy, String> {
    if raw.len() < 10 {
        return Err(format!("npy too short: {} bytes", raw.len()));
    }
    if &raw[0..6] != b"\x93NUMPY" {
        return Err(format!(
            "npy magic mismatch: expected 0x93NUMPY, got {:?}",
            &raw[0..6],
        ));
    }
    let major = raw[6];
    let minor = raw[7];
    if major != 1 || minor != 0 {
        return Err(format!(
            "npy version mismatch: expected v1.0, got v{major}.{minor}"
        ));
    }
    let header_len = u16::from_le_bytes([raw[8], raw[9]]) as usize;
    let header_start = 10;
    let header_end = header_start + header_len;
    if raw.len() < header_end {
        return Err("npy truncated before header end".to_string());
    }
    let header = std::str::from_utf8(&raw[header_start..header_end])
        .map_err(|e| format!("npy header not utf-8: {e}"))?;

    // Pull `descr` and `shape` out of the dict literal. We
    // intentionally match a strict subset of the spec — every
    // npy file `numpy.save` writes is a single dict literal
    // with quoted ASCII keys, and our reference scripts use
    // the default `np.save` output.
    let after_descr = header
        .split_once("'descr':")
        .or_else(|| header.split_once("\"descr\":"))
        .ok_or("npy header missing descr")?
        .1;
    let descr_token: String = after_descr
        .chars()
        .skip_while(|c| matches!(c, ' ' | ':' | '\'' | '"'))
        .take_while(|c| *c != '\'' && *c != '"' && *c != ',')
        .collect();
    // Our reference script writes default f64 ndarrays:
    // descr is `<f8` (little-endian f64).
    if descr_token != "<f8" {
        return Err(format!(
            "npy descr {descr_token:?} not supported; expected \"<f8\" (little-endian f64)"
        ));
    }
    let after_shape = header
        .split_once("'shape':")
        .or_else(|| header.split_once("\"shape\":"))
        .ok_or("npy header missing shape")?
        .1;
    let open = after_shape.find('(').ok_or("npy shape missing `(`")?;
    let close = after_shape.find(')').ok_or("npy shape missing `)`")?;
    let inner = &after_shape[open + 1..close];
    let dims: Vec<usize> = if inner.trim().is_empty() {
        // `()` ⇒ 0-D scalar. We don't use this.
        Vec::new()
    } else {
        inner
            .split(',')
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .map(|s| {
                s.parse::<usize>()
                    .map_err(|e| format!("npy shape dim {s:?} not usize: {e}"))
            })
            .collect::<Result<_, _>>()?
    };

    let data = raw[header_end..].to_vec();
    Ok(ParsedNpy { shape: dims, data })
}

/// NaN-aware equivalence check used by every per-metric test
/// below.
#[track_caller]
fn assert_close_or_both_nan(metric: &str, ours: f64, reference: f64) {
    let (abs_tol, rel_tol) = tolerance_for(metric);
    match (ours.is_nan(), reference.is_nan()) {
        (true, true) => {
            // Both implementations agree the metric failed on
            // this input. Documented contract: matching NaN ==
            // matching failure mode.
        }
        (false, true) => panic!(
            "{metric}: rust-core returned {ours} but reference is NaN — the metric \
             succeeded in rust-core where it failed in neo_qa4raster; investigate \
             which input the two diverge on."
        ),
        (true, false) => panic!(
            "{metric}: rust-core returned NaN but reference is {reference} — the \
             metric succeeded in neo_qa4raster where it failed in rust-core; this \
             is the classic 'input has NaN/zero-variance' divergence."
        ),
        (false, false) => {
            // Pass if EITHER the absolute or relative bound
            // is satisfied. Per AGENTS.md "Always: Pin to
            // pytesmo semantics": "Numerical tolerance: 1e-6
            // absolute or 1e-9 relative for floating-point
            // metrics" — the `or` is what the spec means.
            // (`assert_abs_diff_eq!` alone is wrong for large
            // finite values like `mad` ≈ 0.05 where the
            // relative diff is the binding constraint.)
            let diff = (ours - reference).abs();
            let denom = reference.abs().max(1e-300);
            let rel = diff / denom;
            if diff > abs_tol && rel > rel_tol {
                panic!(
                    "{metric}: rust-core {ours} vs reference {reference}; \
                     |diff| = {diff:.3e} (abs_tol = {abs_tol:.3e}), \
                     rel = {rel:.3e} (rel_tol = {rel_tol:.3e})"
                );
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Test fixture loader — opens the committed pair-aligned zarr.
// ---------------------------------------------------------------------------

fn fixture() -> AlignedFixture {
    AlignedFixture::open_tiny().expect("tiny_synthetic fixture should open")
}

// ---------------------------------------------------------------------------
// PAIRWISE_METRICS — 13 tests, one per schema entry.
// ---------------------------------------------------------------------------

#[test]
fn pearson_r_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("pearson_r");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::pearson_r(ref_col, cmp_col);
        assert_close_or_both_nan("pearson_r", ours, reference[p]);
    }
}

#[test]
fn spearman_r_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("spearman_r");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::spearman_r(ref_col, cmp_col);
        assert_close_or_both_nan("spearman_r", ours, reference[p]);
    }
}

#[test]
fn kendall_tau_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("kendall_tau");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::kendall_tau(ref_col, cmp_col);
        assert_close_or_both_nan("kendall_tau", ours, reference[p]);
    }
}

#[test]
fn bias_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("bias");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::bias(ref_col, cmp_col);
        assert_close_or_both_nan("bias", ours, reference[p]);
    }
}

#[test]
fn rmsd_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("rmsd");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::rmsd(ref_col, cmp_col);
        assert_close_or_both_nan("rmsd", ours, reference[p]);
    }
}

#[test]
fn ubrmsd_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("ubrmsd");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::ubrmsd(ref_col, cmp_col);
        assert_close_or_both_nan("ubrmsd", ours, reference[p]);
    }
}

#[test]
fn mse_decomposition_matches_neo_qa4raster() {
    let fx = fixture();
    let n = fx.n_pixels();
    let reference = read_npy_2d(&expected_path("mse_decomposition"), n, 4);
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::mse_decomposition(ref_col, cmp_col);
        for k in 0..4 {
            assert_close_or_both_nan("mse_decomposition", ours[k], reference[p][k]);
        }
    }
}

#[test]
fn nrmsd_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("nrmsd");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::nrmsd(ref_col, cmp_col);
        assert_close_or_both_nan("nrmsd", ours, reference[p]);
    }
}

#[test]
fn aad_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("aad");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::aad(ref_col, cmp_col);
        assert_close_or_both_nan("aad", ours, reference[p]);
    }
}

#[test]
fn mad_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("mad");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::mad(ref_col, cmp_col);
        assert_close_or_both_nan("mad", ours, reference[p]);
    }
}

#[test]
fn msd_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("msd");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::msd(ref_col, cmp_col);
        assert_close_or_both_nan("msd", ours, reference[p]);
    }
}

#[test]
fn nash_sutcliffe_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("nash_sutcliffe");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::nash_sutcliffe(ref_col, cmp_col);
        assert_close_or_both_nan("nash_sutcliffe", ours, reference[p]);
    }
}

#[test]
fn index_of_agreement_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("index_of_agreement");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let ours = pairwise_kernels::index_of_agreement(ref_col, cmp_col);
        assert_close_or_both_nan("index_of_agreement", ours, reference[p]);
    }
}

// ---------------------------------------------------------------------------
// TCOL_METRICS — 3 tests, one per schema entry. Reference shape (N,).
// ---------------------------------------------------------------------------
//
// The committed fixture has only one comparison column; the
// streaming runner's tcol block runs only when `n_comparisons
// >= 2`. We synthesize a synthetic second comparison
// (the comparison column rolled by one row) so the tcol
// kernel has three series to consume. The reference values
// in `fixtures/expected/tcol_*.npy` were computed against the
// same synthetic triple (see scripts/build_references.py).
//
// The committed `.npy` files are 1-D `(N,)`: the per-metric ref
// `tcol_compute` returns the `ref_ind = 0` projection (ADR-0030), so
// each pixel's golden value corresponds to dataset slot
// `TCOL_REF_IND` of the kernel's `(N, 3)` triple. The other two slots
// are not covered by the committed reference — see the
// `TODO(regen-output-shape)` notes in `scripts/build_references.py`
// and `crates/rust-core/tests/generate_expected.py`.

/// Index of the dataset the committed tcol goldens encode. The
/// per-metric ref computes the triple for the reference series, which
/// is dataset 0 of `tcol(reference, cmp1, cmp2, ref_ind)`.
const TCOL_REF_IND: usize = 0;

#[test]
fn tcol_snr_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("tcol_snr");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let mut cmp_b = cmp_col.clone();
        cmp_b.rotate_right(1);
        let ours = tcol_kernels::tcol(ref_col, cmp_col, &cmp_b, TCOL_REF_IND).snr;
        assert_close_or_both_nan("snr", ours[TCOL_REF_IND], reference[p]);
    }
}

#[test]
fn tcol_err_std_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("tcol_err_std");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let mut cmp_b = cmp_col.clone();
        cmp_b.rotate_right(1);
        let ours = tcol_kernels::tcol(ref_col, cmp_col, &cmp_b, TCOL_REF_IND).err_std_scaled;
        assert_close_or_both_nan("err_std", ours[TCOL_REF_IND], reference[p]);
    }
}

#[test]
fn tcol_beta_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("tcol_beta");
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let mut cmp_b = cmp_col.clone();
        cmp_b.rotate_right(1);
        let ours = tcol_kernels::tcol(ref_col, cmp_col, &cmp_b, TCOL_REF_IND).beta;
        assert_close_or_both_nan("beta", ours[TCOL_REF_IND], reference[p]);
    }
}

// ---------------------------------------------------------------------------
// STABILITY_METRICS — 3 tests, one per schema entry.
//
// Stability metrics follow the same theil-sen semantics the
// streaming runner uses; we drive them directly through the
// `theil_sen_per_decade` helper rather than the streaming
// block so the test stays focused on the kernel. The
// reference values come from `scripts/build_references.py`.
// ---------------------------------------------------------------------------

#[test]
fn stability_bulk_slope_r_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("stability_bulk_slopeR");
    // The fixture's time axis is a daily cadence starting at
    // the Unix epoch; build a fractional-year axis the same
    // way `DatasetStore::decode_years` does.
    let years: Vec<f64> = fx
        .time_ns
        .iter()
        .map(|&t| 1970.0 + (t as f64) / 1.0e9 / 31_557_600.0)
        .collect();
    for (p, ref_col) in fx.reference.iter().enumerate() {
        let ours = theil_sen_per_decade(ref_col, &years);
        assert_close_or_both_nan("bulk|slopeR", ours, reference[p]);
    }
}

#[test]
fn stability_bulk_slope_bias_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("stability_bulk_slopeBIAS");
    let years: Vec<f64> = fx
        .time_ns
        .iter()
        .map(|&t| 1970.0 + (t as f64) / 1.0e9 / 31_557_600.0)
        .collect();
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let bias_series: Vec<f64> = ref_col
            .iter()
            .zip(cmp_col.iter())
            .map(|(a, b)| a - b)
            .collect();
        let ours = theil_sen_per_decade(&bias_series, &years);
        assert_close_or_both_nan("bulk|slopeBIAS", ours, reference[p]);
    }
}

#[test]
fn stability_bulk_slope_urmsd_matches_neo_qa4raster() {
    let fx = fixture();
    let reference = load_expected_1d("stability_bulk_slopeurmsd");
    let years: Vec<f64> = fx
        .time_ns
        .iter()
        .map(|&t| 1970.0 + (t as f64) / 1.0e9 / 31_557_600.0)
        .collect();
    for (p, (ref_col, cmp_col)) in fx.reference.iter().zip(fx.comparison.iter()).enumerate() {
        let bias_series: Vec<f64> = ref_col
            .iter()
            .zip(cmp_col.iter())
            .map(|(a, b)| a - b)
            .collect();
        let baseline = mean(&bias_series);
        let urmsd_series: Vec<f64> = bias_series.iter().map(|d| (d - baseline).powi(2)).collect();
        let ours = theil_sen_per_decade(&urmsd_series, &years);
        assert_close_or_both_nan("bulk|slopeurmsd", ours, reference[p]);
    }
}
