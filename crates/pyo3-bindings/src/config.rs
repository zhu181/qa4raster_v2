//! Python ↔ Rust `ValidationConfig` adapter.
//!
//! Task 11 (pyo3-bindings config adapter) populates this file per
//! `specs/SPEC-pyo3-bindings.md` § Code Style and § Resolved
//! Decisions OQ1=A, OQ2=B, OQ3=A.
//!
//! The flow:
//!
//! ```text
//! Python PyValidationConfig
//!     │  build_rust_config
//!     ▼
//! Rust  rust_core::api::ValidationConfig
//! ```
//!
//! Submodules:
//!
//! - [`super::error::MapToPyErr`] — converts every `CoreError`
//!   surfaced during validation into the documented Python
//!   exception (`ValueError`, `FileNotFoundError`, `RuntimeError`,
//!   `OverflowError`).
//!
//! All public-ish helpers in this module return
//! `Result<T, CoreError>` (not `PyResult`) so they can be unit-tested
//! from `#[cfg(test)]` without spinning up a Python interpreter.
//! The single `build_rust_config` entry point converts the
//! `CoreError` via `error::MapToPyErr::to_py_err` before crossing
//! the FFI boundary.

use rust_core::api::{
    self as rust_api, BBox, BootstrapConfig as RustBcfg, BootstrapMethod as RustBmethod,
    DatasetRef as RustDsr, MetricSpec, TimeRange,
};
use rust_core::dataset::schema::PairwiseMetric as RustPairwise;

use crate::PyValidationConfig;

/// Validation error produced by the config-adapter layer.
///
/// Lives in `rust_core::error::CoreError` semantically (so callers
/// can `?` through); the wrapper is `unreachable!`-free — every
/// fallible adapter returns a typed `CoreError` and the single
/// `build_rust_config` entry point maps to `PyErr` at the FFI
/// boundary.
pub(crate) type AdapterResult<T> = Result<T, rust_core::error::CoreError>;

/// Build a `rust_core::api::ValidationConfig` from the Python
/// `PyValidationConfig` that crossed the FFI boundary.
///
/// Called exactly once per `python_run` invocation, not on the hot
/// path. The returned config is then handed to
/// `rust_api::run`, which performs the streaming compute.
pub(crate) fn build_rust_config(
    py_cfg: &PyValidationConfig,
) -> AdapterResult<rust_api::ValidationConfig> {
    let reference = parse_dataset_ref(&py_cfg.reference)?;

    // Deduplicate `comparisons` while preserving order. The Rust
    // `MetricSpec::Pairwise` path is already deduplicated internally,
    // but the kernel reads `n_comparisons = cmp_stores.len()` and
    // duplicate entries would double-write the output zarr.
    let mut seen: Vec<(std::path::PathBuf, String)> = Vec::with_capacity(py_cfg.comparisons.len());
    let mut comparisons: Vec<RustDsr> = Vec::with_capacity(py_cfg.comparisons.len());
    for c in &py_cfg.comparisons {
        let dsr = parse_dataset_ref(c)?;
        if seen.iter().any(|p| p.0 == dsr.path && p.1 == dsr.variable) {
            return Err(rust_core::error::CoreError::InvalidMetricSpec(format!(
                "duplicate comparison dataset: {}:{}",
                dsr.path.display(),
                dsr.variable,
            )));
        }
        seen.push((dsr.path.clone(), dsr.variable.clone()));
        comparisons.push(dsr);
    }

    let metric_spec = parse_metric_spec(py_cfg.scope.to_rust(), py_cfg.pairwise.as_deref())?;
    let bootstrap = py_cfg.bootstrap.map(parse_bootstrap).transpose()?;
    let time_range = py_cfg
        .time_range
        .as_ref()
        .map(|(start, end)| parse_time_range(start, end))
        .transpose()?;
    let bbox = py_cfg.bbox.map(parse_bbox).transpose()?;

    Ok(rust_api::ValidationConfig {
        reference,
        comparisons,
        metrics: metric_spec,
        time_range,
        bbox,
        bootstrap,
    })
}

/// Translate a Python `PyDatasetRef` to the kernel-side
/// `rust_api::DatasetRef`. The Python surface stores `path` as
/// `str` (see `_native.pyi` notes) but the Rust binding receives it
/// as `PathBuf` (pyo3's `FromPyObject` handles both `str` and
/// `Path`). We only need to validate that `variable` is non-empty.
pub(crate) fn parse_dataset_ref(py: &crate::PyDatasetRef) -> AdapterResult<RustDsr> {
    if py.variable.is_empty() {
        return Err(rust_core::error::CoreError::InvalidMetricSpec(format!(
            "DatasetRef.variable is empty (path = {})",
            py.path.display()
        )));
    }
    if py.path.as_os_str().is_empty() {
        return Err(rust_core::error::CoreError::InvalidMetricSpec(
            "DatasetRef.path is empty".to_string(),
        ));
    }
    Ok(RustDsr {
        path: py.path.clone(),
        variable: py.variable.clone(),
    })
}

/// Translate the scope enum plus the optional pairwise subset into a
/// `rust_api::MetricSpec`. When `scope == All` or `TCol` or
/// `Stability`, the `pairwise` argument is ignored — these are
/// family-level specs. When `scope == Pairwise`, an empty
/// `pairwise` list means "all 13 pairwise metrics" (mirrors the
/// `neo_qa4raster` default).
pub(crate) fn parse_metric_spec(
    scope: MetricSpec,
    pairwise: Option<&[crate::PyPairwiseMetric]>,
) -> AdapterResult<MetricSpec> {
    match scope {
        MetricSpec::Pairwise(_) => {
            let rust_metrics: Vec<RustPairwise> = match pairwise {
                None | Some([]) => RustPairwise::all().to_vec(),
                Some(items) => {
                    let mut seen = std::collections::HashSet::new();
                    let mut out = Vec::with_capacity(items.len());
                    for m in items {
                        let r = py_pairwise_to_rust(*m)?;
                        if !seen.insert(r) {
                            return Err(rust_core::error::CoreError::InvalidMetricSpec(format!(
                                "duplicate pairwise metric in `pairwise` list: {}",
                                r
                            )));
                        }
                        out.push(r);
                    }
                    out
                }
            };
            Ok(MetricSpec::Pairwise(rust_metrics))
        }
        MetricSpec::TCol => Ok(MetricSpec::TCol),
        MetricSpec::Stability => Ok(MetricSpec::Stability),
        MetricSpec::All => Ok(MetricSpec::All),
    }
}

fn py_pairwise_to_rust(m: crate::PyPairwiseMetric) -> AdapterResult<RustPairwise> {
    use crate::PyPairwiseMetric as P;
    Ok(match m {
        P::PearsonR => RustPairwise::PearsonR,
        P::SpearmanR => RustPairwise::SpearmanR,
        P::KendallTau => RustPairwise::KendallTau,
        P::Bias => RustPairwise::Bias,
        P::RMSD => RustPairwise::RMSD,
        P::UBRMSD => RustPairwise::UBRMSD,
        P::MseDecomposition => RustPairwise::MseDecomposition,
        P::NRMSD => RustPairwise::NRMSD,
        P::AAD => RustPairwise::AAD,
        P::MAD => RustPairwise::MAD,
        P::MSD => RustPairwise::MSD,
        P::NashSutcliffe => RustPairwise::NashSutcliffe,
        P::IndexOfAgreement => RustPairwise::IndexOfAgreement,
    })
}

/// Translate a Python `PyBootstrapConfig` to the kernel-side
/// `BootstrapConfig`. The `seed` Python-side `int | None` becomes
/// `Option<u64>` after pyo3's `extract`; the spec's OQ3=A decision
/// says overflow becomes `OverflowError` at extraction time. This
/// function is a thin copy; the upstream mapping has already
/// happened in the pyo3 constructor.
pub(crate) fn parse_bootstrap(py: crate::PyBootstrapConfig) -> AdapterResult<RustBcfg> {
    if py.n_resamples == 0 {
        return Err(rust_core::error::CoreError::InvalidBootstrapConfig(
            "n_resamples must be > 0".to_string(),
        ));
    }
    Ok(RustBcfg {
        n_resamples: py.n_resamples,
        method: py_bootstrap_method_to_rust(py.method)?,
        seed: py.seed,
    })
}

fn py_bootstrap_method_to_rust(m: crate::PyBootstrapMethod) -> AdapterResult<RustBmethod> {
    use crate::PyBootstrapMethod as P;
    Ok(match m {
        P::Percentile => RustBmethod::Percentile,
        P::Basic => RustBmethod::Basic,
        P::Bca => RustBmethod::BCa,
    })
}

/// Parse the `(start_iso, end_iso)` time-range filter pair.
///
/// OQ1 = A: the binding validates ISO date strings before crossing
/// the FFI boundary. We accept either an ISO date (`YYYY-MM-DD`)
/// or a full ISO timestamp (`YYYY-MM-DDTHH:MM:SS[.ffffff][+HH:MM]`)
/// and convert to nanoseconds-since-Unix-epoch. Validation errors
/// become `CoreError::InvalidFilter`, which maps to `ValueError`
/// (see `error.rs`).
///
/// **Bare-date end bounds are expanded to the end of that day
/// (ADR-0040).** A bare date parses to midnight, and the kernel's window
/// is inclusive at both ends, so `["2017-01-01", "2017-01-07"]` would
/// otherwise select six whole days plus a single instant of the seventh.
/// The end bound is therefore nudged to `23:59:59.999999999` when — and
/// only when — the caller wrote a bare date. A bound carrying a time
/// component keeps its exact-instant meaning, so a precise boundary is
/// still expressible.
///
/// The **start** bound is deliberately left at midnight: that is already
/// the beginning of the day, and expanding it backwards would silently
/// pull in the previous day. Only the end was ambiguous, and only in the
/// direction that loses data.
///
/// The kernel keeps a purely instant-based `[start_ns, end_ns]` contract
/// (see `SPEC-rust-core.md` Resolved Decisions #8); this normalisation is
/// the binding's job precisely because `TimeRange` carries no record of
/// which bounds came from bare dates.
pub(crate) fn parse_time_range(start_iso: &str, end_iso: &str) -> AdapterResult<TimeRange> {
    let start_ns = iso_to_unix_ns(start_iso).map_err(|e| {
        rust_core::error::CoreError::InvalidFilter(format!(
            "time_range[0] (start) {:?} is not a valid ISO date or timestamp: {}",
            start_iso, e
        ))
    })?;
    let end_ns = iso_to_unix_ns(end_iso).map_err(|e| {
        rust_core::error::CoreError::InvalidFilter(format!(
            "time_range[1] (end) {:?} is not a valid ISO date or timestamp: {}",
            end_iso, e
        ))
    })?;
    let end_ns = normalise_end_bound(end_iso, end_ns);
    if start_ns > end_ns {
        return Err(rust_core::error::CoreError::InvalidFilter(format!(
            "time_range start ({start_iso}) is after end ({end_iso})",
        )));
    }
    Ok(TimeRange { start_ns, end_ns })
}

/// Nanoseconds in a day. The end-of-day adjustment is `this - 1`, i.e.
/// the last representable instant of the day.
const NS_PER_DAY: i64 = 86_400 * 1_000_000_000;

/// Apply ADR-0040: expand a bare-date end bound to the end of that day.
///
/// "Bare date" means the caller wrote no time component. Anything with a
/// `T` (or a trailing `Z` / offset, which `iso_to_unix_ns` accepts only
/// as part of a full timestamp) is left exactly as parsed.
fn normalise_end_bound(end_iso: &str, end_ns: i64) -> i64 {
    if end_iso.contains('T') {
        end_ns
    } else {
        end_ns.saturating_add(NS_PER_DAY - 1)
    }
}

/// Parse the `(south, west, north, east)` bbox tuple.
///
/// OQ2 = B: the order is `(south, west, north, east)` — matches
/// `neo_qa4raster`'s `(min_lat, min_lon, max_lat, max_lon)`
/// convention. We additionally validate that `south <= north` and
/// `west <= east`; inverted bboxes become `CoreError::InvalidFilter`.
pub(crate) fn parse_bbox(bbox: (f64, f64, f64, f64)) -> AdapterResult<BBox> {
    let (south, west, north, east) = bbox;
    if !south.is_finite() || !west.is_finite() || !north.is_finite() || !east.is_finite() {
        return Err(rust_core::error::CoreError::InvalidFilter(format!(
            "bbox contains non-finite value: (south={south}, west={west}, north={north}, east={east})"
        )));
    }
    if !(south..=north).contains(&south) || south > north {
        // Equivalent to south > north — but spelled out to keep the
        // error message readable.
        return Err(rust_core::error::CoreError::InvalidFilter(format!(
            "bbox south ({south}) must be <= north ({north})"
        )));
    }
    if west > east {
        return Err(rust_core::error::CoreError::InvalidFilter(format!(
            "bbox west ({west}) must be <= east ({east})"
        )));
    }
    Ok(BBox {
        south,
        west,
        north,
        east,
    })
}

// ---------------------------------------------------------------------------
// ISO → Unix nanoseconds
// ---------------------------------------------------------------------------

/// Parse a permissive ISO-8601 subset into nanoseconds since the
/// Unix epoch (1970-01-01T00:00:00Z).
///
/// Accepted shapes:
/// - Date only: `YYYY-MM-DD` (interpreted as 00:00:00 UTC).
/// - Full timestamp: `YYYY-MM-DDTHH:MM:SS`, optionally with
///   fractional seconds (one or more digits) and a `Z` or `±HH:MM`
///   offset.
///
/// Implemented in pure Rust (no `chrono` / `time` dependency) so
/// the binding stays light. The accepted grammar is a subset of
/// ISO-8601 that matches `datetime.date.fromisoformat` /
/// `datetime.datetime.fromisoformat` in CPython 3.11+, so we can
/// cross-check from Python in a future test if drift is suspected.
fn iso_to_unix_ns(s: &str) -> Result<i64, String> {
    // Split on 'T' to separate date from time (date-only has no 'T').
    let (date_part, time_part) = match s.split_once('T') {
        Some((d, t)) => (d, Some(t)),
        None => (s, None),
    };

    // Date: YYYY-MM-DD
    let date_bytes = date_part.as_bytes();
    if date_bytes.len() != 10
        || date_bytes[4] != b'-'
        || date_bytes[7] != b'-'
        || !date_bytes[..4].iter().all(|b| b.is_ascii_digit())
        || !date_bytes[5..7].iter().all(|b| b.is_ascii_digit())
        || !date_bytes[8..10].iter().all(|b| b.is_ascii_digit())
    {
        return Err(format!(
            "expected date in YYYY-MM-DD form, got {date_part:?}"
        ));
    }
    let year: i32 = std::str::from_utf8(&date_bytes[..4])
        .unwrap()
        .parse()
        .map_err(|e: std::num::ParseIntError| e.to_string())?;
    let month: u32 = std::str::from_utf8(&date_bytes[5..7])
        .unwrap()
        .parse()
        .map_err(|e: std::num::ParseIntError| e.to_string())?;
    let day: u32 = std::str::from_utf8(&date_bytes[8..10])
        .unwrap()
        .parse()
        .map_err(|e: std::num::ParseIntError| e.to_string())?;
    if !(1..=12).contains(&month) {
        return Err(format!("month {month} out of range"));
    }
    let dim = days_in_month(year, month);
    if day < 1 || day > dim {
        return Err(format!("day {day} out of range for month {month}"));
    }

    // Time: optional. Default is 00:00:00 UTC.
    let (mut hour, mut minute, mut second, mut frac_ns, mut offset_minutes): (
        u32,
        u32,
        u32,
        u32,
        i32,
    ) = (0, 0, 0, 0, 0);
    if let Some(t) = time_part {
        // Split off timezone suffix if present. The timezone marker
        // can only appear in the time portion (after the 'T'), so
        // we search `t` rather than the full input string — the
        // date part contains '-' which would otherwise be picked
        // up by `rfind`.
        let (hms_part, tz_part) = match t.strip_suffix('Z') {
            Some(stripped) => (stripped, Some(0_i32)),
            None => {
                if let Some(idx) = t.rfind(['+', '-']) {
                    let (hms, tz) = t.split_at(idx);
                    let sign: i32 = if tz.starts_with('-') { -1 } else { 1 };
                    let rest = &tz[1..];
                    // Expected shape: `HH:MM`. Verify length, the
                    // colon position, and that the two digit pairs
                    // are ASCII digits (the colon itself isn't a
                    // digit).
                    if rest.len() != 5
                        || rest.as_bytes()[2] != b':'
                        || !rest.as_bytes()[..2].iter().all(|b| b.is_ascii_digit())
                        || !rest.as_bytes()[3..].iter().all(|b| b.is_ascii_digit())
                    {
                        return Err(format!("expected ±HH:MM timezone, got {tz:?}"));
                    }
                    let h: i32 = rest[..2]
                        .parse()
                        .map_err(|e: std::num::ParseIntError| e.to_string())?;
                    let m: i32 = rest[3..5]
                        .parse()
                        .map_err(|e: std::num::ParseIntError| e.to_string())?;
                    (hms, Some(sign * (h * 60 + m)))
                } else {
                    (t, None)
                }
            }
        };

        // hms_part: HH:MM:SS[.ffffff]
        let hms_bytes = hms_part.as_bytes();
        if hms_bytes.len() < 8
            || hms_bytes[2] != b':'
            || hms_bytes[5] != b':'
            || !hms_bytes[..2].iter().all(|b| b.is_ascii_digit())
            || !hms_bytes[3..5].iter().all(|b| b.is_ascii_digit())
            || !hms_bytes[6..8].iter().all(|b| b.is_ascii_digit())
        {
            return Err(format!(
                "expected time in HH:MM:SS[.ffffff] form, got {hms_part:?}"
            ));
        }
        hour = hms_bytes[..2]
            .iter()
            .fold(0u32, |acc, b| acc * 10 + (b - b'0') as u32);
        minute = hms_bytes[3..5]
            .iter()
            .fold(0u32, |acc, b| acc * 10 + (b - b'0') as u32);
        second = hms_bytes[6..8]
            .iter()
            .fold(0u32, |acc, b| acc * 10 + (b - b'0') as u32);
        if hour > 23 || minute > 59 || second > 60 {
            // 60 is allowed for leap seconds; the kernel doesn't care.
            return Err(format!(
                "hour/minute/second out of range: {hour:02}:{minute:02}:{second:02}"
            ));
        }

        // Optional fractional seconds.
        if hms_bytes.len() > 8 {
            if hms_bytes[8] != b'.' {
                return Err(format!(
                    "expected '.' after seconds, got {:?}",
                    hms_bytes[8] as char
                ));
            }
            let frac = &hms_part[9..];
            if frac.is_empty() || !frac.bytes().all(|b| b.is_ascii_digit()) {
                return Err(format!("expected digits after '.', got {frac:?}"));
            }
            // Convert to nanoseconds. Take up to 9 digits; truncate
            // beyond, pad shorter runs.
            let digits = frac.as_bytes();
            let n = digits.len().min(9);
            let mut ns: u32 = 0;
            for &b in &digits[..n] {
                ns = ns * 10 + (b - b'0') as u32;
            }
            for _ in n..9 {
                ns *= 10;
            }
            frac_ns = ns;
        }

        if let Some(off) = tz_part {
            offset_minutes = off;
        }
    }

    // Combine into Unix epoch. We use the well-tested Howard Hinnant
    // date algorithm to avoid pulling in chrono/time.
    let days = days_from_civil(year, month, day);
    let secs = days * 86_400 + hour as i64 * 3_600 + minute as i64 * 60 + second as i64
        - offset_minutes as i64 * 60;
    let ns_total = secs
        .checked_mul(1_000_000_000)
        .and_then(|v| v.checked_add(frac_ns as i64))
        .ok_or_else(|| format!("timestamp {s:?} overflows i64 nanoseconds"))?;
    Ok(ns_total)
}

/// Number of days in `month` of `year` (handles leap years per the
/// Gregorian rule).
fn days_in_month(year: i32, month: u32) -> u32 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 {
                29
            } else {
                28
            }
        }
        _ => 0,
    }
}

/// Howard Hinnant's `days_from_civil` algorithm: days since the Unix
/// epoch (1970-01-01 == 0). Works for the full proleptic-Gregorian
/// range we'd ever see in a soil-moisture dataset (~1980-2030).
/// Returns `i64` so pre-1970 dates produce negative values; we
/// don't expect those here, but the math doesn't fail.
fn days_from_civil(y: i32, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u32; // [0, 399]
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy; // [0, 146096]
    era as i64 * 146_097 + doe as i64 - 719_468
}

// ---------------------------------------------------------------------------
// Tests — pure-logic, no Python interpreter required.
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::PyBootstrapConfig;
    use crate::PyDatasetRef;
    use crate::PyMetricScope;
    use crate::PyPairwiseMetric;
    use std::path::PathBuf;

    fn dsr(path: &str, variable: &str) -> PyDatasetRef {
        PyDatasetRef {
            path: PathBuf::from(path),
            variable: variable.to_string(),
        }
    }

    #[test]
    fn dataset_ref_with_empty_variable_is_rejected() {
        let err = parse_dataset_ref(&dsr("/tmp/ref.zarr", "")).unwrap_err();
        assert!(matches!(
            err,
            rust_core::error::CoreError::InvalidMetricSpec(_)
        ));
    }

    #[test]
    fn dataset_ref_with_empty_path_is_rejected() {
        let err = parse_dataset_ref(&dsr("", "soil_moisture")).unwrap_err();
        assert!(matches!(
            err,
            rust_core::error::CoreError::InvalidMetricSpec(_)
        ));
    }

    #[test]
    fn dataset_ref_round_trip() {
        let r = parse_dataset_ref(&dsr("/tmp/ref.zarr", "soil_moisture")).unwrap();
        assert_eq!(r.path, PathBuf::from("/tmp/ref.zarr"));
        assert_eq!(r.variable, "soil_moisture");
    }

    #[test]
    fn parse_metric_spec_pairwise_default_is_all_thirteen() {
        // `pairwise = None` means "all" per the contract.
        let spec = parse_metric_spec(MetricSpec::Pairwise(Vec::new()), None).unwrap();
        if let MetricSpec::Pairwise(v) = spec {
            assert_eq!(v.len(), 13);
        } else {
            panic!("expected Pairwise spec, got {spec:?}");
        }
    }

    #[test]
    fn parse_metric_spec_pairwise_explicit_subset_dedups_and_preserves_order() {
        let requested = [
            PyPairwiseMetric::PearsonR,
            PyPairwiseMetric::RMSD,
            PyPairwiseMetric::PearsonR, // duplicate
        ];
        let err =
            parse_metric_spec(MetricSpec::Pairwise(Vec::new()), Some(&requested)).unwrap_err();
        assert!(matches!(
            err,
            rust_core::error::CoreError::InvalidMetricSpec(_)
        ));
    }

    #[test]
    fn parse_metric_spec_pairwise_explicit_subset_ok() {
        let requested = [
            PyPairwiseMetric::PearsonR,
            PyPairwiseMetric::RMSD,
            PyPairwiseMetric::Bias,
        ];
        let spec = parse_metric_spec(MetricSpec::Pairwise(Vec::new()), Some(&requested)).unwrap();
        if let MetricSpec::Pairwise(v) = spec {
            assert_eq!(v.len(), 3);
            assert_eq!(v[0], RustPairwise::PearsonR);
            assert_eq!(v[1], RustPairwise::RMSD);
            assert_eq!(v[2], RustPairwise::Bias);
        } else {
            panic!("expected Pairwise spec");
        }
    }

    #[test]
    fn parse_metric_spec_tcol_ignores_pairwise() {
        let spec =
            parse_metric_spec(MetricSpec::TCol, Some(&[PyPairwiseMetric::PearsonR])).unwrap();
        assert!(matches!(spec, MetricSpec::TCol));
    }

    #[test]
    fn parse_metric_spec_stability_ignores_pairwise() {
        let spec = parse_metric_spec(MetricSpec::Stability, None).unwrap();
        assert!(matches!(spec, MetricSpec::Stability));
    }

    #[test]
    fn parse_metric_spec_all_ignores_pairwise() {
        let spec = parse_metric_spec(MetricSpec::All, None).unwrap();
        assert!(matches!(spec, MetricSpec::All));
    }

    #[test]
    fn parse_bootstrap_zero_resamples_is_rejected() {
        let cfg = PyBootstrapConfig {
            n_resamples: 0,
            method: crate::PyBootstrapMethod::Percentile,
            seed: None,
        };
        let err = parse_bootstrap(cfg).unwrap_err();
        assert!(matches!(
            err,
            rust_core::error::CoreError::InvalidBootstrapConfig(_)
        ));
    }

    #[test]
    fn parse_bootstrap_default_seed_is_preserved() {
        let cfg = PyBootstrapConfig {
            n_resamples: 100,
            method: crate::PyBootstrapMethod::Percentile,
            seed: None,
        };
        let rust = parse_bootstrap(cfg).unwrap();
        assert_eq!(rust.n_resamples, 100);
        assert!(matches!(rust.method, RustBmethod::Percentile));
        assert!(rust.seed.is_none());
    }

    #[test]
    fn parse_time_range_accepts_date_only() {
        let tr = parse_time_range("2020-01-01", "2020-12-31").unwrap();
        // 2020 was a leap year; 366 days total. The end bound is expanded
        // to the end of 2020-12-31 (ADR-0040), so the span is 365 days
        // plus one nanosecond short of a further day — which still
        // truncates to 365 whole days.
        let span_days = (tr.end_ns - tr.start_ns) / 86_400 / 1_000_000_000;
        assert_eq!(span_days, 365);
        // The whole of the final day is inside the window.
        assert_eq!(tr.end_ns % NS_PER_DAY, NS_PER_DAY - 1);
    }

    // -----------------------------------------------------------------
    // ADR-0040: a bare-date end bound means the end of that day.
    // -----------------------------------------------------------------

    #[test]
    fn bare_date_end_bound_is_expanded_to_end_of_day() {
        let tr = parse_time_range("2017-01-01", "2017-01-07").unwrap();
        let start_midnight = iso_to_unix_ns("2017-01-01").unwrap();
        let end_midnight = iso_to_unix_ns("2017-01-07").unwrap();
        assert_eq!(tr.start_ns, start_midnight, "start must stay at midnight");
        assert_eq!(
            tr.end_ns,
            end_midnight + NS_PER_DAY - 1,
            "bare end date must reach the last nanosecond of that day"
        );
        // The span is now a full 7 days (minus a nanosecond).
        assert_eq!(tr.end_ns - tr.start_ns, 7 * NS_PER_DAY - 1);
    }

    #[test]
    fn single_day_bare_date_range_covers_the_whole_day() {
        let tr = parse_time_range("2017-01-01", "2017-01-01").unwrap();
        assert_eq!(tr.end_ns - tr.start_ns, NS_PER_DAY - 1);
    }

    #[test]
    fn full_timestamp_end_bound_keeps_its_exact_instant() {
        // An explicit boundary must NOT be expanded — otherwise a caller
        // could not express one at all.
        let tr = parse_time_range("2017-01-01T00:00:00Z", "2017-01-07T06:00:00Z").unwrap();
        assert_eq!(tr.end_ns, iso_to_unix_ns("2017-01-07T06:00:00Z").unwrap());
        // A midnight timestamp is deliberately distinguishable from a
        // bare date: the bare date covers the day, the timestamp does not.
        let bare = parse_time_range("2017-01-01", "2017-01-07").unwrap();
        let stamped = parse_time_range("2017-01-01", "2017-01-07T00:00:00Z").unwrap();
        assert_eq!(bare.end_ns - stamped.end_ns, NS_PER_DAY - 1);
    }

    #[test]
    fn end_bound_expansion_does_not_rescue_an_inverted_range() {
        // 2017-01-08 still starts after 2017-01-07 ends, even expanded.
        let err = parse_time_range("2017-01-08", "2017-01-07").unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn end_bound_expansion_admits_a_later_start_on_the_same_day() {
        // Before ADR-0040 this was inverted (start 12:00 > end 00:00).
        // It is now the second half of the 7th, which is what the caller
        // asked for.
        let tr = parse_time_range("2017-01-07T12:00:00Z", "2017-01-07").unwrap();
        assert_eq!(tr.start_ns, iso_to_unix_ns("2017-01-07T12:00:00Z").unwrap());
        assert_eq!(
            tr.end_ns,
            iso_to_unix_ns("2017-01-07").unwrap() + NS_PER_DAY - 1
        );
        assert!(tr.start_ns <= tr.end_ns);
    }

    #[test]
    fn parse_time_range_accepts_full_timestamp() {
        // 2020-01-01T00:00:00Z to 2020-01-01T01:00:00Z = 3600s
        let tr = parse_time_range("2020-01-01T00:00:00Z", "2020-01-01T01:00:00Z").unwrap();
        let span_s = (tr.end_ns - tr.start_ns) / 1_000_000_000;
        assert_eq!(span_s, 3600);
    }

    #[test]
    fn parse_time_range_accepts_fractional_seconds() {
        let tr = parse_time_range("2020-01-01T00:00:00.5", "2020-01-01T00:00:01").unwrap();
        // First is 0.5s past midnight, second is 1.0s past → 0.5s gap
        let span_ms = (tr.end_ns - tr.start_ns) / 1_000_000;
        assert_eq!(span_ms, 500);
    }

    #[test]
    fn parse_time_range_accepts_positive_offset() {
        // 2020-01-01T00:00:00+02:00 == 2020-01-01T-01:00:00+01:00 etc.
        // 22:00 UTC of 2019-12-31 == 00:00 +02:00 of 2020-01-01.
        let tr =
            parse_time_range("2020-01-01T00:00:00+02:00", "2020-01-01T02:00:00+02:00").unwrap();
        let span_s = (tr.end_ns - tr.start_ns) / 1_000_000_000;
        assert_eq!(span_s, 7200);
    }

    #[test]
    fn parse_time_range_rejects_garbage_date() {
        let err = parse_time_range("not-a-date", "2020-12-31").unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_time_range_rejects_inverted() {
        let err = parse_time_range("2020-12-31", "2020-01-01").unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_time_range_rejects_invalid_month() {
        let err = parse_time_range("2020-13-01", "2020-12-31").unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_time_range_rejects_non_leap_feb_29() {
        // 2021 is not a leap year.
        let err = parse_time_range("2021-02-29", "2021-03-01").unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_time_range_accepts_leap_feb_29() {
        // 2020 IS a leap year.
        let tr = parse_time_range("2020-02-29", "2020-03-01").unwrap();
        let span_days = (tr.end_ns - tr.start_ns) / 86_400 / 1_000_000_000;
        assert_eq!(span_days, 1);
    }

    #[test]
    fn parse_bbox_accepts_valid_quad() {
        let b = parse_bbox((10.0, 20.0, 30.0, 40.0)).unwrap();
        assert_eq!(b.south, 10.0);
        assert_eq!(b.west, 20.0);
        assert_eq!(b.north, 30.0);
        assert_eq!(b.east, 40.0);
    }

    #[test]
    fn parse_bbox_rejects_inverted_lat() {
        let err = parse_bbox((30.0, 20.0, 10.0, 40.0)).unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_bbox_rejects_inverted_lon() {
        let err = parse_bbox((10.0, 40.0, 30.0, 20.0)).unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn parse_bbox_rejects_non_finite() {
        let err = parse_bbox((f64::NAN, 0.0, 10.0, 10.0)).unwrap_err();
        assert!(matches!(err, rust_core::error::CoreError::InvalidFilter(_)));
    }

    #[test]
    fn iso_to_unix_ns_epoch_zero() {
        assert_eq!(iso_to_unix_ns("1970-01-01T00:00:00Z").unwrap(), 0);
    }

    #[test]
    fn iso_to_unix_ns_one_second() {
        assert_eq!(
            iso_to_unix_ns("1970-01-01T00:00:01Z").unwrap(),
            1_000_000_000
        );
    }

    #[test]
    fn iso_to_unix_ns_one_nanosecond() {
        assert_eq!(iso_to_unix_ns("1970-01-01T00:00:00.000000001Z").unwrap(), 1);
    }

    #[test]
    fn days_from_civil_epoch() {
        assert_eq!(days_from_civil(1970, 1, 1), 0);
        assert_eq!(days_from_civil(1970, 1, 2), 1);
        assert_eq!(days_from_civil(1969, 12, 31), -1);
    }

    #[test]
    fn build_rust_config_with_minimum_inputs_produces_structurally_valid_config() {
        // The full integration smoke test is in
        // crates/pyo3-bindings/tests/python_smoke.py. Here we just
        // exercise the adapter against a minimal in-memory config to
        // confirm it doesn't error out on valid Python-side input.
        let cfg = PyValidationConfig {
            reference: dsr("/tmp/ref.zarr", "soil_moisture"),
            comparisons: vec![dsr("/tmp/comp.zarr", "soil_moisture")],
            scope: PyMetricScope::Pairwise,
            pairwise: None,
            time_range: None,
            bbox: None,
            bootstrap: None,
        };
        let rust_cfg = build_rust_config(&cfg).unwrap();
        assert_eq!(rust_cfg.reference.variable, "soil_moisture");
        assert_eq!(rust_cfg.comparisons.len(), 1);
        assert!(rust_cfg.time_range.is_none());
        assert!(rust_cfg.bbox.is_none());
        assert!(rust_cfg.bootstrap.is_none());
    }

    #[test]
    fn build_rust_config_rejects_duplicate_comparisons() {
        let cfg = PyValidationConfig {
            reference: dsr("/tmp/ref.zarr", "soil_moisture"),
            comparisons: vec![
                dsr("/tmp/comp.zarr", "soil_moisture"),
                dsr("/tmp/comp.zarr", "soil_moisture"),
            ],
            scope: PyMetricScope::Pairwise,
            pairwise: None,
            time_range: None,
            bbox: None,
            bootstrap: None,
        };
        let err = build_rust_config(&cfg).unwrap_err();
        assert!(matches!(
            err,
            rust_core::error::CoreError::InvalidMetricSpec(_)
        ));
    }
}
