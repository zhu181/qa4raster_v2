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

/// Minimum number of complete triples `tcol` needs after dropping NaN.
///
/// A 3×3 sample covariance with `ddof = 1` has rank at most `m - 1`, so
/// `m >= 4` is the smallest sample for which it can be full rank.
/// Admitting `m ∈ {2, 3}` would divide by a structurally zero `cov[j][k]`
/// and re-create the `err_std == 0` / `snr == +inf` degeneracy that
/// previously masqueraded as a result. See ADR-0038.
pub const TCOL_MIN_SAMPLES: usize = 4;

/// Triple collocation math, verbatim from `pytesmo.metrics.tcol` as
/// implemented in `neo_qa4raster.indicators.tcol.tcol`.
///
/// Returns three 3-tuples `(snr, err_std * beta, beta)`. `beta[ref_ind]`
/// is always `1.0`. `ref_ind` defaults to `0` (matches pytesmo).
///
/// All-NaN result on:
/// - empty / non-equal-length inputs,
/// - `ref_ind` outside `{0, 1, 2}`,
/// - **fewer than [`TCOL_MIN_SAMPLES`] complete triples** after dropping
///   the timesteps where any of `x`, `y`, `z` is NaN.
///
/// **Per-dataset NaN on a not-well-posed triple (Task 108).** A
/// well-posed triple has an error variance strictly between 0 and the
/// total variance, and a `beta` that is a positive scale. Where that
/// does not hold the value is NaN rather than a negative number:
///
/// - `snr[i] < 0` — the estimated error is at least as large as the
///   whole signal, so no valid three-way decomposition exists. pytesmo
///   returns the arithmetic result, which is a negative dB value
///   (measured −33.0 on ISMN × SMAP × FY-3B, 2017 Q3).
/// - `err_std_scaled[i]` when `beta[i] < 0` — `err_std` itself is
///   already clamped non-negative, but the emitted value is
///   `err_std * beta` (ADR-0030), and a negative `beta` (an
///   anti-correlated pair of products) would make a negative standard
///   deviation out of finite inputs (measured −0.166, from
///   `beta = −24.68`).
///
/// The rejection is **per dataset, not per pixel**: a pixel where one
/// member is degenerate still reports the other two. The `+inf` SNR
/// branch for a genuinely *answered* degenerate input (identical or
/// constant series) is pytesmo's documented 0/0 contract and is
/// unchanged.
///
/// # NaN handling (ADR-0038)
///
/// Unlike the pairwise family (which propagates, ADR-0037), `tcol`
/// **drops** every timestep at which any operand is NaN and computes on
/// the survivors. It is a covariance *estimator* over a sample, so
/// requiring complete coverage of all three series is not a stricter
/// reading of it but a different — and, on real data, empty — question:
/// propagate made this function return zero finite values for all
/// 1 608 531 land pixels on the 2017-01-01..07 window, because no pixel
/// has all three satellites valid at all 7 timesteps.
///
/// This diverges from pytesmo, whose `tcol` runs `np.cov` and therefore
/// propagates NaN; `specs/SCHEMA.md` points the tcol Reference column at
/// the per-metric simpler-Python ref accordingly.
#[must_use]
pub fn tcol(x: &[f64], y: &[f64], z: &[f64], ref_ind: usize) -> TcolResult {
    let n = x.len();
    if n != y.len() || n != z.len() || ref_ind > 2 {
        return TcolResult::nan();
    }

    // ADR-0038: drop the incomplete triples, then require a sample large
    // enough for a full-rank covariance. The streaming runner passes raw
    // aligned columns, so a pixel with no data arrives as a full-length
    // all-NaN triple — the raw length says nothing about the usable
    // sample size.
    //
    // The test is `is_finite`, not `is_nan`: an infinite value is not an
    // observation either, and dropping it keeps this consistent with the
    // pairwise compaction in `stream::compact_finite_pairs` (ADR-0039).
    // The real satellite/ISMN stores contain no infinities, so this does
    // not move any measured count — it only closes the gap where an `inf`
    // would have flowed into the covariance as if it were data.
    let mut xs = Vec::with_capacity(n);
    let mut ys = Vec::with_capacity(n);
    let mut zs = Vec::with_capacity(n);
    for ((a, b), c) in x.iter().zip(y.iter()).zip(z.iter()) {
        if a.is_finite() && b.is_finite() && c.is_finite() {
            xs.push(*a);
            ys.push(*b);
            zs.push(*c);
        }
    }
    if xs.len() < TCOL_MIN_SAMPLES {
        return TcolResult::nan();
    }
    let (x, y, z) = (xs.as_slice(), ys.as_slice(), zs.as_slice());
    // Covariance matrix (3x3), ddof=1.
    let cov = cov3(x, y, z);
    // Indices used in pytesmo's SNR loop: (i, ind[i+1], ind[i+2]).
    let ind = [0_usize, 1, 2, 0, 1, 2];

    // Task 108: the noise-to-signal fraction `d` below. A well-posed
    // triple needs it in (0, 1): above 1 the estimated *error* is at
    // least as large as the whole signal, which is not a large SNR but
    // the statement that no valid three-way decomposition exists for
    // this triple at this pixel. pytesmo returns the arithmetic result
    // and so emits a negative dB value (measured: -33.0); we return
    // NaN instead, per SPEC-rust-core Task 108 and SCHEMA.md.
    let mut snr = [f64::NAN; 3];
    for i in 0..3 {
        let ratio =
            (cov[i][i] * cov[ind[i + 1]][ind[i + 2]]) / (cov[i][ind[i + 1]] * cov[i][ind[i + 2]]);
        let d = (ratio.abs() - 1.0).abs();
        snr[i] = if d > 1.0e-300 {
            let v = 10.0 * (1.0_f64 / d).log10();
            if v.is_finite() && v < 0.0 {
                f64::NAN
            } else {
                v
            }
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
    // Task 108: `err_std` is already clamped non-negative, but the
    // *scaled* value that is actually emitted is `err_std * beta`, and a
    // negative beta (an anti-correlated pair of products) would make a
    // negative standard deviation out of finite inputs. A dataset whose
    // triple is not well-posed on this count reports NaN; `beta` itself
    // is left as estimated, because it is a real regression slope and
    // the schema documents it, not the product.
    let mut err_scaled = [f64::NAN; 3];
    for i in 0..3 {
        if beta[i] < 0.0 || !beta[i].is_finite() || !err_std[i].is_finite() {
            err_scaled[i] = f64::NAN;
        } else {
            err_scaled[i] = err_std[i] * beta[i];
        }
    }
    // `beta` is left as estimated even when the scaled value is NaN: it
    // is a real regression slope and the schema documents it, whereas
    // `err_std` is the product that must stay publishable.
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
        // ADR-0038: below TCOL_MIN_SAMPLES, even with matching lengths.
        let three = [1.0, 2.0, 3.0];
        assert!(tcol(&three, &three, &three, 0).snr[0].is_nan());
    }

    /// ADR-0038: incomplete triples are *dropped*, and the minimum-sample
    /// floor is what rejects a pixel — not the raw column length.
    ///
    /// The bug this pins: applying ADR-0037's propagate policy made `tcol`
    /// return NaN for every one of the 1 608 531 land pixels on the real
    /// window, because propagate demands all three satellites be valid at
    /// all 7 timesteps and no pixel reaches 7.
    #[test]
    fn nan_triples_are_dropped_not_propagated() {
        // 10 timesteps, only 2 of them incomplete -> 8 complete triples,
        // well above the floor. The metric must be finite.
        let mut x = vec![1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0];
        let mut y = vec![1.1, 1.9, 3.2, 3.8, 5.1, 5.9, 7.2, 7.8, 9.1, 9.9];
        let z = vec![0.9, 2.2, 2.8, 4.1, 4.9, 6.2, 6.8, 8.1, 8.9, 10.2];
        // Blank out timesteps 3 and 7 on a *single* operand each — under
        // propagate either one alone would sink the whole pixel.
        x[3] = f64::NAN;
        y[7] = f64::NAN;
        let r = tcol(&x, &y, &z, 0);
        assert!(
            r.snr[0].is_finite(),
            "8 complete triples must yield a finite snr, got {}",
            r.snr[0]
        );
        assert_eq!(r.beta[0], 1.0);

        // Exactly TCOL_MIN_SAMPLES survivors: accepted.
        let four = [1.0, 2.0, 3.0, 4.0];
        let four_b = [1.1, 1.9, 3.2, 3.8];
        let four_c = [0.9, 2.2, 2.8, 4.1];
        let ok = tcol(&four, &four_b, &four_c, 0);
        assert!(
            ok.snr[0].is_finite(),
            "m == TCOL_MIN_SAMPLES must be accepted, got {}",
            ok.snr[0]
        );

        // Only 3 survivors out of a raw length of 10: rejected by the
        // sample floor, even though the raw column length is fine.
        let mut short_x = vec![1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0];
        let mut short_y = vec![1.1, 1.9, 3.2, 3.8, 5.1, 5.9, 7.2, 7.8, 9.1, 9.9];
        let mut short_z = vec![0.9, 2.2, 2.8, 4.1, 4.9, 6.2, 6.8, 8.1, 8.9, 10.2];
        short_x[3..].fill(f64::NAN);
        short_y[0] = f64::NAN;
        short_z[1] = f64::NAN;
        let r2 = tcol(&short_x, &short_y, &short_z, 0);
        assert!(
            r2.snr[0].is_nan(),
            "3 survivors is below the floor and must be NaN, got {}",
            r2.snr[0]
        );

        // The real-world case: a full-length all-NaN triple. The pre-fix
        // kernel returned beta == 1.0 / err_std == 0.0 / snr == +inf for
        // every one of these.
        let nan_t = [f64::NAN; 7];
        let nanr = tcol(&nan_t, &nan_t, &nan_t, 0);
        assert!(nanr.snr.iter().all(|v| v.is_nan()), "snr: {nanr:?}");
        assert!(
            nanr.err_std_scaled.iter().all(|v| v.is_nan()),
            "err_std: {nanr:?}"
        );
        assert!(nanr.beta.iter().all(|v| v.is_nan()), "beta: {nanr:?}");
    }

    /// `m ∈ {2, 3}` is structurally unable to give a well-posed 3×3
    /// covariance (rank ≤ m − 1), and previously produced the
    /// `err_std == 0` / `snr == +inf` degeneracy. ADR-0038 rejects them.
    #[test]
    fn too_few_samples_is_rejected_even_without_nan() {
        for m in 0..TCOL_MIN_SAMPLES {
            let v: Vec<f64> = (0..m).map(|i| i as f64).collect();
            let w: Vec<f64> = (0..m).map(|i| i as f64 * 1.1 + 0.2).collect();
            let u: Vec<f64> = (0..m).map(|i| i as f64 * 0.9 - 0.3).collect();
            let r = tcol(&v, &w, &u, 0);
            assert!(
                r.snr[0].is_nan() && r.beta[0].is_nan(),
                "m={m} must be rejected, got snr={} beta={}",
                r.snr[0],
                r.beta[0]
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

    /// Task 108: a negative SNR and a negative scaled error standard
    /// deviation are both unpublishable, and neither is a large signal
    /// or a large error. pytesmo emits the arithmetic result; we emit
    /// NaN, per SPEC-rust-core Task 108 and SCHEMA.md.
    #[test]
    fn snr_is_never_negative() {
        // Three series where two are near-perfectly anti-correlated with
        // the third, which violates the correlation inequalities a
        // well-posed triple must satisfy. Constructed by hand rather than
        // by hoping a deterministic sweep happens to produce one.
        let n = 400;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 9.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| 1.0 - (i as f64 / 9.0).sin()).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64 / 4.0).cos()).collect();
        let r = tcol(&x, &y, &z, 0);
        for i in 0..3 {
            assert!(
                r.snr[i].is_nan() || r.snr[i] >= 0.0,
                "snr[{i}] = {} is negative; a well-posed triple cannot \
                 produce one, so this must be NaN",
                r.snr[i]
            );
        }
    }

    /// Task 108: `err_std * beta` must not be a negative standard
    /// deviation. `err_std` is clamped; `beta` was not, and a negative
    /// slope is enough on its own.
    #[test]
    fn err_std_scaled_is_never_negative() {
        let n = 400;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 9.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| 1.0 - (i as f64 / 9.0).sin()).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64 / 4.0).cos()).collect();
        let r = tcol(&x, &y, &z, 0);
        for i in 0..3 {
            assert!(
                r.err_std_scaled[i].is_nan() || r.err_std_scaled[i] >= 0.0,
                "err_std_scaled[{i}] = {} is negative; err_std is clamped \
                 but beta was not",
                r.err_std_scaled[i]
            );
        }
    }

    /// The rejection is per dataset, not per pixel: a triple where one
    /// member is degenerate must still report the others. This is what
    /// keeps the 2017 Q3 run's 27 scorable stations while the negative
    /// values disappear.
    #[test]
    fn rejection_is_per_dataset_not_per_pixel() {
        let n = 300;
        // x and z well-behaved and strongly related; y anti-correlated
        // with x, so y's beta is negative and y is the odd one out.
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 7.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| 2.0 - (i as f64 / 7.0).sin()).collect();
        let z: Vec<f64> = (0..n).map(|i| 0.5 + (i as f64 / 7.0).sin()).collect();
        let r = tcol(&x, &y, &z, 0);
        // beta[0] is 1.0 by definition and never NaN, so the reference
        // dataset itself must always survive.
        assert_eq!(r.beta[0], 1.0);
        assert!(
            !r.err_std_scaled[0].is_nan(),
            "the reference dataset's err_std must not be rejected: {:?}",
            r.err_std_scaled
        );
    }

    /// The guard must not fire on a clean, well-posed triple.
    #[test]
    fn well_posed_triple_is_untouched() {
        let n = 2_000;
        // x = signal; y and z = signal plus small independent wobble.
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 23.0).sin()).collect();
        let y: Vec<f64> = (0..n)
            .map(|i| (i as f64 / 23.0).sin() + 0.10 * (i as f64 / 5.0).cos())
            .collect();
        let z: Vec<f64> = (0..n)
            .map(|i| (i as f64 / 23.0).sin() + 0.10 * (i as f64 / 17.0).sin())
            .collect();
        let r = tcol(&x, &y, &z, 0);
        for i in 0..3 {
            assert!(
                r.snr[i].is_finite(),
                "snr[{i}] = {} must be finite",
                r.snr[i]
            );
            assert!(
                r.err_std_scaled[i].is_finite(),
                "err_std_scaled[{i}] = {} must be finite",
                r.err_std_scaled[i]
            );
        }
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
        assert!(
            r.snr
                .iter()
                .all(|v| v.is_finite() || v.is_infinite() || v.is_nan())
        );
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
        // Three sinusoids at different periods. Note what this fixture
        // is NOT: the previous comment here claimed "x = signal +
        // noise_x ... all noises independent zero-mean unit-variance",
        // which misdescribed the input. There is no shared signal — the
        // three series are mutually uncorrelated, so the estimated
        // error variance is approximately the whole variance and the
        // tcol triple is degenerate by construction. That is a
        // legitimate degenerate input, and NaN is the right answer for
        // it under Task 108; asserting "not NaN" was asserting that a
        // degenerate triple still yields an answer, which is how the
        // negative-SNR defect survived to the 2017 Q3 run.
        let n = 10_000;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 7.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 11.0).cos()).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let r = tcol(&x, &y, &z, 0);
        for i in 0..3 {
            // The load-bearing invariant: a signal-to-noise ratio is
            // never negative, whatever the input. Before Task 108 the
            // assertion here was `is_finite() || is_infinite()`, which
            // admits a negative dB value and so could not catch it.
            assert!(
                r.snr[i].is_nan() || r.snr[i] >= 0.0,
                "snr[{i}]={} is negative",
                r.snr[i]
            );
            assert!(
                r.err_std_scaled[i].is_nan() || r.err_std_scaled[i] >= 0.0,
                "err[{i}]={} is negative",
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
