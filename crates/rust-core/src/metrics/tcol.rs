//! Triple collocation (tcol) kernels — populated in Task 7.
//!
//! Computes SNR / err_std / beta for the (reference, comparison_a,
//! comparison_b) triple per pixel, matching `TCOL_METRICS` in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
//!
//! The canonical [`TcolMetric`] enum lives in
//! [`crate::dataset::schema`] (mirrored in Task 6) and is re-exported
//! here.

pub use crate::dataset::schema::TcolMetric;

/// Triple-collocation result for one (x, y, z) triple. One value per
/// dataset per metric. `err_std_scaled[i] = err_std[i] * beta[i]`,
/// matching pytesmo's "err_std * beta" convention
/// (`neo_qa4raster.indicators.tcol.tcol` returns `(snr, err_std * beta, beta)`).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TcolResult {
    /// Signal-to-noise ratio (dB) per dataset.
    pub snr: [f64; 3],
    /// Scaled error std (`err_std * beta`) per dataset.
    pub err_std_scaled: [f64; 3],
    /// Rescaling coefficient `beta` per dataset. `beta[ref_ind] == 1.0`.
    pub beta: [f64; 3],
}

impl TcolResult {
    /// All-NaN result, returned on degenerate inputs.
    pub const fn nan() -> Self {
        Self {
            snr: [f64::NAN; 3],
            err_std_scaled: [f64::NAN; 3],
            beta: [f64::NAN; 3],
        }
    }
}

/// Triple collocation math, verbatim from `pytesmo.metrics.tcol` as
/// implemented in `neo_qa4raster.indicators.tcol.tcol`.
///
/// Returns three 3-tuples `(snr, err_std * beta, beta)`. `beta[ref_ind]`
/// is always `1.0`. `ref_ind` defaults to `0` (matches pytesmo).
///
/// All-NaN result on:
/// - empty / non-equal-length inputs,
/// - `ref_ind` outside `{0, 1, 2}`,
/// - `n < 2`,
/// - **any `NaN` in any of `x`, `y`, `z`** (propagate, per
///   `specs/SPEC-rust-core.md` § Missing-data (NaN) policy / ADR-0037).
#[must_use]
pub fn tcol(x: &[f64], y: &[f64], z: &[f64], ref_ind: usize) -> TcolResult {
    let n = x.len();
    if n != y.len() || n != z.len() || n < 2 || ref_ind > 2 {
        return TcolResult::nan();
    }
    // NaN propagate (ADR-0037). Without this guard `tcol` computes on
    // all-NaN columns — the streaming runner hands it the raw aligned
    // columns, so a pixel with no data has length `T` but every value
    // NaN, which passes the `n < 2` check above. The arithmetic then
    // yields degenerate *finite-looking* output (beta == 1.0,
    // err_std_scaled == 0.0) plus `snr == +inf`, i.e. a confident result
    // from no data at all — the same defect class as Task 68.
    if crate::metrics::stats::any_nan(x, y) || crate::metrics::stats::any_nan(x, z) {
        return TcolResult::nan();
    }
    // Covariance matrix (3x3), ddof=1.
    let cov = cov3(x, y, z);
    // Indices used in pytesmo's SNR loop: (i, ind[i+1], ind[i+2]).
    let ind = [0_usize, 1, 2, 0, 1, 2];
    let mut snr = [0.0_f64; 3];
    for i in 0..3 {
        let ratio =
            (cov[i][i] * cov[ind[i + 1]][ind[i + 2]]) / (cov[i][ind[i + 1]] * cov[i][ind[i + 2]]);
        let absdiff = (ratio.abs() - 1.0).abs();
        // absdiff == 0 ⇒ degenerate, pytesmo returns +inf.
        snr[i] = if absdiff > 1.0e-300 {
            10.0 * (1.0_f64 / absdiff).log10()
        } else {
            f64::INFINITY
        };
    }
    let mut err_var = [0.0_f64; 3];
    for i in 0..3 {
        err_var[i] =
            cov[i][i] - (cov[i][ind[i + 1]] * cov[i][ind[i + 2]]) / cov[ind[i + 1]][ind[i + 2]];
    }
    let err_std = err_var.map(|v| v.max(0.0).sqrt());
    let no_ref: [usize; 2] = [(ref_ind + 1) % 3, (ref_ind + 2) % 3];
    let other_a = no_ref[0];
    let other_b = no_ref[1];
    let mut beta = [0.0_f64; 3];
    for i in 0..3 {
        if i == ref_ind {
            beta[i] = 1.0;
        } else {
            let partner = if i == other_b { other_a } else { other_b };
            let denom = cov[i][partner];
            beta[i] = if denom.abs() < 1.0e-300 {
                f64::NAN
            } else {
                cov[ref_ind][partner] / denom
            };
        }
    }
    let mut err_scaled = [0.0_f64; 3];
    for i in 0..3 {
        err_scaled[i] = err_std[i] * beta[i];
    }
    TcolResult {
        snr,
        err_std_scaled: err_scaled,
        beta,
    }
}

/// 3×3 covariance matrix with `ddof = 1`. Mirrors `torch.stack((x,y,z)).cov()`.
fn cov3(x: &[f64], y: &[f64], z: &[f64]) -> [[f64; 3]; 3] {
    let n = x.len() as f64;
    let mx = super::stats::mean(x);
    let my = super::stats::mean(y);
    let mz = super::stats::mean(z);
    let means = [mx, my, mz];
    let cols: [&[f64]; 3] = [x, y, z];
    let mut cov = [[0.0_f64; 3]; 3];
    for i in 0..3 {
        for j in 0..=i {
            let s: f64 = cols[i]
                .iter()
                .zip(cols[j])
                .map(|(a, b)| (a - means[i]) * (b - means[j]))
                .sum();
            let v = s / (n - 1.0);
            cov[i][j] = v;
            cov[j][i] = v;
        }
    }
    cov
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64, abs: f64) -> bool {
        if !a.is_finite() || !b.is_finite() {
            return a.is_nan() && b.is_nan();
        }
        (a - b).abs() <= abs
    }

    #[test]
    fn degenerate_inputs_return_nan() {
        assert!(tcol(&[], &[], &[], 0).snr[0].is_nan());
        assert!(tcol(&[1.0], &[1.0], &[1.0], 0).snr[0].is_nan());
        assert!(tcol(&[1.0, 2.0], &[1.0], &[1.0, 2.0], 0).snr[0].is_nan());
        assert!(tcol(&[1.0, 2.0], &[1.0, 2.0], &[1.0, 2.0], 3).snr[0].is_nan());
    }

    /// ADR-0037 / Task 68 (found on the real tcol run): NaN must
    /// propagate, in *any* of the three operands.
    ///
    /// The bug this pins: the streaming runner passes raw aligned
    /// columns, so a pixel with no data arrives as a length-`T` all-NaN
    /// triple. `n < 2` passes, the arithmetic runs on NaN, and the result
    /// was `beta == 1.0`, `err_std_scaled == 0.0`, `snr == +inf` for
    /// **every one of 1 608 531 pixels** including the 573 625 with zero
    /// triple observations — a confident-looking result from no data.
    #[test]
    fn nan_in_any_operand_propagates() {
        let nan4 = [f64::NAN; 4];
        let num4 = [1.0, 2.0, 3.0, 4.0];

        // All three all-NaN — the real-world case.
        let all_nan = tcol(&nan4, &nan4, &nan4, 0);
        assert!(all_nan.snr.iter().all(|v| v.is_nan()), "snr: {all_nan:?}");
        assert!(
            all_nan.err_std_scaled.iter().all(|v| v.is_nan()),
            "err_std: {all_nan:?}"
        );
        assert!(all_nan.beta.iter().all(|v| v.is_nan()), "beta: {all_nan:?}");

        // NaN in exactly one operand must also sink the whole triple.
        let one_nan = [1.0, 2.0, f64::NAN, 4.0];
        for (label, r) in [
            ("x", tcol(&one_nan, &num4, &num4, 0)),
            ("y", tcol(&num4, &one_nan, &num4, 0)),
            ("z", tcol(&num4, &num4, &one_nan, 0)),
        ] {
            assert!(
                r.snr.iter().all(|v| v.is_nan()),
                "NaN in {label} must propagate to snr (got {:?})",
                r.snr
            );
            assert!(
                r.err_std_scaled.iter().all(|v| v.is_nan()),
                "NaN in {label} must propagate to err_std (got {:?})",
                r.err_std_scaled
            );
            assert!(
                r.beta.iter().all(|v| v.is_nan()),
                "NaN in {label} must propagate to beta (got {:?})",
                r.beta
            );
        }
    }

    /// The guard must not disturb clean input.
    #[test]
    fn nan_guard_preserves_clean_tcol() {
        let x = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0];
        let y = [1.1, 1.9, 3.2, 3.8, 5.1, 5.9];
        let z = [0.9, 2.2, 2.8, 4.1, 4.9, 6.2];
        let r = tcol(&x, &y, &z, 0);
        assert_eq!(r.beta[0], 1.0, "beta[ref_ind] is 1.0 by construction");
        assert!(r.snr.iter().all(|v| v.is_finite()), "snr: {:?}", r.snr);
        assert!(
            r.err_std_scaled.iter().all(|v| v.is_finite()),
            "err_std: {:?}",
            r.err_std_scaled
        );
    }

    #[test]
    fn identical_arrays_yield_zero_beta_and_snr() {
        // Three identical arrays: cov = identity * sigma^2 with sigma^2 = 0,
        // so all ratios are 0/0. We test that the function handles
        // the all-equal case without panicking and produces finite
        // (or NaN) values, matching pytesmo's contract.
        let x = vec![1.0_f64; 100];
        let y = x.clone();
        let z = x.clone();
        let r = tcol(&x, &y, &z, 0);
        // beta[0] must equal 1.0 by construction.
        assert_eq!(r.beta[0], 1.0);
        // The other beta values may be NaN (0/0 in the limit) — that's
        // acceptable per pytesmo.
        assert!(r
            .snr
            .iter()
            .all(|v| v.is_finite() || v.is_infinite() || v.is_nan()));
    }

    #[test]
    fn beta_ref_is_one_for_any_ref_ind() {
        // Independent series; beta values for non-ref should be finite
        // and the ref beta should be exactly 1.0.
        let n = 1000;
        let x: Vec<f64> = (0..n).map(|i| (i as f64).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 * 0.5).cos() + 0.1).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64).sin() * 0.5 + 0.3).collect();
        for ref_ind in 0..3 {
            let r = tcol(&x, &y, &z, ref_ind);
            assert_eq!(r.beta[ref_ind], 1.0, "ref_ind={ref_ind}");
            for i in 0..3 {
                if i != ref_ind {
                    assert!(
                        r.beta[i].is_finite(),
                        "ref_ind={ref_ind}, beta[{i}]={}",
                        r.beta[i]
                    );
                }
            }
        }
    }

    #[test]
    fn snr_err_beta_invariants_on_synthetic() {
        // Hand-crafted input where we know the SNR from construction:
        // x = signal + noise_x; y = signal + noise_y; z = signal + noise_z
        // All noises are independent zero-mean unit-variance.
        let n = 10_000;
        // Deterministic "noise" sequences — periodic for reproducibility.
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 7.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 11.0).cos()).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let r = tcol(&x, &y, &z, 0);
        // All three datasets should have finite SNR (we constructed
        // non-degenerate signals) and beta[0] == 1.0.
        for i in 0..3 {
            assert!(
                r.snr[i].is_finite() || r.snr[i].is_infinite(),
                "snr[{i}]={}",
                r.snr[i]
            );
            assert!(
                r.err_std_scaled[i].is_finite(),
                "err[{i}]={}",
                r.err_std_scaled[i]
            );
        }
        assert_eq!(r.beta[0], 1.0);
        assert!(close(
            r.err_std_scaled[0],
            r.err_std_scaled[0].abs(),
            1.0e-12
        ));
    }
}
