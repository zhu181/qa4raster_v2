//! `CoreError` → `PyErr` mapping.
//!
//! Task 10 (pyo3-bindings scaffold) declares the mapping shape and
//! the entries that the scaffold exercises (`InvalidMetricSpec`,
//! `InvalidBootstrapConfig`, `InvalidFilter`, `Internal`). Task 11
//! fills in the rest per `specs/SPEC-pyo3-bindings.md` § Error
//! Mapping.

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use rust_core::error::CoreError;

/// Trait that lets every fallible operation turn a `CoreError`
/// into a documented Python exception type without `unwrap()`.
pub(crate) trait MapToPyErr {
    fn to_py_err(self) -> PyErr;
}

impl MapToPyErr for CoreError {
    fn to_py_err(self) -> PyErr {
        // The scaffold implements the variants the running
        // `python_run` stub can actually surface. Task 11 expands
        // to the full table (see `specs/SPEC-pyo3-bindings.md`
        // § Error Mapping):
        //
        //   - IoError       → FileNotFoundError
        //   - SchemaMismatch→ ValueError
        //   - InvalidConfig → ValueError
        //   - ZarrError     → RuntimeError
        //   - MetricFailed  → WARNING log; per-pixel budget
        //   - Panic         → RuntimeError + backtrace
        match self {
            CoreError::InvalidMetricSpec(msg) => PyValueError::new_err(msg),
            CoreError::InvalidBootstrapConfig(msg) => PyValueError::new_err(msg),
            CoreError::InvalidFilter(msg) => PyValueError::new_err(msg),
            CoreError::MissingDatasetField { field, path } => {
                PyValueError::new_err(format!("missing `{field}` in {}", path.display()))
            }
            CoreError::ZarrRead { .. }
            | CoreError::ZarrWrite { .. }
            | CoreError::OutputDir { .. }
            | CoreError::Numerical { .. }
            | CoreError::Internal(_) => {
                PyRuntimeError::new_err(format!("{self}"))
            }
        }
    }
}
