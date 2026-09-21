//! Error types for the `ref-tests` harness.
//!
//! Kept in a dedicated module so the [`crate::fixtures`]
//! loader's diagnostics stay decoupled from `rust-core`'s
//! production error taxonomy. `ref-tests` is a test-only
//! crate and shouldn't expose production error types to
//! per-metric equivalence tests.

use std::path::PathBuf;

/// Failure modes for the [`crate::fixtures`] loader. See
/// each variant for the specific failure it represents.
#[derive(Debug, thiserror::Error)]
pub enum FixtureError {
    /// The fixture path doesn't exist or `zarrs` couldn't
    /// parse the group metadata.
    #[error("failed to open fixture at {path}: {source}")]
    Open {
        path: PathBuf,
        #[source]
        source: Box<dyn std::error::Error + Send + Sync>,
    },

    /// A required array is missing or has an unrecognised
    /// layout.
    #[error("fixture {path}: array `{name}` is missing or unreadable: {source}")]
    Array {
        path: PathBuf,
        name: String,
        #[source]
        source: Box<dyn std::error::Error + Send + Sync>,
    },

    /// The arrays are present but disagree on shape.
    #[error("fixture {path}: shape mismatch: {detail}")]
    Shape { path: PathBuf, detail: String },
}
