//! Pairwise metric kernels — one function per entry in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py::PAIRWISE_METRICS`.
//!
//! Every function:
//! - takes `x: &[f64], y: &[f64]` of equal length `n`,
//! - returns `f64` (`mse_decomposition` returns `[f64; 4]`),
//! - returns `f64::NAN` on empty/short/zero-variance inputs,
//! - matches `neo_qa4raster` / pytesmo semantics to the `1e-6` / `1e-9`
//!   tolerance budget in `specs/SPEC-rust-core.md` § Acceptance criteria.
//!
//! These are pure functions: no allocation, no I/O. They run per-pixel
//! inside the streaming runner (Task 7d).
//!
//! The canonical [`PairwiseMetric`] enum lives in
//! [`crate::dataset::schema`]; it is re-exported here for ergonomics.

use super::stats;

/// Pearson product-moment correlation. `NaN` for `n < 2` or zero
/// variance. Identical to `neo_qa4raster.indicators.pairwise.pearson_r`.
#[must_use]
pub fn pearson_r(x: &[f64], y: &[f64]) -> f64 {
    stats::pearson_r(x, y)
}

/// Spearman rank correlation: Pearson on ranks. `NaN` for `n < 2`, for
/// zero rank variance, and — per `specs/SPEC-rust-core.md`
/// § Missing-data (NaN) policy — whenever any element of either input
/// is `NaN`.
///
/// The NaN guard **must** precede [`ranks`]. `ranks` detects ties with
/// `==`, and `NaN == NaN` is `false`, so a NaN is never grouped with
/// anything: it gets its own singleton rank group and is assigned a
/// distinct rank. An all-NaN column therefore ranks to `[1, 2, …, n]` on
/// *both* sides, and `pearson_r` on those ranks returns exactly `1.0` —
/// a perfect correlation computed from entirely missing data (Task 68).
#[must_use]
pub fn spearman_r(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n < 2 || super::stats::any_nan(x, y) {
        return f64::NAN;
    }
    // Rank via argsort of argsort (1-based, fractional-rank averaging
    // for ties). Matches torch.argsort(torch.argsort) + to(float64) in
    // the Python reference.
    let rx = ranks(x);
    let ry = ranks(y);
    stats::pearson_r(&rx, &ry)
}

/// Kendall τ-b rank correlation. `NaN` for `n < 2`.
#[must_use]
pub fn kendall_tau(x: &[f64], y: &[f64]) -> f64 {
    super::stats::kendall_tau(x, y)
}

/// Mean bias `mean(x - y)`. Returns `NaN` for empty input.
#[must_use]
pub fn bias(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mut sum = 0.0_f64;
    for i in 0..n {
        sum += x[i] - y[i];
    }
    sum / n as f64
}

/// Root-mean-square deviation. Matches `torch.sqrt((diff * diff).mean())`
/// for `n >= 1`.
#[must_use]
pub fn rmsd(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mut sum = 0.0_f64;
    for i in 0..n {
        let d = x[i] - y[i];
        sum += d * d;
    }
    (sum / n as f64).sqrt()
}

/// Unbiased RMSD: `sqrt(mean(((x - mx) - (y - my))^2))`. Equivalent to
/// `neo_qa4raster.indicators.pairwise._ubrmsd`.
#[must_use]
pub fn ubrmsd(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mx = stats::mean(x);
    let my = stats::mean(y);
    let mut sum = 0.0_f64;
    for i in 0..n {
        let d = (x[i] - mx) - (y[i] - my);
        sum += d * d;
    }
    (sum / n as f64).sqrt()
}

/// MSE decomposition `(mse, mse_corr, mse_bias, mse_var)`.
///
/// The component order is **pytesmo's** documented return order for
/// `pytesmo.metrics.pairwise.mse_decomposition` — see ADR-0033. It is
/// not the historical `neo_qa4raster` order (`mse, bias, var, corr`);
/// index 0 is the MSE under either convention, which is why the
/// divergence was invisible until the 4-tuple was compared slot by
/// slot.
///
/// The components satisfy `mse == mse_corr + mse_bias + mse_var`.
/// Returns all-NaN for empty input.
#[must_use]
pub fn mse_decomposition(x: &[f64], y: &[f64]) -> [f64; 4] {
    let n = x.len();
    if n != y.len() || n == 0 {
        return [f64::NAN; 4];
    }
    let mx = stats::mean(x);
    let my = stats::mean(y);
    let mut mse = 0.0_f64;
    let mut sx2 = 0.0_f64;
    let mut sy2 = 0.0_f64;
    let mut cov = 0.0_f64;
    for i in 0..n {
        let d = x[i] - y[i];
        mse += d * d;
        let dx = x[i] - mx;
        let dy = y[i] - my;
        sx2 += dx * dx;
        sy2 += dy * dy;
        cov += dx * dy;
    }
    mse /= n as f64;
    sx2 /= n as f64;
    sy2 /= n as f64;
    cov /= n as f64;
    let mse_bias = (mx - my).powi(2);
    let mse_var = (sx2.sqrt() - sy2.sqrt()).powi(2);
    let denom = (sx2 * sy2).sqrt();
    let mse_corr = if denom == 0.0 {
        f64::NAN
    } else {
        let r = cov / denom;
        2.0 * (sx2 * sy2).sqrt() * (1.0 - r)
    };
    [mse, mse_corr, mse_bias, mse_var]
}

/// Normalised RMSD: `rmsd(x, y) / (max([x, y]) - min([x, y]))`.
/// `NaN` when the range is zero.
#[must_use]
pub fn nrmsd(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mut lo = f64::INFINITY;
    let mut hi = f64::NEG_INFINITY;
    for i in 0..n {
        if x[i] < lo {
            lo = x[i];
        }
        if x[i] > hi {
            hi = x[i];
        }
        if y[i] < lo {
            lo = y[i];
        }
        if y[i] > hi {
            hi = y[i];
        }
    }
    let denom = hi - lo;
    if denom == 0.0 {
        return f64::NAN;
    }
    rmsd(x, y) / denom
}

/// Average absolute deviation `mean(|x - y|)`.
#[must_use]
pub fn aad(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mut sum = 0.0_f64;
    for i in 0..n {
        sum += (x[i] - y[i]).abs();
    }
    sum / n as f64
}

/// Median absolute deviation `median(|x - y|)`.
#[must_use]
pub fn mad(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    // Median-based, so NaN does not propagate on its own: `stats::median`
    // sorts, and a NaN comparator is never selected as the median. Guard
    // explicitly per SPEC-rust-core.md § Missing-data (NaN) policy.
    if n != y.len() || n == 0 || super::stats::any_nan(x, y) {
        return f64::NAN;
    }
    let mut diffs: Vec<f64> = x.iter().zip(y).map(|(a, b)| (a - b).abs()).collect();
    stats::median(&mut diffs)
}

/// Mean square deviation `mean((x - y)^2)` (i.e. `rmsd^2`).
#[must_use]
pub fn msd(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mut sum = 0.0_f64;
    for i in 0..n {
        let d = x[i] - y[i];
        sum += d * d;
    }
    sum / n as f64
}

/// Nash–Sutcliffe model efficiency:
/// `1 - sum((x - y)^2) / sum((x - mean(x))^2)`. `NaN` when the
/// denominator is zero.
#[must_use]
pub fn nash_sutcliffe(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mx = stats::mean(x);
    let mut num = 0.0_f64;
    let mut denom = 0.0_f64;
    for i in 0..n {
        let d = x[i] - y[i];
        num += d * d;
        let dx = x[i] - mx;
        denom += dx * dx;
    }
    if denom == 0.0 {
        f64::NAN
    } else {
        1.0 - num / denom
    }
}

/// Willmott (2011) index of agreement:
/// `1 - sum((x - y)^2) / sum((|y - mean(x)| + |x - mean(x)|)^2)`.
/// `NaN` when the denominator is zero.
#[must_use]
pub fn index_of_agreement(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n == 0 {
        return f64::NAN;
    }
    let mx = stats::mean(x);
    let mut num = 0.0_f64;
    let mut denom = 0.0_f64;
    for i in 0..n {
        let d = x[i] - y[i];
        num += d * d;
        let dy = (y[i] - mx).abs();
        let dx = (x[i] - mx).abs();
        denom += (dy + dx).powi(2);
    }
    if denom == 0.0 {
        f64::NAN
    } else {
        1.0 - num / denom
    }
}

// ---------------------------------------------------------------------------
// Internals
// ---------------------------------------------------------------------------

/// Compute the rank of each element of `x` (1-based), with fractional
/// ranks averaged across ties. Matches `scipy.stats.rankdata(method='average')`.
fn ranks(x: &[f64]) -> Vec<f64> {
    let n = x.len();
    let mut idx: Vec<usize> = (0..n).collect();
    idx.sort_by(|&a, &b| x[a].partial_cmp(&x[b]).unwrap_or(std::cmp::Ordering::Equal));
    let mut ranks = vec![0.0_f64; n];
    let mut i = 0_usize;
    while i < n {
        let mut j = i;
        while j + 1 < n && x[idx[j + 1]] == x[idx[i]] {
            j += 1;
        }
        // Average rank for ties in positions [i, j] inclusive.
        let avg = (i + j) as f64 / 2.0 + 1.0;
        for k in i..=j {
            ranks[idx[k]] = avg;
        }
        i = j + 1;
    }
    ranks
}

#[cfg(test)]
mod tests {
    //! Pure-function tests. Each metric has at least one identity case
    //! (x == x → known value), one hand-crafted case with a known
    //! scipy answer, and the NaN/short-input edge cases.

    use super::*;

    fn close(a: f64, b: f64, abs: f64, rel: f64) -> bool {
        if !a.is_finite() || !b.is_finite() {
            return a.is_nan() && b.is_nan();
        }
        let d = (a - b).abs();
        d <= abs || d <= rel * a.abs().max(b.abs())
    }

    #[test]
    fn pearson_r_identity() {
        let x = [1.0, 2.0, 3.0, 4.0, 5.0];
        assert!(close(pearson_r(&x, &x), 1.0, 1.0e-12, 1.0e-12));
        let y = [5.0, 4.0, 3.0, 2.0, 1.0];
        assert!(close(pearson_r(&x, &y), -1.0, 1.0e-12, 1.0e-12));
    }

    #[test]
    fn pearson_r_short_input_nan() {
        assert!(pearson_r(&[], &[]).is_nan());
        assert!(pearson_r(&[1.0], &[1.0]).is_nan());
        assert!(pearson_r(&[1.0, 2.0], &[1.0]).is_nan());
        // Zero variance.
        let flat = [3.0; 5];
        let y = [1.0, 2.0, 3.0, 4.0, 5.0];
        assert!(pearson_r(&flat, &y).is_nan());
    }

    #[test]
    fn spearman_r_identity() {
        let x = [1.0, 2.0, 3.0, 4.0, 5.0];
        assert!(close(spearman_r(&x, &x), 1.0, 1.0e-12, 1.0e-12));
        let y = [5.0, 4.0, 3.0, 2.0, 1.0];
        assert!(close(spearman_r(&x, &y), -1.0, 1.0e-12, 1.0e-12));
    }

    #[test]
    fn kendall_tau_identity() {
        let x = [1.0, 2.0, 3.0, 4.0, 5.0];
        assert!(close(kendall_tau(&x, &x), 1.0, 1.0e-12, 1.0e-12));
        let y = [5.0, 4.0, 3.0, 2.0, 1.0];
        assert!(close(kendall_tau(&x, &y), -1.0, 1.0e-12, 1.0e-12));
    }

    #[test]
    fn bias_identity_is_zero() {
        let x = [1.0, 2.0, 3.0, 4.0];
        assert_eq!(bias(&x, &x), 0.0);
        // mean(x - y) for x=[1,2,3,4], y=[2,4,6,8] = -2.5
        let y = [2.0, 4.0, 6.0, 8.0];
        assert_eq!(bias(&x, &y), -2.5);
    }

    #[test]
    fn rmsd_known_value() {
        // diffs = [-1, -2, -3, -4]; rmsd = sqrt(mean([1, 4, 9, 16]))
        // = sqrt(7.5) = 2.7386...
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        let want = 7.5_f64.sqrt();
        assert!((rmsd(&x, &y) - want).abs() < 1.0e-12);
    }

    #[test]
    fn ubrmsd_known_value() {
        // x = [1,2,3,4], y = [2,4,6,8]: mx=2.5, my=5.
        // (x-mx) - (y-my) = (1.5, 0.5, -0.5, -1.5); squared = (2.25, 0.25, 0.25, 2.25).
        // mean = 1.25; sqrt ≈ 1.11803...
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        let want = 1.25_f64.sqrt();
        assert!((ubrmsd(&x, &y) - want).abs() < 1.0e-12);
    }

    #[test]
    fn mse_decomposition_invariant() {
        // The components should sum (up to rounding) back to mse.
        let x = [1.0, 2.0, 4.0, 7.0, 11.0];
        let y = [2.0, 3.0, 5.0, 8.0, 12.0];
        let [mse, mc, mb, mv] = mse_decomposition(&x, &y);
        let sum = mc + mb + mv;
        assert!((mse - sum).abs() < 1.0e-9, "mse={mse}, sum={sum}");
        assert!(mse > 0.0);
    }

    #[test]
    fn mse_decomposition_component_order_matches_pytesmo() {
        // Order-pinning test for ADR-0033. The tuple is
        // `(mse, mse_corr, mse_bias, mse_var)`, not the historical
        // `(mse, mse_bias, mse_var, mse_corr)`.
        //
        // For this input x and y have identical deviations from their
        // own means (both mean-centred series are [-4, -3, -1, 2, 6]),
        // so:
        //   mse  = mean((x - y)^2) = 1
        //   bias = (mean x - mean y)^2 = (5 - 6)^2 = 1     -> index 2
        //   var  = (sd_x - sd_y)^2 = 0                     -> index 3
        //   corr = 2*sd_x*sd_y*(1 - r) = 0 (r == 1)        -> index 1
        //
        // Indices 1 and 2 therefore hold different values (0 and 1),
        // which is what makes this input able to detect a reorder.
        let x = [1.0, 2.0, 4.0, 7.0, 11.0];
        let y = [2.0, 3.0, 5.0, 8.0, 12.0];
        let [mse, mc, mb, mv] = mse_decomposition(&x, &y);
        assert!((mse - 1.0).abs() < 1.0e-12, "mse={mse}");
        // `r` is cov/sqrt(var_x*var_y); rounding may leave it a hair
        // short of exactly 1, so the corr component is only ~0.
        assert!(mc.abs() < 1.0e-12, "mse_corr={mc} (expected ~0 at index 1)");
        assert!(
            (mb - 1.0).abs() < 1.0e-12,
            "mse_bias={mb} (expected 1 at index 2)"
        );
        assert!(mv.abs() < 1.0e-12, "mse_var={mv} (expected 0 at index 3)");
    }

    #[test]
    fn nrmsd_known_value() {
        // x=[1,2,3,4], y=[2,4,6,8]; range=7 (max=8, min=1); rmsd=sqrt(7.5).
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        let want = 7.5_f64.sqrt() / 7.0;
        assert!((nrmsd(&x, &y) - want).abs() < 1.0e-12);
    }

    #[test]
    fn aad_known_value() {
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        // |x-y| = [1,2,3,4]; mean = 2.5.
        assert_eq!(aad(&x, &y), 2.5);
    }

    #[test]
    fn mad_known_value() {
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        // |x-y| = [1,2,3,4]; median = 2.5.
        assert_eq!(mad(&x, &y), 2.5);
    }

    #[test]
    fn msd_known_value() {
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        // (x-y)^2 = [1,4,9,16]; mean = 7.5.
        assert_eq!(msd(&x, &y), 7.5);
    }

    #[test]
    fn nash_sutcliffe_identity_is_one() {
        let x = [1.0, 2.0, 4.0, 7.0, 11.0];
        assert!((nash_sutcliffe(&x, &x) - 1.0).abs() < 1.0e-12);
        // For x == mean(x), denom=0 → NaN.
        let flat = [3.0; 5];
        assert!(nash_sutcliffe(&flat, &flat).is_nan());
    }

    #[test]
    fn index_of_agreement_identity_is_one() {
        let x = [1.0, 2.0, 4.0, 7.0, 11.0];
        assert!((index_of_agreement(&x, &x) - 1.0).abs() < 1.0e-12);
    }

    // -----------------------------------------------------------------
    // NaN propagation (SPEC-rust-core.md § Missing-data (NaN) policy,
    // Resolved Decision #12). Task 68.
    //
    // Every pairwise metric must return NaN if ANY element of either
    // operand is NaN. `&&f64::NAN` and NaN arithmetic propagate on their
    // own, but the rank/order-based metrics do not: a rank helper that
    // detects ties with `==` gives each NaN its own singleton rank and
    // can manufacture a perfect correlation out of pure missing data.
    // -----------------------------------------------------------------

    /// A `(name, metric function)` row of the NaN-propagation table.
    type ScalarMetric = (&'static str, fn(&[f64], &[f64]) -> f64);

    /// All-NaN on both sides, and NaN on exactly one side only.
    #[test]
    fn every_pairwise_metric_propagates_nan() {
        let nan4 = [f64::NAN; 4];
        let num4 = [1.0, 2.0, 3.0, 4.0];
        // `(name, closure)` for every metric that returns a single f64.
        let scalar_metrics: [ScalarMetric; 12] = [
            ("pearson_r", pearson_r),
            ("spearman_r", spearman_r),
            ("kendall_tau", kendall_tau),
            ("bias", bias),
            ("rmsd", rmsd),
            ("ubrmsd", ubrmsd),
            ("nrmsd", nrmsd),
            ("aad", aad),
            ("mad", mad),
            ("msd", msd),
            ("nash_sutcliffe", nash_sutcliffe),
            ("index_of_agreement", index_of_agreement),
        ];

        for (name, f) in scalar_metrics {
            // Both sides all-NaN: this is the case that returned exactly
            // 1.0 for `spearman_r` before the fix.
            assert!(
                f(&nan4, &nan4).is_nan(),
                "{name}: all-NaN input must be NaN (got {})",
                f(&nan4, &nan4)
            );
            // NaN on the x side only.
            let x = [1.0, 2.0, f64::NAN, 4.0];
            assert!(
                f(&x, &num4).is_nan(),
                "{name}: NaN in x must propagate (got {})",
                f(&x, &num4)
            );
            // NaN on the y side only.
            let y = [1.0, 2.0, 3.0, f64::NAN];
            assert!(
                f(&num4, &y).is_nan(),
                "{name}: NaN in y must propagate (got {})",
                f(&num4, &y)
            );
            // A single NaN at position 0 must also propagate.
            let x0 = [f64::NAN, 2.0, 3.0, 4.0];
            assert!(
                f(&x0, &num4).is_nan(),
                "{name}: NaN at index 0 must propagate (got {})",
                f(&x0, &num4)
            );
        }

        // mse_decomposition returns 4 slots; all must be NaN.
        let mse = mse_decomposition(&nan4, &nan4);
        assert!(
            mse.iter().all(|v| v.is_nan()),
            "mse_decomposition: all-NaN input must be all-NaN (got {mse:?})"
        );
        let mse_one_side = mse_decomposition(&[1.0, 2.0, f64::NAN, 4.0], &num4);
        assert!(
            mse_one_side.iter().all(|v| v.is_nan()),
            "mse_decomposition: NaN in x must propagate (got {mse_one_side:?})"
        );
    }

    /// The specific regression: an all-NaN column must not rank to
    /// `[1, 2, …, n]` and correlate with itself.
    #[test]
    fn spearman_r_all_nan_is_not_one() {
        let nan7 = [f64::NAN; 7];
        let got = spearman_r(&nan7, &nan7);
        assert!(
            got.is_nan(),
            "spearman_r on an all-NaN column returned {got}; the \
             Task 68 defect returned exactly 1.0 here because ranks() \
             treats each NaN as its own tie group"
        );
    }

    /// A partially-NaN column must not silently score on the surviving
    /// ranks either — the policy is propagate, not omit.
    #[test]
    fn spearman_r_partial_nan_does_not_mask_the_gap() {
        // Without NaN this is a perfect positive correlation.
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [10.0, 20.0, 30.0, 40.0];
        assert!((spearman_r(&x, &y) - 1.0).abs() < 1.0e-12);
        // Introduce one gap: the whole metric must go NaN, not 0.8.
        let x_gap = [1.0, 2.0, f64::NAN, 4.0];
        assert!(spearman_r(&x_gap, &y).is_nan());
    }

    /// Guard against the guard: clean input must still compute.
    #[test]
    fn nan_guard_does_not_break_clean_input() {
        let x = [1.0, 2.0, 4.0, 7.0, 11.0];
        assert!((pearson_r(&x, &x) - 1.0).abs() < 1.0e-12);
        assert!((spearman_r(&x, &x) - 1.0).abs() < 1.0e-12);
        assert!((kendall_tau(&x, &x) - 1.0).abs() < 1.0e-12);
    }
}
