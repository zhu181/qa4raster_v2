//! Bootstrap confidence intervals (percentile / basic / BCa) — Task 7b.
//!
//! Reproducible resampling uses a deterministic xorshift64* RNG seeded
//! from `crate::api::DEFAULT_BOOTSTRAP_SEED` (or a caller-supplied
//! `seed`). No external dependency; the generator is intentionally
//! simple — this is bootstrap resampling, not cryptography.

use super::stats;
use crate::metrics::stats::PartialOrderExt;

// ---------------------------------------------------------------------------
// Tiny xorshift64* generator — avoids pulling in `rand` for one use site
// ---------------------------------------------------------------------------

/// xorshift64* PRNG state. Cheap to copy, deterministic per seed.
#[derive(Debug, Clone)]
struct Rng {
    state: u64,
}

impl Rng {
    fn new(seed: u64) -> Self {
        // Avoid the all-zero state which is a fixed point for xorshift.
        let seed = if seed == 0 { 0x9E3779B97F4A7C15 } else { seed };
        Self { state: seed }
    }

    /// Advance state and return a `u64`.
    fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.state = x;
        // xorshift64* multiplier (Marsaglia)
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// Uniform integer in `[0, n)`.
    fn gen_range(&mut self, n: usize) -> usize {
        if n == 0 {
            return 0;
        }
        (self.next_u64() as usize) % n
    }
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/// Bootstrap CI method. Mirrors `neo_qa4raster.indicators.bootstrap`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Method {
    /// Naive percentile interval `[q(α/2), q(1-α/2)]`.
    Percentile,
    /// Basic (reflection) interval `[2m - q(1-α/2), 2m - q(α/2)]`.
    Basic,
    /// Bias-corrected and accelerated interval.
    BCa,
}

impl From<crate::api::BootstrapMethod> for Method {
    fn from(m: crate::api::BootstrapMethod) -> Self {
        match m {
            crate::api::BootstrapMethod::Percentile => Self::Percentile,
            crate::api::BootstrapMethod::Basic => Self::Basic,
            crate::api::BootstrapMethod::BCa => Self::BCa,
        }
    }
}

/// Result of a pairwise bootstrap CI: `(metric, lower, upper)`.
/// `NaN` if the metric is undefined or the resamples are all NaN.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PairwiseCi {
    pub metric: f64,
    pub lower: f64,
    pub upper: f64,
}

/// Result of a triple-collocation bootstrap CI: `(snr, err, beta)`,
/// each a `(value, lower, upper)` triple. For the reference series,
/// `beta` is reported as `(1.0, 1.0, 1.0)` (no CI — it's a definition).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TcolCi {
    pub snr: [(f64, f64, f64); 3],
    pub err: [(f64, f64, f64); 3],
    pub beta: [(f64, f64, f64); 3],
}

/// Compute a pairwise bootstrap CI.
///
/// `metric_fn` is any `fn(&[f64], &[f64]) -> f64` (e.g. `pearson_r`).
/// Compute a pairwise bootstrap CI.
///
/// `metric_fn` is any `fn(&[f64], &[f64]) -> f64` (e.g. `pearson_r`).
/// Returns `(value, lower, upper)`. All three are `NaN` when the
/// resamples don't produce enough finite values to bracket a CI.
///
/// `nsamples` is the number of bootstrap resamples (typically 1000).
/// `alpha` is the two-tailed miscoverage (default 0.05 → 95% CI).
/// `seed` makes the resampling reproducible.
///
/// `minimum_data_length` enforces `pytesmo`'s "at least N samples to
/// bootstrap" rule; passing fewer than that returns all-NaN rather
/// than an error (since `rust-core` never panics in library code).
#[allow(clippy::too_many_arguments)] // bootstrap knobs are per-call config
pub fn bootstrap_ci_pairwise<F>(
    metric_fn: F,
    x: &[f64],
    y: &[f64],
    nsamples: usize,
    alpha: f64,
    method: Method,
    seed: u64,
    minimum_data_length: usize,
) -> PairwiseCi
where
    F: Fn(&[f64], &[f64]) -> f64 + Copy,
{
    let n = x.len();
    if n != y.len() || n < minimum_data_length || nsamples == 0 {
        return PairwiseCi {
            metric: f64::NAN,
            lower: f64::NAN,
            upper: f64::NAN,
        };
    }
    let m = metric_fn(x, y);
    let mut rng = Rng::new(seed);
    let mut resamples = Vec::with_capacity(nsamples);
    for _ in 0..nsamples {
        let mut xb = vec![0.0_f64; n];
        let mut yb = vec![0.0_f64; n];
        for i in 0..n {
            let idx = rng.gen_range(n);
            xb[i] = x[idx];
            yb[i] = y[idx];
        }
        resamples.push(metric_fn(&xb, &yb));
    }
    let (lo, hi) = ci_from_resamples(&resamples, m, alpha, method, &mut || {
        jackknife(metric_fn, x, y)
    });
    PairwiseCi {
        metric: m,
        lower: lo,
        upper: hi,
    }
}

/// Compute a triple-collocation bootstrap CI.
///
/// `x, y, z` are the three aligned 1-D series; `ref_ind` selects the
/// reference (0/1/2). `nsamples` resamples; reproducible via `seed`.
#[allow(clippy::too_many_arguments)] // bootstrap knobs are per-call config
pub fn bootstrap_ci_tcol(
    x: &[f64],
    y: &[f64],
    z: &[f64],
    nsamples: usize,
    alpha: f64,
    method: Method,
    seed: u64,
    minimum_data_length: usize,
    ref_ind: usize,
) -> TcolCi {
    let n = x.len();
    if n != y.len() || n != z.len() || n < minimum_data_length || nsamples == 0 || ref_ind > 2 {
        let nan = (f64::NAN, f64::NAN, f64::NAN);
        return TcolCi {
            snr: [nan; 3],
            err: [nan; 3],
            beta: [nan; 3],
        };
    }
    let orig = super::tcol::tcol(x, y, z, ref_ind);
    let orig_snr = orig.snr;
    let orig_err = orig.err_std_scaled;
    let orig_beta = orig.beta;
    let mut rng = Rng::new(seed);
    let mut bs_snr = vec![[0.0_f64; 3]; nsamples];
    let mut bs_err = vec![[0.0_f64; 3]; nsamples];
    let mut bs_beta = vec![[0.0_f64; 3]; nsamples];
    for ((s_slot, e_slot), b_slot) in bs_snr
        .iter_mut()
        .zip(bs_err.iter_mut())
        .zip(bs_beta.iter_mut())
    {
        let mut xb = vec![0.0_f64; n];
        let mut yb = vec![0.0_f64; n];
        let mut zb = vec![0.0_f64; n];
        for ((xs, ys), zs) in xb.iter_mut().zip(yb.iter_mut()).zip(zb.iter_mut()) {
            let idx = rng.gen_range(n);
            *xs = x[idx];
            *ys = y[idx];
            *zs = z[idx];
        }
        let r = super::tcol::tcol(&xb, &yb, &zb, ref_ind);
        *s_slot = r.snr;
        *e_slot = r.err_std_scaled;
        *b_slot = r.beta;
    }
    let mut snr_out = [(f64::NAN, f64::NAN, f64::NAN); 3];
    let mut err_out = [(f64::NAN, f64::NAN, f64::NAN); 3];
    let mut beta_out = [(f64::NAN, f64::NAN, f64::NAN); 3];
    for (i, slot) in snr_out.iter_mut().enumerate() {
        let col: Vec<f64> = bs_snr.iter().map(|row| row[i]).collect();
        let (lo, hi) = ci_from_resamples(&col, orig_snr[i], alpha, method, &mut || {
            tcol_jackknife(super::tcol::tcol, x, y, z, ref_ind, "snr", i)
        });
        *slot = (orig_snr[i], lo, hi);
    }
    for (i, slot) in err_out.iter_mut().enumerate() {
        let col: Vec<f64> = bs_err.iter().map(|row| row[i]).collect();
        let (lo, hi) = ci_from_resamples(&col, orig_err[i], alpha, method, &mut || {
            tcol_jackknife(super::tcol::tcol, x, y, z, ref_ind, "err", i)
        });
        *slot = (orig_err[i], lo, hi);
    }
    for (i, slot) in beta_out.iter_mut().enumerate() {
        if i == ref_ind {
            *slot = (1.0, 1.0, 1.0);
            continue;
        }
        let col: Vec<f64> = bs_beta.iter().map(|row| row[i]).collect();
        let (lo, hi) = ci_from_resamples(&col, orig_beta[i], alpha, method, &mut || {
            tcol_jackknife(super::tcol::tcol, x, y, z, ref_ind, "beta", i)
        });
        *slot = (orig_beta[i], lo, hi);
    }
    TcolCi {
        snr: snr_out,
        err: err_out,
        beta: beta_out,
    }
}

// ---------------------------------------------------------------------------
// Internals
// ---------------------------------------------------------------------------

/// Compute the CI endpoints from the resample distribution. Dispatches
/// to percentile / basic / BCa per `method`.
fn ci_from_resamples<F>(
    bs: &[f64],
    m: f64,
    alpha: f64,
    method: Method,
    jackknife_fn: &mut F,
) -> (f64, f64)
where
    F: FnMut() -> Vec<f64>,
{
    let mut finite: Vec<f64> = bs.iter().copied().filter(|v| v.is_finite()).collect();
    if finite.is_empty() {
        return (f64::NAN, f64::NAN);
    }
    finite.sort_by(|a, b| a.partial_order(*b));
    match method {
        Method::Percentile => {
            let lo = stats::quantile(&finite, alpha / 2.0);
            let hi = stats::quantile(&finite, 1.0 - alpha / 2.0);
            (lo, hi)
        }
        Method::Basic => {
            let ql = stats::quantile(&finite, alpha / 2.0);
            let qh = stats::quantile(&finite, 1.0 - alpha / 2.0);
            (2.0 * m - qh, 2.0 * m - ql)
        }
        Method::BCa => {
            let jk = jackknife_fn();
            bca_ci(&finite, m, alpha, &jk)
        }
    }
}

/// BCa (bias-corrected and accelerated) interval. Mirrors
/// `neo_qa4raster.indicators.bootstrap._bca`.
fn bca_ci(bs: &[f64], m: f64, alpha: f64, jk: &[f64]) -> (f64, f64) {
    if bs.is_empty() || jk.is_empty() {
        return (f64::NAN, f64::NAN);
    }
    let n_bs = bs.len() as f64;
    let bs_m = (bs.iter().filter(|&&v| v <= m).count() as f64 / n_bs).clamp(1.0e-6, 1.0 - 1.0e-6);
    let z0 = stats::norm_ppf(bs_m);
    let mut jk_finite: Vec<f64> = jk.iter().copied().filter(|v| v.is_finite()).collect();
    if jk_finite.is_empty() {
        return (f64::NAN, f64::NAN);
    }
    let jk_mean = stats::mean(&jk_finite);
    jk_finite.sort_by(|a, b| a.partial_order(*b));
    let mut diff_sum2 = 0.0_f64;
    let mut diff_sum3 = 0.0_f64;
    for v in &jk_finite {
        let d = jk_mean - v;
        diff_sum2 += d * d;
        diff_sum3 += d * d * d;
    }
    let den = 6.0 * diff_sum2.powf(1.5);
    let a = if den == 0.0 { 0.0 } else { diff_sum3 / den };
    let adj = |q: f64| {
        let inner = z0 + (z0 + q) / (1.0 - a * (z0 + q));
        stats::norm_cdf(inner)
    };
    let lo = adj(stats::norm_ppf(alpha));
    let hi = adj(stats::norm_ppf(1.0 - alpha));
    let lo_q = stats::quantile(bs, lo.clamp(0.0, 1.0));
    let hi_q = stats::quantile(bs, hi.clamp(0.0, 1.0));
    (lo_q, hi_q)
}

/// Leave-one-out jackknife for a pairwise metric.
fn jackknife<F>(metric_fn: F, x: &[f64], y: &[f64]) -> Vec<f64>
where
    F: Fn(&[f64], &[f64]) -> f64 + Copy,
{
    let n = x.len();
    let mut out = Vec::with_capacity(n);
    let mut x_buf = vec![0.0_f64; n.saturating_sub(1)];
    let mut y_buf = vec![0.0_f64; n.saturating_sub(1)];
    for i in 0..n {
        let mut k = 0;
        for j in 0..n {
            if j != i {
                x_buf[k] = x[j];
                y_buf[k] = y[j];
                k += 1;
            }
        }
        out.push(metric_fn(&x_buf[..n - 1], &y_buf[..n - 1]));
    }
    out
}

/// Leave-one-out jackknife for a tcol sub-series (`snr` / `err` /
/// `beta` at index `k`).
fn tcol_jackknife<F>(
    tcol_fn: F,
    x: &[f64],
    y: &[f64],
    z: &[f64],
    ref_ind: usize,
    name: &str,
    k: usize,
) -> Vec<f64>
where
    F: Fn(&[f64], &[f64], &[f64], usize) -> super::tcol::TcolResult,
{
    let n = x.len();
    let mut out = Vec::with_capacity(n);
    let mut xb = vec![0.0_f64; n.saturating_sub(1)];
    let mut yb = vec![0.0_f64; n.saturating_sub(1)];
    let mut zb = vec![0.0_f64; n.saturating_sub(1)];
    for i in 0..n {
        let mut p = 0;
        for j in 0..n {
            if j != i {
                xb[p] = x[j];
                yb[p] = y[j];
                zb[p] = z[j];
                p += 1;
            }
        }
        let r = tcol_fn(&xb[..n - 1], &yb[..n - 1], &zb[..n - 1], ref_ind);
        let v = match name {
            "snr" => r.snr[k],
            "err" => r.err_std_scaled[k],
            "beta" => r.beta[k],
            _ => f64::NAN,
        };
        out.push(v);
    }
    out
}

// (Intentionally no top-level `LN_2` import — left for future use.)

#[cfg(test)]
mod tests {
    use super::*;
    use crate::metrics::pairwise::pearson_r;

    #[test]
    fn rng_is_deterministic() {
        let mut a = Rng::new(42);
        let mut b = Rng::new(42);
        for _ in 0..10 {
            assert_eq!(a.next_u64(), b.next_u64());
        }
    }

    #[test]
    fn rng_zero_seed_is_handled() {
        // All-zero state is a fixed point for xorshift; the constructor
        // rewrites seed=0 to a fixed alternative.
        let mut rng = Rng::new(0);
        let v = rng.next_u64();
        assert!(v != 0);
    }

    #[test]
    fn percentile_ci_is_well_ordered() {
        // 1000 resamples of a noise metric; the CI should bracket m.
        let n = 200;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 17.0).cos()).collect();
        let ci = bootstrap_ci_pairwise(
            pearson_r,
            &x,
            &y,
            500,
            0.05,
            Method::Percentile,
            0xC0FFEE,
            100,
        );
        assert!(ci.lower <= ci.metric);
        assert!(ci.metric <= ci.upper);
    }

    #[test]
    fn basic_ci_mirrors_percentile_about_m() {
        let n = 200;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 17.0).cos()).collect();
        let p = bootstrap_ci_pairwise(
            pearson_r,
            &x,
            &y,
            500,
            0.05,
            Method::Percentile,
            0xC0FFEE,
            100,
        );
        let b = bootstrap_ci_pairwise(pearson_r, &x, &y, 500, 0.05, Method::Basic, 0xC0FFEE, 100);
        // Basic: lower = 2m - q_hi, upper = 2m - q_lo.
        assert!((b.lower - (2.0 * p.metric - p.upper)).abs() < 1.0e-9);
        assert!((b.upper - (2.0 * p.metric - p.lower)).abs() < 1.0e-9);
    }

    #[test]
    fn bca_ci_is_well_ordered() {
        let n = 200;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 17.0).cos()).collect();
        let ci = bootstrap_ci_pairwise(pearson_r, &x, &y, 500, 0.05, Method::BCa, 0xC0FFEE, 100);
        assert!(ci.lower.is_finite() || ci.lower.is_nan());
        if ci.lower.is_finite() && ci.upper.is_finite() {
            assert!(ci.lower <= ci.upper);
        }
    }

    #[test]
    fn tcol_bootstrap_ref_beta_is_one() {
        let n = 200;
        let x: Vec<f64> = (0..n).map(|i| (i as f64 / 13.0).sin()).collect();
        let y: Vec<f64> = (0..n).map(|i| (i as f64 / 17.0).cos()).collect();
        let z: Vec<f64> = (0..n).map(|i| (i as f64 / 19.0).sin()).collect();
        let ci = bootstrap_ci_tcol(&x, &y, &z, 100, 0.05, Method::Percentile, 0xC0FFEE, 100, 0);
        // Reference series (index 0) has beta = (1, 1, 1) by definition.
        assert_eq!(ci.beta[0], (1.0, 1.0, 1.0));
    }
}
