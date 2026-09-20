//! Schema-equivalence smoke test.
//!
//! Verifies that every metric name in `rust-core`'s typed schema
//! (`PAIRWISE_METRICS`, `TCOL_METRICS`, `STABILITY_METRICS`) matches the
//! corresponding Python schema in `neo_qa4raster/io/schema.py`, in both
//! directions:
//!
//! - **Forward**: every Rust `metric_name()` exists as a Python key.
//! - **Reverse**: every Python key has a matching Rust variant.
//!
//! Per `specs/SPEC-rust-core.md` § Acceptance criteria and § Testing
//! Strategy, and per `AGENTS.md` "Authoritative external reference" and
//! "Always: Pin to pytesmo semantics". Drift in either direction fails
//! the build.
//!
//! Location of the Python source is fixed by convention:
//!
//!   `<workspace>/../neo_qa4raster/src/neo_qa4raster/io/schema.py`
//!
//! where `<workspace>` is the directory holding `Cargo.toml`. If that
//! path doesn't exist the test is skipped with a printed warning — this
//! matches the policy in `crates/ref-tests/` of allowing the test to
//! pass when the reference repo is absent (the ref-tests crate owns the
//! strict-equivalence gate; this test is the "schema didn't drift"
//! gate).

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

use rust_core::dataset::schema::{
    metric_kind, PairwiseMetric, SchemaKind, StabilityMetric, TcolMetric,
};

/// Resolve the `neo_qa4raster` schema source by walking up from this
/// crate's manifest dir to the workspace root, then across to the
/// sibling repo.
fn python_schema_path() -> Option<PathBuf> {
    // CARGO_MANIFEST_DIR is set by Cargo at compile time to the
    // absolute path of this crate's directory.
    let manifest_dir = Path::new(env!("CARGO_MANIFEST_DIR"));
    // crates/rust-core -> crates -> <workspace>
    let workspace_root = manifest_dir.parent()?.parent()?;
    let candidate = workspace_root
        .parent()?
        .join("neo_qa4raster/src/neo_qa4raster/io/schema.py");
    if candidate.is_file() {
        Some(candidate)
    } else {
        None
    }
}

/// Extract the set of string-literal keys from a Python dict literal
/// in `source`. Recognises top-level `{ "key": ..., "key2": ... }` —
/// enough for the schema.py file which uses no nested dicts or
/// expressions on the LHS.
fn extract_dict_keys(source: &str, dict_name: &str) -> Result<BTreeSet<String>, String> {
    // Find `DICT_NAME = {` then scan until matching `}` at column 0.
    let header = format!("{dict_name} = {{");
    let start = source
        .find(&header)
        .ok_or_else(|| format!("could not find `{dict_name}` dict header"))?;
    let body_start = start + header.len();
    let mut depth: i32 = 1;
    let mut body_end = body_start;
    for (i, ch) in source[body_start..].char_indices() {
        match ch {
            '{' => depth += 1,
            '}' => {
                depth -= 1;
                if depth == 0 {
                    body_end = body_start + i;
                    break;
                }
            }
            _ => {}
        }
    }
    if depth != 0 {
        return Err(format!("unterminated `{dict_name}` dict"));
    }
    let body = &source[body_start..body_end];

    // Now extract `"..."` keys. Naive but correct for this file:
    // each key is the first `"..."` on its logical line.
    let mut keys = BTreeSet::new();
    for line in body.lines() {
        let trimmed = line.trim_start();
        if !trimmed.starts_with('"') {
            continue;
        }
        let after_quote = &trimmed[1..];
        let end = after_quote
            .find('"')
            .ok_or_else(|| format!("unterminated string on line: {trimmed:?}"))?;
        keys.insert(after_quote[..end].to_string());
    }
    Ok(keys)
}

#[test]
fn schema_matches_python_source() {
    let Some(path) = python_schema_path() else {
        eprintln!(
            "skipping: neo_qa4raster schema not found at the conventional sibling path. \
             Schema drift is gated by crates/ref-tests/ in CI.",
        );
        return;
    };

    let source = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("failed to read {}: {e}", path.display()));

    let pairwise = extract_dict_keys(&source, "PAIRWISE_METRICS").expect("PAIRWISE_METRICS");
    let tcol = extract_dict_keys(&source, "TCOL_METRICS").expect("TCOL_METRICS");
    let stability = extract_dict_keys(&source, "STABILITY_METRICS").expect("STABILITY_METRICS");

    // Forward: every Rust name exists in the Python source.
    for m in PairwiseMetric::all() {
        let name = m.metric_name();
        assert!(
            pairwise.contains(name),
            "PairwiseMetric::{m:?} ({name}) missing from PAIRWISE_METRICS in {}. \
             Either the Python schema was renamed or rust-core is stale.",
            path.display(),
        );
    }
    for m in TcolMetric::all() {
        let name = m.metric_name();
        assert!(
            tcol.contains(name),
            "TcolMetric::{m:?} ({name}) missing from TCOL_METRICS in {}",
            path.display(),
        );
    }
    for m in StabilityMetric::all() {
        let name = m.metric_name();
        assert!(
            stability.contains(name),
            "StabilityMetric::{m:?} ({name}) missing from STABILITY_METRICS in {}",
            path.display(),
        );
    }

    // Reverse: every Python key maps to a Rust variant. Catches the
    // "added to Python, forgot to update Rust" direction of drift.
    let rust_pairwise: BTreeSet<&str> = PairwiseMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();
    let rust_tcol: BTreeSet<&str> = TcolMetric::all().iter().map(|m| m.metric_name()).collect();
    let rust_stability: BTreeSet<&str> = StabilityMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();

    for k in &pairwise {
        assert!(
            rust_pairwise.contains(k.as_str()),
            "PAIRWISE_METRICS key {k:?} has no matching PairwiseMetric variant in rust-core. \
             Add the variant to crates/rust-core/src/dataset/schema.rs and to the .all() slice.",
        );
    }
    for k in &tcol {
        assert!(
            rust_tcol.contains(k.as_str()),
            "TCOL_METRICS key {k:?} has no matching TcolMetric variant in rust-core.",
        );
    }
    for k in &stability {
        assert!(
            rust_stability.contains(k.as_str()),
            "STABILITY_METRICS key {k:?} has no matching StabilityMetric variant in rust-core.",
        );
    }
}

#[test]
fn metric_kind_matches_python_dispatch_for_every_pairwise() {
    // For every pairwise metric, metric_kind(name) should return
    // Some(SchemaKind::Scalar) (or Tuple4 for mse_decomposition).
    // This mirrors the dispatch in neo_qa4raster.io.schema.metric_kind
    // and guards against accidentally dropping a case.
    for m in PairwiseMetric::all() {
        let name = m.metric_name();
        let kind = metric_kind(name).unwrap_or_else(|| panic!("metric_kind({name}) returned None"));
        assert_eq!(
            kind,
            m.kind(),
            "metric_kind({name}) returned {kind} but enum says {}",
            m.kind(),
        );
    }
    for m in TcolMetric::all() {
        assert_eq!(metric_kind(m.metric_name()), Some(SchemaKind::Vec3));
    }
    for m in StabilityMetric::all() {
        assert_eq!(metric_kind(m.metric_name()), Some(SchemaKind::Scalar));
    }
}
