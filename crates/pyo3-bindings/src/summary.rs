//! `RunSummary` builder shared between `python_run` and any
//! future internal call sites.
//!
//! Task 10 (pyo3-bindings scaffold) leaves this as a thin
//! re-export. Task 11 will move `summary_to_py` here if it grows
//! beyond a one-line conversion.

#![allow(dead_code)] // Scaffold — populated if `summary_to_py` grows.

use crate::PyRunSummary;

/// Convert a `rust_core::api::RunSummary` into the Python-visible
/// `PyRunSummary`. Currently a one-line clone; kept behind this
/// module so the conversion can grow (e.g. duration rounding,
/// field renaming) without churning `lib.rs`.
#[inline]
pub(crate) fn summary_to_py(summary: &rust_core::api::RunSummary) -> PyRunSummary {
    PyRunSummary {
        run_id: summary.run_id.clone(),
        n_pixels: summary.n_pixels,
        ok_pixels: summary.ok_pixels,
        error_pixels: summary.error_pixels,
        duration_seconds: summary.duration_seconds,
    }
}
