//! Error type returned by every fallible public API in this crate.
//!
//! Per SPEC-rust-core.md § Code Style, library code returns
//! `Result<T, CoreError>` and never panics. Variants are kept narrow
//! so the pyo3-bindings layer can map them to documented Python
//! exceptions (see SPEC-pyo3-bindings.md § Error mapping).
//!
//! `From` impls for upstream error types (`zarrs::array::ArrayError`,
//! `std::io::Error`, etc.) live alongside the submodules that
//! produce them and are collected here for discoverability.

use std::path::PathBuf;
use thiserror::Error;

/// Crate-wide error type.
///
/// New variants are added only via a spec update — see
/// `specs/SPEC-pyo3-bindings.md` § Error mapping for the matching
/// Python exception.
///
/// The `source` fields for upstream I/O errors are typed as
/// `Box<dyn std::error::Error + Send + Sync>` rather than concrete
/// upstream types so this enum stays stable as `zarrs` (or other
/// deps) reshuffle their error hierarchies across versions. The
/// binding layer can downcast if it ever needs richer information.
#[derive(Debug, Error)]
pub enum CoreError {
    /// A zarr dataset or output store could not be opened or read.
    /// Distinct from [`Self::ZarrWrite`] so callers can tell
    /// "input was malformed" from "we couldn't write the result".
    #[error("zarr I/O error at {path}: {source}")]
    ZarrRead {
        path: PathBuf,
        #[source]
        source: Box<dyn std::error::Error + Send + Sync>,
    },

    /// An output zarr store could not be written.
    #[error("zarr write error at {path}: {source}")]
    ZarrWrite {
        path: PathBuf,
        #[source]
        source: Box<dyn std::error::Error + Send + Sync>,
    },

    /// The metric enumeration in the config is invalid (unknown name,
    /// duplicate selection, etc.).
    #[error("invalid metric specification: {0}")]
    InvalidMetricSpec(String),

    /// A required dataset field is missing — e.g. `time` or `lat`/`lon`
    /// coords expected by [`crate::dataset::DatasetStore`].
    #[error("missing dataset field `{field}` in {path}")]
    MissingDatasetField { path: PathBuf, field: String },

    /// A data array's dtype is not one the dataset reader accepts.
    ///
    /// Per `SPEC-rust-core.md` rev per ADR-0046, data arrays are read
    /// as `float32` or `float64` and widened to `f64` at the read
    /// boundary. Every other dtype — integer, `float16`, structured —
    /// is rejected **by name** rather than reinterpreted.
    ///
    /// This variant exists because the previous behaviour reported a
    /// dtype mismatch as `"byte buffer too small: …"`, which sends a
    /// reader to debug buffer sizing when the real cause is a 32-bit
    /// dtype. Reusing `Internal` for a user-input problem, or
    /// `MissingDatasetField` for a dtype that is present, would both
    /// misdescribe it.
    #[error(
        "unsupported dtype `{declared}` for data array `{array}` \
         (this reader accepts: float32, float64); decoded buffer is \
         {buffer_bytes} bytes"
    )]
    UnsupportedDtype {
        array: PathBuf,
        declared: String,
        buffer_bytes: usize,
    },

    /// The bootstrap configuration is invalid — e.g. zero resamples,
    /// unknown method, or seed value that overflows `u64`.
    #[error("invalid bootstrap configuration: {0}")]
    InvalidBootstrapConfig(String),

    /// The user-supplied time range or bounding box is empty /
    /// inverted / unparseable.
    #[error("invalid spatial or temporal filter: {0}")]
    InvalidFilter(String),

    /// The output store directory could not be created atomically
    /// (tmp + rename failed).
    #[error("could not create output directory {path}: {source}")]
    OutputDir {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },

    /// A numerical failure inside a metric kernel (e.g. divide-by-zero
    /// in pearson_r when a series is constant).
    #[error("numerical error in metric `{metric}` for pixel {pixel}: {detail}")]
    Numerical {
        metric: String,
        pixel: usize,
        detail: String,
    },

    /// Catch-all for unexpected internals; should be unreachable in
    /// well-tested paths.
    #[error("internal error: {0}")]
    Internal(String),
}

/// Convenience alias for `Result<T, CoreError>` inside this crate.
pub type CoreResult<T> = Result<T, CoreError>;

// ---------------------------------------------------------------------------
// `From` impls for upstream error types — collected here so callers
// can `?` directly.
// ---------------------------------------------------------------------------

impl From<std::io::Error> for CoreError {
    fn from(err: std::io::Error) -> Self {
        // OutputDir carries a path; the blanket `From` doesn't have
        // one. Use the Internal variant as a fallback for now.
        // Task 7 will refine the call sites to attach real paths.
        CoreError::Internal(format!("I/O error: {err}"))
    }
}

// `From<zarrs::array::ArrayError>` lives in
// `crate::dataset::reader::From` once that module is populated in
// Task 7. Keeping the impl out of this file avoids a hard dep on
// `zarrs` paths from `error.rs` itself.
