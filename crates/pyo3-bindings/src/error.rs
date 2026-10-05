//! `CoreError` → `PyErr` mapping.
//!
//! The mapping table lives here per
//! `specs/SPEC-pyo3-bindings.md` § Error Mapping and is exercised
//! exhaustively by `tests/error_mapping.py`.
//!
//! Every `CoreError` variant in `rust_core::error` maps to a
//! documented Python exception. The mapping is implemented via the
//! [`MapToPyErr`] trait so every fallible operation in the binding
//! can `.map_err(MapToPyErr::to_py_err)` without `unwrap()`.
//!
//! # Design notes
//!
//! - The `core` crate narrows intent-level error categories (zarr
//!   I/O, schema mismatch, invalid config, etc.) into specific
//!   variants (`ZarrRead`, `ZarrWrite`, `MissingDatasetField`,
//!   `InvalidMetricSpec`, `InvalidBootstrapConfig`,
//!   `InvalidFilter`, `OutputDir`, `Numerical`, `Internal`).
//!   The Python categories follow the spec table — see the
//!   table in `specs/SPEC-pyo3-bindings.md` § Error Mapping for the
//!   full one-to-one.
//! - `ZarrRead` with a "path not found" downstream cause becomes
//!   `FileNotFoundError` so callers can `except FileNotFoundError`
//!   against the missing-zarr case. Everything else under
//!   `ZarrRead` (malformed zarr, missing array, codec failure)
//!   becomes `RuntimeError` because it indicates a malformed
//!   input file, not an absent one.
//! - `Numerical` never raises — per-pixel numerical failures are
//!   the kernel's normal error budget. They are reflected in
//!   `RunSummary::error_pixels` and as `NaN` slots in the output
//!   zarr. We log a single WARNING per pixel to the Python logger
//!   (see [`crate::log_bridge`]) and the run continues.
//! - `Internal` indicates an unexpected invariant violation; the
//!   spec says these should be unreachable. We map to
//!   `RuntimeError` so the caller sees the message and can
//!   report it upstream.

use pyo3::exceptions::{PyFileNotFoundError, PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use rust_core::error::CoreError;

/// Trait that lets every fallible operation turn a `CoreError`
/// into a documented Python exception type without `unwrap()`.
pub(crate) trait MapToPyErr {
    fn to_py_err(self) -> PyErr;
}

impl MapToPyErr for CoreError {
    fn to_py_err(self) -> PyErr {
        match self {
            // Per the spec table: zarr I/O. We surface
            // `FileNotFoundError` when the underlying cause is
            // "no such file or directory" so callers can catch it
            // specifically. Everything else becomes
            // `RuntimeError` — a malformed-but-present zarr is a
            // data-quality issue, not an absence.
            CoreError::ZarrRead { path, source } => {
                let msg = format!("zarr I/O error at {}: {}", path.display(), source);
                if is_not_found(&*source) {
                    PyFileNotFoundError::new_err(msg)
                } else {
                    PyRuntimeError::new_err(msg)
                }
            }
            CoreError::ZarrWrite { path, source } => PyRuntimeError::new_err(format!(
                "zarr write error at {}: {}",
                path.display(),
                source
            )),
            CoreError::MissingDatasetField { path, field } => PyValueError::new_err(format!(
                "missing dataset field `{field}` in {}",
                path.display()
            )),
            // A dtype the reader does not accept is a `ValueError`: the
            // store is well-formed zarr, it just does not hold a dtype
            // this kernel reads. Per `SPEC-rust-core.md` rev per
            // ADR-0046 the accepted set is `float32` and `float64`.
            CoreError::UnsupportedDtype {
                array,
                declared,
                buffer_bytes,
            } => PyValueError::new_err(format!(
                "unsupported dtype `{declared}` for data array `{}` \
                 (this reader accepts: float32, float64); decoded \
                 buffer is {buffer_bytes} bytes",
                array.display()
            )),
            CoreError::InvalidMetricSpec(msg) => PyValueError::new_err(msg),
            CoreError::InvalidBootstrapConfig(msg) => PyValueError::new_err(msg),
            CoreError::InvalidFilter(msg) => PyValueError::new_err(msg),
            CoreError::OutputDir { path, source } => PyRuntimeError::new_err(format!(
                "could not create output directory {}: {}",
                path.display(),
                source
            )),
            // `Numerical` is *not* mapped here because it never
            // crosses the FFI boundary as a `CoreError` — the
            // kernel absorbs per-pixel failures into the run
            // summary. This arm exists to make the match
            // exhaustive; calling `to_py_err` on `Numerical` is a
            // programming error.
            CoreError::Numerical {
                metric,
                pixel,
                detail,
            } => PyRuntimeError::new_err(format!(
                "internal: Numerical variant (metric={metric}, pixel={pixel}) leaked across the FFI boundary; detail={detail}. \
                 This is a bug — Numerical errors should be absorbed into the run summary by `rust_core::api::run`."
            )),
            CoreError::Internal(msg) => PyRuntimeError::new_err(format!("internal error: {msg}")),
        }
    }
}

/// Heuristic: does this error chain look like "no such file or
/// directory"? Walks the `source()` chain and matches against
/// (a) `std::io::Error` with `ErrorKind::NotFound`, or (b)
/// `Display`-format strings that contain the phrase
/// "is not a directory".
///
/// The second match is what the kernel's `dataset::reader`
/// emits: when `Path::is_dir()` returns false, it returns
/// `CoreError::ZarrRead { source: format!("dataset path is
/// not a directory: ...").into() }`. The `source` is then a
/// `Box<dyn Error>` wrapping the formatted `String` (not an
/// `io::Error`), so the `downcast_ref::<io::Error>` fails
/// and the only way to detect "wrong kind of path" is via
/// the message string.
fn is_not_found(err: &(dyn std::error::Error + 'static)) -> bool {
    let mut current: Option<&(dyn std::error::Error + 'static)> = Some(err);
    while let Some(e) = current {
        if let Some(io_err) = e.downcast_ref::<std::io::Error>() {
            if io_err.kind() == std::io::ErrorKind::NotFound {
                return true;
            }
        }
        // Match on the Display form regardless of the underlying
        // concrete type. This is a string heuristic — false
        // positives are unlikely because both the rust-core
        // reader and the zarrs_filesystem crate use the exact
        // substring "is not a directory" when surfacing this
        // case, and the surrounding error text is always about
        // an absent/wrong-shape path on disk.
        if e.to_string().to_lowercase().contains("is not a directory") {
            return true;
        }
        current = e.source();
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use rust_core::error::CoreError;
    use std::path::PathBuf;
    use std::sync::OnceLock;

    /// Ensure the embedded CPython interpreter is initialised
    /// exactly once per test process. `Python::with_gil` asserts
    /// that the interpreter is initialised; without this helper,
    /// the first test that asks for the GIL panics with "The
    /// Python interpreter is not initialized". Idempotent and
    /// cheap to call repeatedly.
    fn ensure_python() {
        static ONCE: OnceLock<()> = OnceLock::new();
        ONCE.get_or_init(|| {
            pyo3::prepare_freethreaded_python();
        });
    }

    /// Helper: convert a `CoreError` to a `PyErr` and read back
    /// the exception class name. Requires the GIL because
    /// `PyErr::get_type` consults the live Python interpreter.
    fn py_err_class_name(err: CoreError) -> String {
        ensure_python();
        let py_err = err.to_py_err();
        pyo3::Python::with_gil(|py| py_err.get_type(py).name().unwrap().to_string())
    }

    #[test]
    fn io_not_found_maps_to_file_not_found_error() {
        let not_found = std::io::Error::new(std::io::ErrorKind::NotFound, "missing");
        let err = CoreError::ZarrRead {
            path: PathBuf::from("/tmp/nope.zarr"),
            source: Box::new(not_found),
        };
        assert_eq!(py_err_class_name(err), "FileNotFoundError");
    }

    #[test]
    fn zarr_read_other_kinds_map_to_runtime_error() {
        let permission = std::io::Error::new(std::io::ErrorKind::PermissionDenied, "denied");
        let err = CoreError::ZarrRead {
            path: PathBuf::from("/tmp/nope.zarr"),
            source: Box::new(permission),
        };
        assert_eq!(py_err_class_name(err), "RuntimeError");
    }

    #[test]
    fn not_a_dir_message_maps_to_file_not_found_error() {
        // `rust-core`'s `dataset::reader::open_dataset` returns
        // `ZarrRead` with a `format!("dataset path is not a
        // directory: ...")` source when the path is not a
        // directory. The source is a `Box<dyn Error>` wrapping a
        // `String`, not an `io::Error`; the message heuristic is
        // what makes the mapping succeed.
        let err = CoreError::ZarrRead {
            path: PathBuf::from("/tmp/file.zarr"),
            source: "dataset path is not a directory: /tmp/file.zarr".into(),
        };
        assert_eq!(py_err_class_name(err), "FileNotFoundError");
    }

    #[test]
    fn zarr_write_maps_to_runtime_error() {
        let err = CoreError::ZarrWrite {
            path: PathBuf::from("/tmp/out.zarr"),
            source: "codec failure".into(),
        };
        assert_eq!(py_err_class_name(err), "RuntimeError");
    }

    #[test]
    fn missing_dataset_field_maps_to_value_error() {
        let err = CoreError::MissingDatasetField {
            path: PathBuf::from("/tmp/ref.zarr"),
            field: "time".to_string(),
        };
        assert_eq!(py_err_class_name(err), "ValueError");
    }

    #[test]
    fn invalid_metric_spec_maps_to_value_error() {
        let err = CoreError::InvalidMetricSpec("unknown metric foo".to_string());
        assert_eq!(py_err_class_name(err), "ValueError");
    }

    #[test]
    fn invalid_bootstrap_config_maps_to_value_error() {
        let err = CoreError::InvalidBootstrapConfig("n_resamples must be > 0".to_string());
        assert_eq!(py_err_class_name(err), "ValueError");
    }

    #[test]
    fn invalid_filter_maps_to_value_error() {
        let err = CoreError::InvalidFilter("time_range start is after end".to_string());
        assert_eq!(py_err_class_name(err), "ValueError");
    }

    #[test]
    fn output_dir_maps_to_runtime_error() {
        let err = CoreError::OutputDir {
            path: PathBuf::from("/locked/out.zarr"),
            source: std::io::Error::new(std::io::ErrorKind::PermissionDenied, "denied"),
        };
        assert_eq!(py_err_class_name(err), "RuntimeError");
    }

    #[test]
    fn internal_maps_to_runtime_error() {
        let err = CoreError::Internal("unreachable invariant".to_string());
        assert_eq!(py_err_class_name(err), "RuntimeError");
    }

    #[test]
    fn numerical_leak_is_a_runtime_error_invariant() {
        // The kernel never lets `Numerical` cross the FFI
        // boundary; if a future refactor accidentally does, the
        // caller sees a `RuntimeError` instead of silently
        // dropping the per-pixel error budget.
        let err = CoreError::Numerical {
            metric: "pearson_r".to_string(),
            pixel: 42,
            detail: "constant series".to_string(),
        };
        assert_eq!(py_err_class_name(err), "RuntimeError");
    }
}
