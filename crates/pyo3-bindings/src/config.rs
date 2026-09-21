//! Python ↔ Rust `ValidationConfig` adapter.
//!
//! Task 10 (pyo3-bindings scaffold) leaves this as a stub. Task 11
//! populates `build_rust_config`, `parse_dataset_ref`,
//! `parse_metric_spec`, `parse_bootstrap`, ISO-date validation,
//! and `bbox` parsing per `specs/SPEC-pyo3-bindings.md` § Code
//! Style and § Resolved Decisions OQ1=A, OQ2=B, OQ3=A.

#![allow(dead_code)] // Scaffold — fields added in Task 11.

/// Build a `rust_core::api::ValidationConfig` from a Python
/// `PyValidationConfig`. Stub for the scaffold; Task 11 wires
/// the actual conversion.
pub(crate) fn build_rust_config(
    _py_cfg: &crate::PyValidationConfig,
) -> Result<rust_core::api::ValidationConfig, rust_core::error::CoreError> {
    // The scaffold deliberately returns a config that fails the
    // Rust-side `comparisons.is_empty()` check, so anyone calling
    // `python_run` sees the documented Rust error path (per
    // `specs/SPEC-rust-core.md` § `run`).
    Ok(rust_core::api::ValidationConfig {
        reference: rust_core::api::DatasetRef {
            path: std::path::PathBuf::new(),
            variable: String::new(),
        },
        comparisons: Vec::new(),
        metrics: rust_core::api::MetricSpec::Pairwise(Vec::new()),
        time_range: None,
        bbox: None,
        bootstrap: None,
    })
}
