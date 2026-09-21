//! Stability kernels (Theil-Sen slopes) — populated in Task 7.
//!
//! Matches `STABILITY_METRICS` in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
//!
//! The canonical [`StabilityMetric`] enum lives in
//! [`crate::dataset::schema`] (mirrored in Task 6) and is re-exported
//! here. Stability metric names carry a `bulk|` prefix (per the Python
//! schema); the enum variants are bare and [`StabilityMetric::metric_name`]
//! returns the full prefixed key.

pub use crate::dataset::schema::StabilityMetric;

use super::stats;

/// Theil-Sen slope-per-decade. Public re-export of the
/// kernel that backs [`stability_slopes`] and the streaming
/// runner's stability block. Per `specs/SPEC-ref-tests.md` §
/// "1. Metric equivalence" the per-metric equivalence test
/// calls this directly on per-pixel series; making it public
/// avoids a parallel implementation in the test harness.
///
/// Returns `slope * 10` — same convention as
/// `neo_qa4raster.indicators.stability.theil_sen_per_decade`.
/// Returns `NaN` for series with fewer than 2 valid pairs.
#[must_use]
pub fn theil_sen_per_decade(values: &[f64], years: &[f64]) -> f64 {
    stats::theil_sen_per_decade(values, years)
}

/// Mean of a series. Public re-export of the
/// `stats::mean` helper used by the streaming runner's
/// stability block (specifically the unbiased-RMSD baseline
/// computation). Per `SPEC-ref-tests.md` § "1. Metric
/// equivalence" the per-metric equivalence test calls this
/// directly so it can build the same per-pixel `urmsd`
/// series the streaming runner uses.
///
/// Returns `NaN` on empty input.
#[must_use]
pub fn mean(values: &[f64]) -> f64 {
    stats::mean(values)
}

/// Theil-Sen slope-per-decade for a `metric_by_year` mapping.
///
/// Mirrors `neo_qa4raster.indicators.stability.stability_slopes`: for
/// each of the three stability series (`R`, `BIAS`, `urmsd`), collect
/// all `(year, value)` pairs, run `theil_sen_per_decade`, and emit a
/// `{ "bulk|slope<X>": slope }` entry.
///
/// `metric_by_year` keys are integer years (parsed as `i64` then cast
/// to `f64` for the Theil-Sen computation). Each value is either a
/// single `f64` per year or a `Vec<f64>` of per-subset values (the
/// Python reference accepts both — it flattens the list internally).
///
/// Returns NaN for any series with fewer than 2 valid pairs.
#[must_use]
pub fn stability_slopes<F>(
    metric_by_year: &std::collections::BTreeMap<i64, F>,
) -> std::collections::BTreeMap<&'static str, f64>
where
    F: AsRef<[f64]>,
{
    const SERIES: [&str; 3] = ["R", "BIAS", "urmsd"];
    let mut out = std::collections::BTreeMap::new();
    for name in SERIES {
        let mut years = Vec::new();
        let mut values = Vec::new();
        for (&year, vals) in metric_by_year {
            for v in vals.as_ref() {
                years.push(year as f64);
                values.push(*v);
            }
        }
        out.insert(
            match name {
                "R" => "bulk|slopeR",
                "BIAS" => "bulk|slopeBIAS",
                "urmsd" => "bulk|slopeurmsd",
                _ => unreachable!(),
            },
            theil_sen_per_decade(&values, &years),
        );
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    #[test]
    fn linear_trend_perfect_slope() {
        // values increasing by 1 per year → slope = 1.0/year,
        // per-decade = 10.0.
        let mut data = BTreeMap::new();
        data.insert(2020_i64, vec![1.0_f64]);
        data.insert(2021_i64, vec![2.0_f64]);
        data.insert(2022_i64, vec![3.0_f64]);
        data.insert(2023_i64, vec![4.0_f64]);
        data.insert(2024_i64, vec![5.0_f64]);
        let out = stability_slopes(&data);
        for v in out.values() {
            assert!((v - 10.0).abs() < 1.0e-9, "got {v}");
        }
    }

    #[test]
    fn flat_series_zero_slope() {
        let mut data = BTreeMap::new();
        data.insert(2020_i64, vec![5.0_f64]);
        data.insert(2021_i64, vec![5.0_f64]);
        data.insert(2022_i64, vec![5.0_f64]);
        data.insert(2023_i64, vec![5.0_f64]);
        let out = stability_slopes(&data);
        for v in out.values() {
            assert_eq!(*v, 0.0);
        }
    }

    #[test]
    fn fewer_than_two_years_is_nan() {
        let mut data = BTreeMap::new();
        data.insert(2020_i64, vec![1.0_f64]);
        let out = stability_slopes(&data);
        for v in out.values() {
            assert!(v.is_nan());
        }
    }

    #[test]
    fn all_nan_inputs_is_nan() {
        let mut data = BTreeMap::new();
        data.insert(2020_i64, vec![f64::NAN]);
        data.insert(2021_i64, vec![f64::NAN]);
        let out = stability_slopes(&data);
        for v in out.values() {
            assert!(v.is_nan());
        }
    }

    #[test]
    fn multi_value_per_year_is_flattened() {
        // Each year holds 2 sub-values; Theil-Sen is computed across
        // all 8 (year, value) pairs.
        let mut data = BTreeMap::new();
        data.insert(2020_i64, vec![1.0_f64, 1.5_f64]);
        data.insert(2021_i64, vec![2.0_f64, 2.5_f64]);
        data.insert(2022_i64, vec![3.0_f64, 3.5_f64]);
        data.insert(2023_i64, vec![4.0_f64, 4.5_f64]);
        let out = stability_slopes(&data);
        for v in out.values() {
            // Slope per year ≈ 1.0 (values 1..5 over years 2020..2023),
            // per-decade ≈ 10.0.
            assert!((v - 10.0).abs() < 1.0e-9, "got {v}");
        }
    }

    #[test]
    fn output_keys_match_python_schema() {
        let data: BTreeMap<i64, Vec<f64>> = BTreeMap::new();
        let out = stability_slopes(&data);
        assert!(out.contains_key("bulk|slopeR"));
        assert!(out.contains_key("bulk|slopeBIAS"));
        assert!(out.contains_key("bulk|slopeurmsd"));
    }
}
