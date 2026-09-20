//! Metric kernels: pairwise, triple collocation, stability, and
//! bootstrap confidence intervals.
//!
//! Submodule population (per `tasks/todo.md`):
//!
//! - [`pairwise`] — populated in Task 7 (PAIRWISE_METRICS).
//! - [`tcol`] — populated in Task 7 (TCOL_METRICS).
//! - [`stability`] — populated in Task 7 (STABILITY_METRICS).
//! - [`bootstrap`] — populated in Task 7.
//!
//! This file declares the `PairwiseMetric` enum stub that the
//! public API ([`crate::api::MetricSpec::Pairwise`]) references.
//! It is marked `#[non_exhaustive]` so Task 6 can add variants
//! without breaking the API contract. The `serde` derives (used by
//! the binding layer) land with Task 6.

#![allow(clippy::module_inception)]

pub mod bootstrap;
pub mod pairwise;
pub mod stability;
pub mod tcol;

/// One pairwise metric, named to match the keys in
/// `neo_qa4raster/src/neo_qa4raster/io/schema.py::PAIRWISE_METRICS`.
///
/// `#[non_exhaustive]` lets Task 6 add new entries without breaking
/// downstream pattern matches. External crates must add a `_` arm.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[non_exhaustive]
pub enum PairwiseMetric {
    /// Placeholder until Task 6 mirrors the Python schema. The
    /// real variants (`PearsonR`, `SpearmanR`, `RMSD`, …) land in
    /// [`pairwise`].
    #[doc(hidden)]
    _Unspecified,
}
