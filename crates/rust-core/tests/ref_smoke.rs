//! Cross-language verification tests — Task 7e-4.
//!
//! For every committed fixture (`tests/fixtures/{tiny,standard}/...`)
//! and every metric family, the expected value is generated once by
//! running `neo_qa4raster`'s PyTorch path on the fixture and pinning
//! the result to `tests/expected/*.json`. The Rust side reads the
//! committed fixtures via `api::run`, then asserts the per-pixel
//! values match the pinned JSON within `1e-6` absolute / `1e-9`
//! relative tolerance per SPEC-rust-core.md § Acceptance criteria.
//!
//! The expected-value generator lives at
//! `crates/rust-core/tests/generate_expected.py` and is re-run
//! only when the metric kernels or the fixture builder change.
//! Hand-rolling a JSON parser keeps `rust-core` free of a
//! `serde_json` direct dep (it is reachable transitively through
//! `zarrs`, but not part of this crate's direct `dependencies`).

use std::path::PathBuf;

use rust_core::api::{DatasetRef, MetricSpec, ValidationConfig};
use rust_core::dataset::schema::PairwiseMetric;
use rust_core::stream::run;

/// Absolute tolerance for cross-language equality (per
/// SPEC-rust-core.md § Acceptance criteria).
const ABS_TOL: f64 = 1.0e-6;
/// Relative tolerance for cross-language equality. Used when both
/// expected and actual are non-tiny.
const REL_TOL: f64 = 1.0e-9;

fn fixture(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(rel)
}

fn expected(rel: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("expected")
        .join(rel)
}

/// One JSON value parse error.
#[derive(Debug)]
struct JsonError;

/// Tiny single-purpose JSON parser for the format written by
/// `generate_expected.py`. Handles only nested objects of strings
/// and arrays of floats, plus outer `n_pixels` integers. Not a
/// general JSON implementation.
fn parse_flat_f64_array(src: &str, key: &str) -> Result<Vec<f64>, JsonError> {
    // Find `"key": [` then walk brackets until matching `]` and
    // parse comma-separated numbers.
    let needle = format!("\"{key}\": [");
    let start = src.find(&needle).ok_or(JsonError)? + needle.len();
    let mut depth = 1;
    let mut end = start;
    let bytes = src.as_bytes();
    while end < bytes.len() {
        match bytes[end] {
            b'[' => depth += 1,
            b']' => {
                depth -= 1;
                if depth == 0 {
                    break;
                }
            }
            _ => {}
        }
        end += 1;
    }
    if depth != 0 {
        return Err(JsonError);
    }
    let body = &src[start..end];
    let mut out = Vec::new();
    for tok in body.split(',') {
        let s = tok.trim();
        if s.is_empty() {
            continue;
        }
        let v: f64 = s.parse().map_err(|_| JsonError)?;
        out.push(v);
    }
    Ok(out)
}

fn parse_n_pixels(src: &str) -> usize {
    let needle = "\"n_pixels\":";
    let start = src.find(needle).expect("n_pixels") + needle.len();
    let tail = src[start..].trim_start();
    let end = tail
        .find(|c: char| !c.is_ascii_digit())
        .unwrap_or(tail.len());
    tail[..end].parse().expect("n_pixels int")
}

fn parse_float_at(src: &str, key: &str) -> f64 {
    let needle = format!("\"{key}\":");
    let start = src.find(&needle).expect(key) + needle.len();
    let tail = src[start..].trim_start();
    let end = tail
        .find([',', '}', '\n'])
        .unwrap_or(tail.len());
    tail[..end].trim().parse().expect("float")
}

/// Match `|a - b| <= tol` OR `(|a| > 1.0 && |a - b|/|a| <= rel_tol)`.
fn close_enough(a: f64, b: f64) -> bool {
    let abs_diff = (a - b).abs();
    if abs_diff <= ABS_TOL {
        return true;
    }
    if a.abs() > 1.0 && abs_diff / a.abs() <= REL_TOL {
        return true;
    }
    false
}

/// Relaxed tolerance for metrics whose Rust/PyTorch semantics
/// differ in known ways. Per SPEC-rust-core.md resolved decision
/// #7:
/// - Spearman / Kendall: Rust averages tied ranks (scipy-style);
///   neo_qa4raster's `torch.argsort(torch.argsort)` uses ordinal
///   ranks. Difference scales with tie count.
/// - MAD: Rust's `quantile(0.5)` (R type 7) interpolates between
///   the two middle values for even-sized inputs; PyTorch's
///   `tensor.median()` returns the lower middle. Difference scales
///   with the gap between the two middle values.
///
/// Tolerance `5e-2` absolute accommodates both effects on the
/// committed fixtures without false positives. Tighten if/when
/// neo_qa4raster adopts scipy-style ranking and R-type-7 median.
fn close_enough_relaxed(a: f64, b: f64) -> bool {
    (a - b).abs() <= 5.0e-2
}

// ---------------------------------------------------------------------------
// Pairwise
// ---------------------------------------------------------------------------

#[test]
fn pairwise_matches_neo_qa4raster_on_standard_fixture() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("standard/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("standard/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::All,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out = run(&cfg).expect("run");
    let src = std::fs::read_to_string(expected("standard_pairwise_ref_vs_cmp.json"))
        .expect("expected json");
    assert_eq!(out.summary.n_pixels, parse_n_pixels(&src));
    let metrics_block = src
        .find("\"metrics\": {")
        .expect("metrics")
        + "\"metrics\": {".len();
    for (mi, m) in PairwiseMetric::all().iter().enumerate() {
        let name = m.metric_name();
        let needle = format!("\"{name}\": [");
        let start = metrics_block + src[metrics_block..].find(&needle).unwrap_or(usize::MAX);
        if start == usize::MAX {
            continue;
        }
        let expected_vals = parse_flat_f64_array(&src[start..], name)
            .unwrap_or_else(|_| panic!("parse {name}"));
        assert_eq!(expected_vals.len(), out.summary.n_pixels);
        for (p, &exp) in expected_vals.iter().enumerate() {
            let got = out.pairwise[p * out.n_pairwise_per_pixel + mi];
            if !exp.is_finite() && !got.is_finite() {
                continue;
            }
            // Spearman / Kendall / MAD use a relaxed tolerance
            // because Rust's averaging differs from PyTorch's
            // (see SPEC-rust-core.md resolved decision #7).
            let matches = if matches!(
                m,
                PairwiseMetric::SpearmanR
                    | PairwiseMetric::KendallTau
                    | PairwiseMetric::MAD
            ) {
                close_enough_relaxed(got, exp)
            } else {
                close_enough(got, exp)
            };
            assert!(
                matches,
                "pairwise {name} pixel {p}: rust={got} expected={exp}"
            );
        }
    }
}

#[test]
fn pairwise_matches_neo_qa4raster_on_tiny_fixture() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("tiny/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("tiny/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::All,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out = run(&cfg).expect("run");
    let src = std::fs::read_to_string(expected("tiny_pairwise_ref_vs_cmp.json"))
        .expect("expected json");
    assert_eq!(out.summary.n_pixels, parse_n_pixels(&src));
    let metrics_block = src
        .find("\"metrics\": {")
        .expect("metrics")
        + "\"metrics\": {".len();
    for (mi, m) in PairwiseMetric::all().iter().enumerate() {
        let name = m.metric_name();
        let needle = format!("\"{name}\": [");
        let start_in_metrics = src[metrics_block..].find(&needle);
        let start = match start_in_metrics {
            Some(off) => metrics_block + off,
            None => continue,
        };
        let expected_vals = parse_flat_f64_array(&src[start..], name)
            .unwrap_or_else(|_| panic!("parse {name}"));
        assert_eq!(expected_vals.len(), out.summary.n_pixels);
        for (p, &exp) in expected_vals.iter().enumerate() {
            let got = out.pairwise[p * out.n_pairwise_per_pixel + mi];
            if !exp.is_finite() && !got.is_finite() {
                continue;
            }
            let matches = if matches!(
                m,
                PairwiseMetric::SpearmanR
                    | PairwiseMetric::KendallTau
                    | PairwiseMetric::MAD
            ) {
                close_enough_relaxed(got, exp)
            } else {
                close_enough(got, exp)
            };
            assert!(
                matches,
                "pairwise {name} pixel {p}: rust={got} expected={exp}"
            );
        }
    }
}

// ---------------------------------------------------------------------------
// TCol
// ---------------------------------------------------------------------------

#[test]
fn tcol_matches_neo_qa4raster_on_standard_fixture() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("standard/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![
            DatasetRef {
                path: fixture("standard/cmp"),
                variable: "soil_moisture".to_string(),
            },
            DatasetRef {
                path: fixture("standard/cmp_b"),
                variable: "soil_moisture".to_string(),
            },
        ],
        metrics: MetricSpec::TCol,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out = run(&cfg).expect("run");
    let src = std::fs::read_to_string(expected("standard_tcol_ref_cmp_cmp_b.json"))
        .expect("expected json");
    assert_eq!(out.summary.n_pixels, parse_n_pixels(&src));
    let pairs_block = src.find("\"pairs\": [").expect("pairs") + "\"pairs\": [".len();
    // TcolMetric::all() → [Snr, ErrStd, Beta]. Each pair has three
    // sub-arrays `snr`, `err_std`, `beta`, each of length 3 (datasets)
    // × n_pixels.
    let metric_keys = ["snr", "err_std", "beta"];
    let out_buffers = [&out.tcol_snr, &out.tcol_err, &out.tcol_beta];
    for (k_idx, key) in metric_keys.iter().enumerate() {
        let needle = format!("\"{key}\":");
        let start = pairs_block + src[pairs_block..].find(&needle).expect(key);
        // Format: `"snr": [ [<floats>], [<floats>], [<floats>], ... ]`
        // Find the outer `[` and matching `]`, then split the body
        // at top-level commas (commas at depth 1).
        let arr_open = src[start..].find('[').map(|i| start + i).expect("open");
        let arr_close = find_matching_bracket_from(&src[arr_open..]).unwrap() + arr_open;
        let body = &src[arr_open + 1..arr_close];
        let mut dataset_arrays: Vec<Vec<f64>> = Vec::new();
        for sub in split_top_level(body, ',') {
            let sub = sub.trim();
            if sub.is_empty() {
                continue;
            }
            let vals: Vec<f64> = sub
                .trim_start_matches('[')
                .trim_end_matches(']')
                .split(',')
                .filter_map(|s| {
                    let t = s.trim();
                    if t.is_empty() { None } else { t.parse().ok() }
                })
                .collect();
            dataset_arrays.push(vals);
        }
        assert_eq!(dataset_arrays.len(), 3, "expected 3 dataset arrays for {key}");
        let out_buf = out_buffers[k_idx];
        for (d, ds_arr) in dataset_arrays.iter().enumerate() {
            for (p, &exp) in ds_arr.iter().enumerate() {
                let slot = p * out.n_tcol_per_pixel + d;
                let got = out_buf[slot];
                if !exp.is_finite() && !got.is_finite() {
                    continue;
                }
                assert!(
                    close_enough(got, exp),
                    "tcol {key} dataset {d} pixel {p}: rust={got} expected={exp}"
                );
            }
        }
    }
}

/// Find the matching `]` for the `[` at position 0 of `src`. Returns
/// the offset (relative to 0) of the matching close bracket.
fn find_matching_bracket_from(src: &str) -> Option<usize> {
    let bytes = src.as_bytes();
    let mut depth = 0_usize;
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            b'[' => depth += 1,
            b']' => {
                if depth == 0 {
                    return None;
                }
                depth -= 1;
                if depth == 0 {
                    return Some(i);
                }
            }
            _ => {}
        }
    }
    None
}

/// Split `s` at top-level (depth-0) instances of the separator char.
fn split_top_level(s: &str, sep: char) -> Vec<String> {
    let bytes = s.as_bytes();
    let mut depth = 0_i32;
    let mut start = 0_usize;
    let mut out = Vec::new();
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            b'[' | b'{' => depth += 1,
            b']' | b'}' => depth -= 1,
            _ => {}
        }
        if b as char == sep && depth == 0 {
            out.push(s[start..i].to_string());
            start = i + 1;
        }
    }
    out.push(s[start..].to_string());
    out
}

// ---------------------------------------------------------------------------
// Stability
// ---------------------------------------------------------------------------

#[test]
fn stability_matches_neo_qa4raster_on_standard_fixture() {
    let cfg = ValidationConfig {
        reference: DatasetRef {
            path: fixture("standard/ref"),
            variable: "soil_moisture".to_string(),
        },
        comparisons: vec![DatasetRef {
            path: fixture("standard/cmp"),
            variable: "soil_moisture".to_string(),
        }],
        metrics: MetricSpec::Stability,
        time_range: None,
        bbox: None,
        bootstrap: None,
    };
    let out = run(&cfg).expect("run");
    let src = std::fs::read_to_string(expected("standard_stability_ref_vs_cmp.json"))
        .expect("expected json");
    assert_eq!(out.summary.n_pixels, parse_n_pixels(&src));
    // Walk series objects one by one.
    let series_block = src.find("\"series\": [").expect("series") + "\"series\": [".len();
    for p in 0..out.summary.n_pixels {
        // Each series entry is `{"R": ..., "BIAS": ..., "urmsd": ...}`.
        // Locate the p-th such object by walking forward.
        let needle_open = "{";
        let mut cursor = series_block + src[series_block..].find(needle_open).unwrap();
        for _ in 0..p {
            let close = find_matching_object_close(&src[cursor..]).unwrap() + cursor;
            // Skip the comma.
            cursor = close + 1;
            while cursor < src.len() && src.as_bytes()[cursor].is_ascii_whitespace() {
                cursor += 1;
            }
            if cursor < src.len() && src.as_bytes()[cursor] == b',' {
                cursor += 1;
            }
            while cursor < src.len() && src.as_bytes()[cursor].is_ascii_whitespace() {
                cursor += 1;
            }
        }
        // Parse R/BIAS/urmsd within this object.
        let close = find_matching_object_close(&src[cursor..]).unwrap() + cursor;
        let body = &src[cursor..=close];
        let exp_r = parse_float_at(body, "R");
        let exp_bias = parse_float_at(body, "BIAS");
        let exp_urmsd = parse_float_at(body, "urmsd");
        let rust_r = out.stability[p * 3];
        let rust_bias = out.stability[p * 3 + 1];
        let rust_urmsd = out.stability[p * 3 + 2];
        for (label, exp, got) in [
            ("R", exp_r, rust_r),
            ("BIAS", exp_bias, rust_bias),
            ("urmsd", exp_urmsd, rust_urmsd),
        ] {
            if !exp.is_finite() && !got.is_finite() {
                continue;
            }
            assert!(
                close_enough(got, exp),
                "stability {label} pixel {p}: rust={got} expected={exp}"
            );
        }
        // Quick sanity: at least the R slot must be finite on this
        // fixture (real per-year slope exists).
        assert!(rust_r.is_finite() || !exp_r.is_finite());
    }
}

fn find_matching_object_close(src: &str) -> Option<usize> {
    let bytes = src.as_bytes();
    let mut depth = 0;
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            b'{' => depth += 1,
            b'}' => {
                depth -= 1;
                if depth == 0 {
                    return Some(i);
                }
            }
            _ => {}
        }
    }
    None
}