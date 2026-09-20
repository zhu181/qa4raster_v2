//! Metric kernels: pairwise, triple collocation, stability, and
//! bootstrap confidence intervals.
//!
//! Per `specs/SPEC-rust-core.md` § Project Structure:
//!
//! - [`pairwise`] — re-export of [`crate::dataset::schema::PairwiseMetric`]
//!   plus the per-metric kernels (Task 7).
//! - [`tcol`] — re-export of [`crate::dataset::schema::TcolMetric`]
//!   plus the SNR / err_std / beta kernels (Task 7).
//! - [`stability`] — re-export of
//!   [`crate::dataset::schema::StabilityMetric`] plus the Theil-Sen
//!   kernels (Task 7).
//! - [`bootstrap`] — percentile / basic / BCa confidence intervals (Task 7).
//!
//! The canonical metric enum definitions live in
//! [`crate::dataset::schema`]; the submodules below re-export them for
//! ergonomic call sites (`metrics::pairwise::PairwiseMetric`). The
//! enum themselves are `#[non_exhaustive]`.
//!
//! Internal helpers (hand-rolled distribution quantiles, order stats,
//! etc.) live in [`stats`]. These are `pub(crate)` and not part of the
//! public API surface.

#![allow(clippy::module_inception)]

pub(crate) mod stats;

pub mod bootstrap;
pub mod pairwise;
pub mod stability;
pub mod tcol;

/// Re-export of the canonical pairwise metric enum.
///
/// New code should prefer importing from [`crate::dataset::schema`] so
/// the schema home stays unambiguous. This alias exists for
/// convenience and for back-compat with Task 5 callers.
pub use crate::dataset::schema::PairwiseMetric;
