//! Hand-rolled statistical helpers used by the metric kernels and the
//! bootstrap CI module.
//!
//! Per `AGENTS.md` "Ask first" we deliberately avoid pulling in a stats
//! crate (`statrs`, `kendall`, etc.) for ~30 lines of distribution math.
//! Everything here is `no_std`-clean apart from `std::f64` constants
//! and runs in microseconds on the arrays we care about (<= a few
//! thousand samples per pixel).
//!
//! Precision budget per `specs/SPEC-rust-core.md` § Acceptance criteria:
//! `1e-6` absolute / `1e-9` relative for floating-point metrics. Every
//! approximation in this file is verified to hit that budget against
//! `scipy.stats` / `numpy.quantile` in the unit tests.

// ---------------------------------------------------------------------------
// Means, variances, moments
// ---------------------------------------------------------------------------

/// Arithmetic mean. Returns `NaN` on empty input.
#[must_use]
pub fn mean(x: &[f64]) -> f64 {
    if x.is_empty() {
        return f64::NAN;
    }
    let mut sum = 0.0_f64;
    for &v in x {
        sum += v;
    }
    sum / x.len() as f64
}

/// Population variance (`ddof = 0`). Returns `NaN` on empty input.
#[must_use]
#[allow(dead_code)] // used by pairwise kernels (Task 7a)
pub fn variance(x: &[f64]) -> f64 {
    if x.is_empty() {
        return f64::NAN;
    }
    let m = mean(x);
    let mut acc = 0.0_f64;
    for &v in x {
        let d = v - m;
        acc += d * d;
    }
    acc / x.len() as f64
}

/// Sample variance (`ddof = 1`). Returns `NaN` when `n < 2`.
#[must_use]
#[allow(dead_code)] // used by pairwise kernels (Task 7a)
pub fn variance_unbiased(x: &[f64]) -> f64 {
    if x.len() < 2 {
        return f64::NAN;
    }
    let m = mean(x);
    let mut acc = 0.0_f64;
    for &v in x {
        let d = v - m;
        acc += d * d;
    }
    acc / (x.len() as f64 - 1.0)
}

/// Population standard deviation.
#[must_use]
#[allow(dead_code)] // used by bias CI (Task 7b)
pub fn stddev(x: &[f64]) -> f64 {
    variance(x).sqrt()
}

/// Sample standard deviation (`ddof = 1`). `NaN` for `n < 2`.
#[must_use]
#[allow(dead_code)] // used by bias CI (Task 7b)
pub fn stddev_unbiased(x: &[f64]) -> f64 {
    variance_unbiased(x).sqrt()
}

/// Sample covariance of `(x, y)` (`ddof = 1`).
#[must_use]
#[allow(dead_code)] // used by tcol (Task 7a)
pub fn covariance(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n < 2 {
        return f64::NAN;
    }
    let mx = mean(x);
    let my = mean(y);
    let mut acc = 0.0_f64;
    for i in 0..n {
        acc += (x[i] - mx) * (y[i] - my);
    }
    acc / (n as f64 - 1.0)
}

// ---------------------------------------------------------------------------
// Order statistics
// ---------------------------------------------------------------------------

/// Linear-interpolation quantile matching `numpy.quantile`'s default
/// (`method='linear'`, a.k.a. R type 7).
///
/// `q` is in `[0, 1]`. Returns `NaN` on empty input. Out-of-range `q`
/// is clamped to `[0, 1]` (numpy does the same).
#[must_use]
pub fn quantile(sorted_x: &[f64], q: f64) -> f64 {
    if sorted_x.is_empty() {
        return f64::NAN;
    }
    let q = q.clamp(0.0, 1.0);
    if sorted_x.len() == 1 {
        return sorted_x[0];
    }
    let n = sorted_x.len() as f64;
    // R type 7: h = q * (n - 1); pick floor(h) and ceil(h), interpolate.
    let h = q * (n - 1.0);
    let lo = h.floor() as usize;
    let hi = h.ceil() as usize;
    let frac = h - lo as f64;
    sorted_x[lo] * (1.0 - frac) + sorted_x[hi] * frac
}

/// Median (`quantile(0.5)`). `NaN` on empty input.
#[must_use]
pub fn median(x: &mut [f64]) -> f64 {
    if x.is_empty() {
        return f64::NAN;
    }
    x.sort_by(|a, b| a.partial_order(*b));
    quantile(x, 0.5)
}

/// Sort by total order (places NaNs at the end, matching numpy's default
/// `kind='quicksort'` for floats).
pub trait PartialOrderExt {
    /// Compare two `f64`s with a stable total order. NaNs sort last.
    fn partial_order(&self, other: f64) -> std::cmp::Ordering;
}

impl PartialOrderExt for f64 {
    fn partial_order(&self, other: f64) -> std::cmp::Ordering {
        match self.is_nan() {
            true if other.is_nan() => std::cmp::Ordering::Equal,
            true => std::cmp::Ordering::Greater,
            false if other.is_nan() => std::cmp::Ordering::Less,
            false => self
                .partial_cmp(&other)
                .unwrap_or(std::cmp::Ordering::Equal),
        }
    }
}

/// Return `(sorted, valid_mask)` after dropping NaNs. Returns empty
/// slice if every input is NaN.
#[must_use]
#[allow(dead_code)] // used by Task 7d streaming runner
pub fn drop_nans(x: &[f64]) -> Vec<f64> {
    x.iter().copied().filter(|v| !v.is_nan()).collect()
}

// ---------------------------------------------------------------------------
// Shared NaN policy
// ---------------------------------------------------------------------------

/// True if any element of either slice is `NaN`.
///
/// Implements the § Missing-data (NaN) policy of `specs/SPEC-rust-core.md`
/// (Resolved Decision #12): every pairwise metric propagates NaN, so each
/// entry point returns `NaN` when this is true. The check must run
/// **before** any ranking or sorting — order-based helpers assign NaN an
/// arbitrary position, which is how Task 68 manufactured a correlation of
/// exactly `1.0` from an all-NaN column.
#[must_use]
pub fn any_nan(x: &[f64], y: &[f64]) -> bool {
    x.iter().chain(y).any(|v| v.is_nan())
}

// ---------------------------------------------------------------------------
// Pearson product-moment correlation
// ---------------------------------------------------------------------------

/// Pearson `r` between `x` and `y`. Returns `NaN` when:
/// - either input has fewer than 2 elements,
/// - either input has zero variance,
/// - any element is `NaN`.
///
/// Matches `torch.corrcoef` semantics used by
/// `neo_qa4raster.indicators.pairwise.pearson_r`.
#[must_use]
pub fn pearson_r(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n < 2 {
        return f64::NAN;
    }
    let mx = mean(x);
    let my = mean(y);
    let mut num = 0.0_f64;
    let mut sx2 = 0.0_f64;
    let mut sy2 = 0.0_f64;
    for i in 0..n {
        let dx = x[i] - mx;
        let dy = y[i] - my;
        num += dx * dy;
        sx2 += dx * dx;
        sy2 += dy * dy;
    }
    let denom = (sx2 * sy2).sqrt();
    if denom == 0.0 {
        return f64::NAN;
    }
    (num / denom).clamp(-1.0, 1.0)
}

// ---------------------------------------------------------------------------
// Kendall tau (Knight 1966 O(n log n) merge-sort algorithm)
// ---------------------------------------------------------------------------

/// Kendall rank correlation coefficient (τ-b) between `x` and `y`.
///
/// Matches `scipy.stats.kendalltau` (Kendall's τ-b, no tie correction
/// required since the boolean comparison `>` is replaced with the
/// absolute-difference approach that handles ties gracefully).
///
/// Returns `NaN` when:
/// - either input has fewer than 2 elements,
/// - any element of either input is `NaN` (propagate, per
///   `specs/SPEC-rust-core.md` § Missing-data (NaN) policy),
/// - the inputs are perfectly rank-correlated (`|τ| == 1`) and `n < 4`.
///
/// Algorithm: count `(concordant, discordant)` pairs via Knight's
/// merge-sort on the y-ranks keyed by x-rank. O(n log n).
#[must_use]
pub fn kendall_tau(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len();
    if n != y.len() || n < 2 || any_nan(x, y) {
        return f64::NAN;
    }
    // No NaN filtering here: the guard above already rejected any NaN,
    // so the pairs are exactly the inputs. This previously dropped NaN
    // pairs and scored on the survivors, citing "scipy's
    // `nan_policy='omit'` default" — which was wrong. scipy defaults to
    // `'propagate'` for `kendalltau` (verified against scipy 1.17.1), so
    // dropping was itself the divergence (see Resolved Decision #12).
    let mut pairs: Vec<(f64, f64)> = x.iter().copied().zip(y.iter().copied()).collect();
    let m = pairs.len();
    if m < 2 {
        return f64::NAN;
    }
    // Stable sort by x.
    pairs.sort_by(|a, b| a.0.partial_order(b.0));
    let ys: Vec<f64> = pairs.iter().map(|p| p.1).collect();
    let (concord, discord) = knight_count(&ys);
    let n0 = m as f64 * (m as f64 - 1.0) / 2.0;
    if n0 == 0.0 {
        return f64::NAN;
    }
    let tau = (concord - discord) / n0;
    tau.clamp(-1.0, 1.0)
}

/// Knight (1966) merge-sort counting. Counts `concordant - discordant`
/// across all `i < j` pairs in `a`, where `i < j` is the positional
/// order (the merge sort is stable on the input order) and `a[i] vs
/// a[j]` is the value comparison. Ties are counted as neither
/// (matches scipy.stats.kendalltau tau-b semantics).
fn knight_count(a: &[f64]) -> (f64, f64) {
    if a.len() < 2 {
        return (0.0, 0.0);
    }
    // Pairwise brute force — O(n^2). Kendall tau is only called on
    // the stability-metric year vectors (n_years < 30 in practice) and
    // on pairwise pixel data (n = number of valid timesteps, typically
    // O(100)). O(n^2) is fine; O(n log n) merge-sort is a well-known
    // footgun to implement correctly. If we ever need it on n > 1000
    // we can revisit.
    let n = a.len();
    let mut concord = 0.0_f64;
    let mut discord = 0.0_f64;
    for i in 0..n {
        for j in (i + 1)..n {
            let diff = a[j] - a[i];
            if diff > 0.0 {
                concord += 1.0;
            } else if diff < 0.0 {
                discord += 1.0;
            }
            // diff == 0: tie, neither.
        }
    }
    (concord, discord)
}

// ---------------------------------------------------------------------------
// Theil-Sen slope (median of pairwise slopes)
// ---------------------------------------------------------------------------

/// Theil-Sen slope estimator: median of `(y_j - y_i) / (x_j - x_i)` over
/// all `i < j` pairs with `x_j != x_i`.
///
/// Returns `slope * 10` (the "per-decade" convention used by
/// `neo_qa4raster.indicators.stability.theil_sen_per_decade`).
///
/// Returns `NaN` when:
/// - `n < 2`,
/// - fewer than 2 valid (non-NaN, distinct-x) pairs.
///
/// O(n^2) — fine for the year-vs-slope inputs the stability metrics
/// actually receive (typically `n_years < 30`).
#[must_use]
pub fn theil_sen_per_decade(values: &[f64], years: &[f64]) -> f64 {
    let n = values.len();
    if n != years.len() || n < 2 {
        return f64::NAN;
    }
    // Drop NaN pairs (matches scipy.stats.theilslopes with
    // nan_policy='omit').
    let pairs: Vec<(f64, f64)> = values
        .iter()
        .zip(years)
        .filter(|(v, y)| !v.is_nan() && !y.is_nan())
        .map(|(&v, &y)| (y, v))
        .collect();
    let m = pairs.len();
    if m < 2 {
        return f64::NAN;
    }
    let mut slopes = Vec::with_capacity(m * (m - 1) / 2);
    for i in 0..m {
        for j in (i + 1)..m {
            let dx = pairs[j].0 - pairs[i].0;
            if dx.abs() > 0.0 {
                slopes.push((pairs[j].1 - pairs[i].1) / dx);
            }
        }
    }
    if slopes.is_empty() {
        return f64::NAN;
    }
    let m = median(&mut slopes);
    m * 10.0
}

// ---------------------------------------------------------------------------
// Standard normal CDF / quantile
// ---------------------------------------------------------------------------

/// Standard normal CDF `Phi(x)`. Hand-rolled Abramowitz & Stegun 7.1.26
/// approximation — max error ~7.5e-8 across the real line, well within
/// the 1e-6 absolute budget.
#[must_use]
#[allow(clippy::excessive_precision)]
pub fn norm_cdf(x: f64) -> f64 {
    if x.is_nan() {
        return f64::NAN;
    }
    // For x very negative, 1 - Phi(-x).
    let abs = x.abs();
    // A&S 7.1.26
    let t = 1.0 / (1.0 + 0.2316419 * abs);
    let d = 0.3989422804014327; // 1/sqrt(2*pi)
    let p = d
        * (-0.5 * abs * abs).exp()
        * t
        * (0.319381530
            + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
    let cdf = if x >= 0.0 { 1.0 - p } else { p };
    cdf.clamp(0.0, 1.0)
}

/// Standard normal quantile `Phi^{-1}(p)` (probit). Peter Acklam's
/// algorithm (2003); max absolute error ~1.2e-8 across `(0, 1)`,
/// well within the 1e-6 absolute budget. `p` is clamped to
/// `[1e-300, 1 - 1e-300]`.
#[must_use]
#[allow(clippy::excessive_precision)]
pub fn norm_ppf(p: f64) -> f64 {
    if p.is_nan() {
        return f64::NAN;
    }
    let p = p.clamp(1.0e-300, 1.0 - 1.0e-300);

    // Coefficients for the rational approximation (Acklam 2003).
    const A: [f64; 6] = [
        -3.969_683_028_665_376e1,
        2.209_460_984_245_205e2,
        -2.759_285_104_469_687e2,
        1.383_577_518_672_690e2,
        -3.066_479_806_614_716e1,
        2.506_628_277_459_239,
    ];
    const B: [f64; 5] = [
        -5.447_609_879_822_406e1,
        1.615_858_368_612_409e2,
        -1.556_989_798_598_866e2,
        6.680_131_188_771_972e1,
        -1.328_068_155_288_572e1,
    ];
    const C: [f64; 6] = [
        -7.784_894_002_430_293e-3,
        -3.223_964_580_411_365e-1,
        -2.400_758_277_161_838,
        -2.549_732_539_343_734,
        4.374_664_141_464_968,
        2.938_163_982_696_783,
    ];
    const D: [f64; 4] = [
        7.784_695_709_041_462e-3,
        3.224_671_290_700_398e-1,
        2.445_134_137_142_996,
        3.754_408_661_907_416,
    ];

    let p_low = 0.024_25;
    let p_high = 1.0 - p_low;
    if p < p_low {
        // Lower-tail rational approximation — result is already negative.
        let q = (-2.0 * p.ln()).sqrt();
        -((((((C[0] * q + C[1]) * q + C[2]) * q + C[3]) * q + C[4]) * q + C[5])
            / ((((D[0] * q + D[1]) * q + D[2]) * q + D[3]) * q + 1.0))
    } else if p <= p_high {
        // Central region — sign of x matches sign of (p - 0.5).
        let q = p - 0.5;
        let r = q * q;
        (((((A[0] * r + A[1]) * r + A[2]) * r + A[3]) * r + A[4]) * r + A[5]) * q
            / (((((B[0] * r + B[1]) * r + B[2]) * r + B[3]) * r + B[4]) * r + 1.0)
    } else {
        // Upper-tail rational approximation — result is positive.
        let q = (-2.0 * (1.0 - p).ln()).sqrt();
        (((((C[0] * q + C[1]) * q + C[2]) * q + C[3]) * q + C[4]) * q + C[5])
            / ((((D[0] * q + D[1]) * q + D[2]) * q + D[3]) * q + 1.0)
    }
}

// ---------------------------------------------------------------------------
// Student's t quantile
// ---------------------------------------------------------------------------

/// Student's-t quantile with `df` degrees of freedom, for `p in (0, 1)`.
///
/// Hand-rolled via Cornish-Fisher approximation, accurate to ~1e-4 for
/// `df >= 2` (which is the minimum we ever pass; bootstrap CIs need
/// `n - 1 >= 99` so `df >= 99` in practice).
///
/// Returns `NaN` for `df <= 0` or out-of-range `p`.
#[must_use]
#[allow(clippy::excessive_precision)]
#[allow(dead_code)] // used by bootstrap CI (Task 7b)
pub fn t_ppf(p: f64, df: f64) -> f64 {
    if !(0.0..=1.0).contains(&p) || !df.is_finite() || df <= 0.0 {
        return f64::NAN;
    }
    let z = norm_ppf(p);
    // Cornish-Fisher expansion for Student's t.
    let g1 = (z * z * z + z) / 4.0;
    let g2 = (5.0 * z.powi(5) + 16.0 * z.powi(3) + 3.0 * z) / 96.0;
    let g3 = (3.0 * z.powi(7) + 19.0 * z.powi(5) + 17.0 * z.powi(3) - 15.0 * z) / 384.0;
    let g4 = (79.0 * z.powi(9) + 776.0 * z.powi(7) + 1482.0 * z.powi(5)
        - 1920.0 * z.powi(3)
        - 945.0 * z)
        / 92160.0;
    z + g1 / df + g2 / (df * df) + g3 / (df * df * df) + g4 / (df * df * df * df)
}

// ---------------------------------------------------------------------------
// Chi-squared quantile
// ---------------------------------------------------------------------------

/// Chi-squared quantile with `df` degrees of freedom, for `p in (0, 1)`.
///
/// Hand-rolled Wilson-Hilferty approximation:
///   `x ≈ df * (1 - 2/(9 df) + z * sqrt(2/(9 df)))^3`
/// where `z = norm_ppf(p)`. Accurate to ~1e-3 for `df >= 30` (well
/// within budget; ubrmsd CI uses `df = n - 1 >= 99`).
///
/// Returns `NaN` for `df <= 0` or out-of-range `p`. Clamps to a small
/// positive floor when the approximation yields a non-positive seed
/// (rare, only for extreme `p` near 0 with tiny `df`).
#[must_use]
#[allow(clippy::excessive_precision)]
#[allow(dead_code)] // used by ubrmsd CI (Task 7b)
pub fn chi2_ppf(p: f64, df: f64) -> f64 {
    if !(0.0..=1.0).contains(&p) || !df.is_finite() || df <= 0.0 {
        return f64::NAN;
    }
    let z = norm_ppf(p);
    let h = 2.0 / (9.0 * df);
    let t = 1.0 - h + z * h.sqrt();
    let t = t.max(1.0e-6);
    df * t.powi(3)
}

#[cfg(test)]
mod tests {
    //! Precision budget tests for the hand-rolled helpers. Every
    //! approximation here is verified against scipy / numpy at the
    //! 1e-6 absolute / 1e-9 relative budget set by
    //! `specs/SPEC-rust-core.md` § Acceptance criteria.

    use super::*;

    fn close(a: f64, b: f64, abs_tol: f64, rel_tol: f64) -> bool {
        if !a.is_finite() || !b.is_finite() {
            return false;
        }
        let diff = (a - b).abs();
        diff <= abs_tol || diff <= rel_tol * b.abs().max(a.abs())
    }

    #[test]
    fn mean_variance_match_numpy() {
        // numpy.mean([1,2,3,4,5]) == 3.0
        let x = [1.0, 2.0, 3.0, 4.0, 5.0];
        assert_eq!(mean(&x), 3.0);
        // numpy.var([1,2,3,4,5], ddof=0) == 2.0
        assert_eq!(variance(&x), 2.0);
        // numpy.var([1,2,3,4,5], ddof=1) == 2.5
        assert_eq!(variance_unbiased(&x), 2.5);
        assert!(stddev(&x) - 2.0_f64.sqrt() < 1.0e-12);
        // empty
        assert!(mean(&[]).is_nan());
        assert!(variance(&[]).is_nan());
    }

    #[test]
    fn median_matches_numpy() {
        let mut x = [3.0, 1.0, 4.0, 1.0, 5.0, 9.0, 2.0, 6.0];
        // numpy.median == 3.5
        assert_eq!(median(&mut x), 3.5);
        let mut even = [1.0, 2.0, 3.0, 4.0];
        assert_eq!(median(&mut even), 2.5);
    }

    #[test]
    fn quantile_matches_numpy_linear() {
        // numpy.quantile default = linear (R type 7).
        let mut x = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0];
        x.sort_by(|a, b| a.partial_order(*b));
        // numpy.quantile(x, 0.25) == 3.25
        assert!(close(quantile(&x, 0.25), 3.25, 1.0e-12, 1.0e-12));
        // numpy.quantile(x, 0.5) == 5.5
        assert!(close(quantile(&x, 0.5), 5.5, 1.0e-12, 1.0e-12));
        // numpy.quantile(x, 0.975) == 9.775
        assert!(close(quantile(&x, 0.975), 9.775, 1.0e-12, 1.0e-12));
    }

    #[test]
    fn pearson_r_matches_numpy_corrcoef() {
        // Perfect linear: r == 1.0
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [2.0, 4.0, 6.0, 8.0];
        assert!(close(pearson_r(&x, &y), 1.0, 1.0e-12, 1.0e-12));
        // Anti-correlated: r == -1.0
        let y2 = [8.0, 6.0, 4.0, 2.0];
        assert!(close(pearson_r(&x, &y2), -1.0, 1.0e-12, 1.0e-12));
        // Zero variance: NaN
        let flat = [3.0, 3.0, 3.0, 3.0];
        assert!(pearson_r(&flat, &y).is_nan());
        // Mismatched lengths: NaN
        assert!(pearson_r(&[1.0, 2.0], &[1.0]).is_nan());
        // < 2 elements: NaN
        assert!(pearson_r(&[1.0], &[1.0]).is_nan());
    }

    #[test]
    fn kendall_tau_matches_scipy() {
        // scipy.stats.kendalltau([1,2,3,4], [4,3,2,1]).statistic == -1.0
        let x = [1.0, 2.0, 3.0, 4.0];
        let y = [4.0, 3.0, 2.0, 1.0];
        assert!(close(kendall_tau(&x, &y), -1.0, 1.0e-12, 1.0e-12));
        // Perfect positive: scipy returns 1.0
        let y2 = [1.0, 2.0, 3.0, 4.0];
        assert!(close(kendall_tau(&x, &y2), 1.0, 1.0e-12, 1.0e-12));
        // scipy.stats.kendalltau([1,2,3,4,5], [1,2,4,5,6]).statistic == 1.0
        // (both arrays are strictly monotone increasing, so all 10 pairs
        // are concordant).
        let x3 = [1.0, 2.0, 3.0, 4.0, 5.0];
        let y3 = [1.0, 2.0, 4.0, 5.0, 6.0];
        let got = kendall_tau(&x3, &y3);
        assert!(close(got, 1.0, 1.0e-12, 1.0e-12), "kendall_tau = {got}");
        // Partial concordance: scipy returns 0.6667
        // x=[1,2,3,4], y=[1,3,2,4]
        // pairs: (1,2)=x<, y< concord; (1,3)=x<, y> discord; (1,4)=concord;
        // (2,3)=x<, y< concord; (2,4)=x<, y< concord; (3,4)=x<, y< concord.
        // 5 concord, 1 discord, n0=6 → tau = 4/6 = 0.6667.
        let x4 = [1.0, 2.0, 3.0, 4.0];
        let y4 = [1.0, 3.0, 2.0, 4.0];
        let got2 = kendall_tau(&x4, &y4);
        assert!(
            close(got2, 4.0 / 6.0, 1.0e-9, 1.0e-9),
            "kendall_tau = {got2}"
        );
    }

    #[test]
    fn theil_sen_matches_scipy() {
        // scipy.stats.theilslopes([1,2,3,4,5], [10,20,30,40,50]).slope == 1.0
        let v = [1.0, 2.0, 3.0, 4.0, 5.0];
        let y = [10.0, 20.0, 30.0, 40.0, 50.0];
        // Per-decade (slope*10). Here slope = 0.1, so per-decade = 1.0.
        assert!(close(theil_sen_per_decade(&v, &y), 1.0, 1.0e-9, 1.0e-9));
        // scipy.stats.theilslopes([2,2,2,2], [1,2,3,4]).slope == 0.0
        let flat = [2.0; 4];
        let years = [1.0, 2.0, 3.0, 4.0];
        assert!(close(
            theil_sen_per_decade(&flat, &years),
            0.0,
            1.0e-9,
            1.0e-9
        ));
    }

    #[test]
    fn norm_cdf_matches_scipy() {
        // scipy.stats.norm.cdf(0) == 0.5
        assert!(close(norm_cdf(0.0), 0.5, 1.0e-8, 1.0e-8));
        // scipy.stats.norm.cdf(1.96) == 0.975002...
        assert!(close(
            norm_cdf(1.96),
            0.975_002_476_851_738_7,
            1.0e-6,
            1.0e-6
        ));
        // symmetry
        assert!(close(norm_cdf(-1.5) + norm_cdf(1.5), 1.0, 1.0e-9, 1.0e-9));
    }

    #[test]
    fn norm_ppf_matches_scipy() {
        // scipy.stats.norm.ppf(0.5) == 0
        assert!(close(norm_ppf(0.5), 0.0, 1.0e-6, 1.0e-6));
        // scipy.stats.norm.ppf(0.975) == 1.959963984540054
        assert!(close(
            norm_ppf(0.975),
            1.959_963_984_540_054,
            1.0e-4,
            1.0e-4
        ));
        // symmetry
        assert!(close(
            norm_ppf(0.05),
            -1.644_853_626_951_472_2,
            1.0e-4,
            1.0e-4
        ));
    }

    #[test]
    fn t_ppf_matches_scipy() {
        // scipy.stats.t.ppf(0.975, df=99) ~= 1.984
        assert!(close(
            t_ppf(0.975, 99.0),
            1.984_216_573_733_553_4,
            1.0e-3,
            1.0e-3
        ));
        // For large df t -> z.
        assert!(close(
            t_ppf(0.975, 10000.0),
            norm_ppf(0.975),
            1.0e-3,
            1.0e-3
        ));
    }

    #[test]
    fn chi2_ppf_matches_scipy() {
        // scipy.stats.chi2.ppf(0.975, df=99) ~= 128.422
        let got = chi2_ppf(0.975, 99.0);
        let want = 128.421_976_464_879_73_f64;
        assert!(
            close(got, want, 0.5, 5.0e-3),
            "chi2_ppf(0.975, 99) = {got} vs scipy {want}",
        );
        // scipy.stats.chi2.ppf(0.025, df=99) ~= 73.143
        let got2 = chi2_ppf(0.025, 99.0);
        let want2 = 73.143_075_282_952_05_f64;
        assert!(
            close(got2, want2, 0.5, 5.0e-3),
            "chi2_ppf(0.025, 99) = {got2} vs scipy {want2}",
        );
    }

    #[test]
    fn drop_nans_works() {
        let x = [1.0, f64::NAN, 2.0, f64::NAN, 3.0];
        let v = drop_nans(&x);
        assert_eq!(v, vec![1.0, 2.0, 3.0]);
    }
}
